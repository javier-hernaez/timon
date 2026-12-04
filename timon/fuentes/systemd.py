"""Servicios y tareas programadas de systemd, del usuario y del sistema.

Del usuario se descubren solos los que tienen su fichero en ~/.config/systemd/user
(los que has creado tú). Del sistema solo los que se piden en la configuración.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ..util import OrdenFallida, ejecutar
from . import Fuente

PROPIEDADES = [
    "Id", "Description", "LoadState", "ActiveState", "SubState", "Result", "UnitFileState",
    "ActiveEnterTimestamp", "InactiveEnterTimestamp", "ExecMainStartTimestamp",
    "ExecMainExitTimestamp", "ExecMainStatus", "NRestarts", "MainPID", "MemoryCurrent",
    "FragmentPath", "Type", "Triggers", "TriggeredBy", "LastTriggerUSec",
    "NextElapseUSecRealtime", "WorkingDirectory",
]
_UNIDAD = re.compile(r"^[A-Za-z0-9:_.@\\-]{1,200}\.(service|timer|socket|path|target|mount)$")


def unidad_valida(nombre: str) -> bool:
    return bool(_UNIDAD.match(nombre or ""))


def _systemctl(usuario: bool, *argumentos: str, timeout: float = 15, comprobar: bool = True) -> str:
    orden = ["systemctl"] + (["--user"] if usuario else []) + list(argumentos)
    return ejecutar(orden, timeout=timeout, comprobar=comprobar)


def _momento(valor: str) -> float | None:
    if not valor or valor in ("0", "n/a") or not valor.startswith("@"):
        return None
    try:
        segundos = float(valor[1:])
    except ValueError:
        return None
    return segundos or None


def _entero(valor: str) -> int | None:
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return None
    return None if numero >= 2**63 - 1 or numero == 18446744073709551615 else numero


def _carpeta(valor: str | None) -> str | None:
    """WorkingDirectory sin los prefijos de systemd («-» y «!»)."""
    valor = (valor or "").lstrip("-!")
    if valor == "~":
        return str(Path.home())
    return valor or None


def mostrar(unidades: list[str], usuario: bool) -> list[dict[str, Any]]:
    if not unidades:
        return []
    salida = _systemctl(usuario, "show", "--timestamp=unix", "-p", ",".join(PROPIEDADES), "--", *unidades)
    resultado = []
    for bloque in salida.strip().split("\n\n"):
        props = dict(linea.split("=", 1) for linea in bloque.splitlines() if "=" in linea)
        if not props.get("Id"):
            continue
        resultado.append({
            "nombre": props["Id"],
            "usuario": usuario,
            "descripcion": props.get("Description") or "",
            "cargada": props.get("LoadState") == "loaded",
            "activo": props.get("ActiveState"),
            "sub": props.get("SubState"),
            "resultado": props.get("Result") or None,
            "habilitada": props.get("UnitFileState"),
            "desde": _momento(props.get("ActiveEnterTimestamp", "")) if props.get("ActiveState") == "active"
            else _momento(props.get("InactiveEnterTimestamp", "")),
            "inicio_ejecucion": _momento(props.get("ExecMainStartTimestamp", "")),
            "fin_ejecucion": _momento(props.get("ExecMainExitTimestamp", "")),
            "codigo": _entero(props.get("ExecMainStatus", "")),
            "reinicios": _entero(props.get("NRestarts", "")) or 0,
            "pid": _entero(props.get("MainPID", "")) or None,
            "memoria": _entero(props.get("MemoryCurrent", "")),
            "fichero": props.get("FragmentPath") or None,
            "tipo": props.get("Type") or None,
            "activa_a": props.get("Triggers") or None,
            "activada_por": props.get("TriggeredBy") or None,
            "carpeta": _carpeta(props.get("WorkingDirectory")),
        })
    return resultado


def temporizadores(usuario: bool) -> dict[str, dict[str, Any]]:
    try:
        datos = json.loads(_systemctl(usuario, "list-timers", "--all", "-o", "json") or "[]")
    except (OrdenFallida, ValueError):
        return {}
    resultado = {}
    for t in datos:
        resultado[t["unit"]] = {
            "siguiente": (t.get("next") or 0) / 1e6 or None,
            "ultima": (t.get("last") or 0) / 1e6 or None,
            "activa": t.get("activates"),
        }
    return resultado


def fallidas(usuario: bool) -> list[str]:
    salida = _systemctl(usuario, "list-units", "--state=failed", "--plain", "--no-legend", "--no-pager",
                        comprobar=False)
    return [linea.split()[0] for linea in salida.splitlines() if linea.strip()]


def descubrir_usuario() -> list[str]:
    carpeta = Path.home() / ".config/systemd/user"
    if not carpeta.is_dir():
        return []
    return sorted(
        f.name for f in carpeta.iterdir()
        if f.is_file() and f.suffix in (".service", ".timer") and "@" not in f.name
    )


def registro(unidad: str, usuario: bool, lineas: int = 300) -> list[dict[str, Any]]:
    orden = ["journalctl"] + (["--user"] if usuario else []) + [
        "-u", unidad, "-n", str(max(1, min(lineas, 2000))), "--no-pager", "-o", "json",
        "--output-fields=MESSAGE,PRIORITY,__REALTIME_TIMESTAMP",
    ]
    salida = ejecutar(orden, timeout=20)
    resultado = []
    for linea in salida.splitlines():
        try:
            entrada = json.loads(linea)
        except ValueError:
            continue
        mensaje = entrada.get("MESSAGE")
        if isinstance(mensaje, list):  # mensajes no UTF-8 llegan como lista de bytes
            mensaje = bytes(mensaje).decode("utf-8", "replace")
        prioridad = int(entrada.get("PRIORITY", 6))
        resultado.append({
            "ts": int(entrada.get("__REALTIME_TIMESTAMP", 0)) / 1e6,
            "flujo": "error" if prioridad <= 3 else ("aviso" if prioridad == 4 else "salida"),
            "texto": mensaje or "",
        })
    return resultado


def accion(unidad: str, accion_: str, usuario: bool = True) -> None:
    verbo = {"reiniciar": "restart", "arrancar": "start", "parar": "stop"}[accion_]
    _systemctl(usuario, verbo, "--no-block", "--", unidad, timeout=30)


class FuenteSystemd(Fuente):
    nombre = "systemd"
    intervalo = 30.0

    def __init__(self, usuario: list[str], sistema: list[str]) -> None:
        self.usuario_extra = usuario
        self.sistema = sistema

    def unidades_usuario(self) -> list[str]:
        return sorted(set(descubrir_usuario()) | set(self.usuario_extra))

    def recoger(self) -> dict[str, Any]:
        usuario = mostrar(self.unidades_usuario(), True)
        sistema = mostrar(sorted(set(self.sistema)), False)
        timers = {**{("u", k): v for k, v in temporizadores(True).items()},
                  **{("s", k): v for k, v in temporizadores(False).items()}}
        por_nombre = {(("u" if u["usuario"] else "s"), u["nombre"]): u for u in usuario + sistema}
        for (ambito, nombre), datos in timers.items():
            unidad = por_nombre.get((ambito, nombre))
            if unidad:
                unidad.update(datos)
                servicio = por_nombre.get((ambito, datos.get("activa") or ""))
                if servicio:
                    servicio["programada"] = nombre
                    unidad["ultimo_resultado"] = servicio.get("resultado")
                    unidad["ultimo_codigo"] = servicio.get("codigo")
        return {
            "unidades": [u for u in usuario + sistema if u["cargada"]],
            "fallidas_usuario": fallidas(True),
            "fallidas_sistema": fallidas(False),
        }

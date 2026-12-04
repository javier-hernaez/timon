"""La máquina: CPU, memoria, disco, temperatura, red, encendidos y apagones."""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

from ..util import OrdenFallida, ejecutar
from . import Fuente

# Mensajes que deja un apagado ordenado en el diario antes de cortarse.
_APAGADO_LIMPIO = re.compile(
    r"Reached target .*(Power-Off|Reboot|Shutdown|Halt|System Reboot|System Power Off)|"
    r"systemd-shutdown|Journal stopped|reboot: (Power down|Restarting system)",
    re.I,
)


def _leer(ruta: str) -> str | None:
    try:
        return Path(ruta).read_text().strip()
    except OSError:
        return None


def tiempos_cpu() -> tuple[int, int]:
    campos = [int(x) for x in (_leer("/proc/stat") or "cpu 0").splitlines()[0].split()[1:]]
    inactivo = campos[3] + (campos[4] if len(campos) > 4 else 0)
    return sum(campos), inactivo


def memoria() -> dict[str, int]:
    datos = {}
    for linea in (_leer("/proc/meminfo") or "").splitlines():
        clave, _, valor = linea.partition(":")
        datos[clave] = int(valor.split()[0]) * 1024 if valor.split() else 0
    return {
        "total": datos.get("MemTotal", 0),
        "disponible": datos.get("MemAvailable", 0),
        "swap_total": datos.get("SwapTotal", 0),
        "swap_libre": datos.get("SwapFree", 0),
    }


def temperatura() -> float | None:
    for zona in sorted(Path("/sys/class/thermal").glob("thermal_zone*")):
        if _leer(str(zona / "type")) in ("x86_pkg_temp", "cpu-thermal", "soc_thermal", "k10temp"):
            valor = _leer(str(zona / "temp"))
            if valor and valor.lstrip("-").isdigit():
                return int(valor) / 1000
    mejores = []
    for hwmon in Path("/sys/class/hwmon").glob("hwmon*"):
        if _leer(str(hwmon / "name")) in ("coretemp", "k10temp", "zenpower", "cpu_thermal"):
            for entrada in hwmon.glob("temp*_input"):
                valor = _leer(str(entrada))
                if valor and valor.isdigit():
                    mejores.append(int(valor) / 1000)
    return max(mejores) if mejores else None


def interfaz_principal() -> str | None:
    for linea in (_leer("/proc/net/route") or "").splitlines()[1:]:
        partes = linea.split()
        if len(partes) > 2 and partes[1] == "00000000":
            return partes[0]
    return None


def red(interfaz: str | None) -> dict[str, Any] | None:
    interfaz = interfaz or interfaz_principal()
    if not interfaz:
        return None
    base = f"/sys/class/net/{interfaz}"
    velocidad = _leer(f"{base}/speed")
    return {
        "interfaz": interfaz,
        "estado": _leer(f"{base}/operstate"),
        "velocidad": int(velocidad) if velocidad and velocidad.lstrip("-").isdigit() and int(velocidad) > 0 else None,
        "rx": int(_leer(f"{base}/statistics/rx_bytes") or 0),
        "tx": int(_leer(f"{base}/statistics/tx_bytes") or 0),
        "inalambrica": Path(f"{base}/wireless").exists(),
    }


def discos(puntos: list[str]) -> list[dict[str, Any]]:
    resultado, vistos = [], set()
    for punto in puntos:
        try:
            info = os.statvfs(punto)
            dispositivo = os.stat(punto).st_dev
        except OSError:
            continue
        if dispositivo in vistos:
            continue
        vistos.add(dispositivo)
        total = info.f_blocks * info.f_frsize
        libre = info.f_bavail * info.f_frsize
        resultado.append({"punto": punto, "total": total, "libre": libre,
                          "uso": round(100 * (total - libre) / total, 1) if total else 0})
    return resultado


def encendidos(limite: int = 15) -> list[dict[str, Any]]:
    """Arranques del equipo y, entre ellos, cuánto estuvo apagado y si fue un corte."""
    try:
        lista = json.loads(ejecutar(["journalctl", "--list-boots", "-o", "json", "--no-pager"], timeout=20))
    except (OrdenFallida, ValueError):
        return []
    lista = lista[-limite:]
    resultado = []
    for i, arranque in enumerate(lista):
        entrada = {
            "id": arranque["boot_id"],
            "inicio": arranque["first_entry"] / 1e6,
            "fin": arranque["last_entry"] / 1e6,
            "actual": i == len(lista) - 1,
        }
        if i > 0:
            anterior = lista[i - 1]
            entrada["apagado"] = max(0, entrada["inicio"] - anterior["last_entry"] / 1e6)
        resultado.append(entrada)
    return resultado


def fue_corte(boot_id: str) -> bool | None:
    """¿El arranque `boot_id` terminó de golpe? Mira sus últimas líneas del diario."""
    try:
        salida = ejecutar(["journalctl", "-b", boot_id, "-n", "80", "-o", "cat", "--no-pager"], timeout=20)
    except OrdenFallida:
        return None
    return not _APAGADO_LIMPIO.search(salida)


def caidas_enlace(interfaz: str, desde: str = "today") -> int:
    try:
        salida = ejecutar(["journalctl", "-k", "--since", desde, "-o", "cat", "--no-pager", "-q"], timeout=20)
    except OrdenFallida:
        return 0
    return sum(1 for linea in salida.splitlines() if f"{interfaz}: Link is Down" in linea)


class FuenteSistema(Fuente):
    nombre = "sistema"
    intervalo = 10.0

    def __init__(self, puntos: list[str], interfaz: str | None, almacen: Any = None) -> None:
        self.puntos = puntos
        self.interfaz = interfaz
        self.almacen = almacen
        self._cpu_previa = tiempos_cpu()
        self._red_previa: tuple[float, int, int] | None = None
        self._ultima_metrica = 0
        self._cortes: dict[str, bool | None] = {}
        self._encendidos: list[dict[str, Any]] = []
        self._encendidos_ts = 0.0
        self._caidas = 0
        self._caidas_ts = 0.0

    def recoger(self) -> dict[str, Any]:
        ahora = time.time()
        total, inactivo = tiempos_cpu()
        total_prev, inactivo_prev = self._cpu_previa
        self._cpu_previa = (total, inactivo)
        cpu = round(100 * (1 - (inactivo - inactivo_prev) / (total - total_prev)), 1) if total > total_prev else 0.0

        mem = memoria()
        uso_mem = round(100 * (1 - mem["disponible"] / mem["total"]), 1) if mem["total"] else None
        lista_discos = discos(self.puntos)
        temp = temperatura()
        carga = [float(x) for x in (_leer("/proc/loadavg") or "0 0 0").split()[:3]]
        arranque = ahora - float((_leer("/proc/uptime") or "0").split()[0])

        info_red = red(self.interfaz)
        if info_red:
            if self._red_previa:
                ts, rx, tx = self._red_previa
                lapso = max(1e-3, ahora - ts)
                info_red["bajada"] = max(0, (info_red["rx"] - rx) / lapso)
                info_red["subida"] = max(0, (info_red["tx"] - tx) / lapso)
            self._red_previa = (ahora, info_red["rx"], info_red["tx"])
            if ahora - self._caidas_ts > 300:
                self._caidas_ts = ahora
                self._caidas = caidas_enlace(info_red["interfaz"])
            info_red["caidas_hoy"] = self._caidas

        if ahora - self._encendidos_ts > 600:
            self._encendidos_ts = ahora
            self._encendidos = encendidos()
            for i, entrada in enumerate(self._encendidos):
                if i > 0:
                    anterior = self._encendidos[i - 1]["id"]
                    if anterior not in self._cortes:
                        self._cortes[anterior] = fue_corte(anterior)
                    entrada["corte"] = self._cortes[anterior]

        if self.almacen is not None and ahora - self._ultima_metrica >= 60:
            self._ultima_metrica = ahora
            self.almacen.guardar_metrica(int(ahora), {
                "cpu": cpu, "memoria": uso_mem, "disco": lista_discos[0]["uso"] if lista_discos else None,
                "temperatura": temp, "carga": carga[0],
                "rx": (info_red or {}).get("bajada"), "tx": (info_red or {}).get("subida"),
            })

        return {
            "nombre_equipo": os.uname().nodename,
            "nucleos": os.cpu_count(),
            "cpu": cpu,
            "carga": carga,
            "memoria": {**mem, "uso": uso_mem},
            "discos": lista_discos,
            "temperatura": temp,
            "arranque": arranque,
            "red": info_red,
            "encendidos": self._encendidos,
        }

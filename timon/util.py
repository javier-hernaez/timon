"""Piezas pequeñas que usan varios módulos: órdenes externas, tiempo y HTTP por socket Unix."""

from __future__ import annotations

import http.client
import os
import socket
import subprocess
import time
import unicodedata
from typing import Sequence


class OrdenFallida(RuntimeError):
    """Una orden externa terminó mal o no existe."""

    def __init__(self, mensaje: str, codigo: int | None = None, salida: str = "") -> None:
        super().__init__(mensaje)
        self.codigo = codigo
        self.salida = salida


def ejecutar(
    orden: Sequence[str],
    *,
    cwd: str | os.PathLike[str] | None = None,
    timeout: float = 20,
    entorno: dict[str, str] | None = None,
    comprobar: bool = True,
) -> str:
    """Ejecuta una orden sin shell y devuelve su salida estándar como texto.

    Fuerza la configuración regional C para que la salida no cambie con el idioma
    del sistema (systemctl y journalctl traducen fechas y estados).
    """
    env = os.environ.copy()
    env.update({"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "LANGUAGE": ""})
    if entorno:
        env.update(entorno)
    try:
        resultado = subprocess.run(
            list(orden),
            cwd=cwd,
            capture_output=True,
            timeout=timeout,
            env=env,
            check=False,
        )
    except FileNotFoundError as error:
        falta = f"no existe la carpeta {cwd}" if cwd and not os.path.isdir(cwd) else f"no está instalado: {orden[0]}"
        raise OrdenFallida(falta) from error
    except subprocess.TimeoutExpired as error:
        raise OrdenFallida(f"{orden[0]} no respondió en {timeout:g} s") from error
    salida = resultado.stdout.decode("utf-8", "replace")
    if comprobar and resultado.returncode != 0:
        mensaje = resultado.stderr.decode("utf-8", "replace").strip() or salida.strip()
        raise OrdenFallida(mensaje.splitlines()[-1] if mensaje else f"código {resultado.returncode}", resultado.returncode, salida)
    return salida


def ahora() -> float:
    return time.time()


def sin_tildes(texto: str) -> str:
    """Minúsculas y sin tildes, para comparar nombres escritos de cualquier forma."""
    normal = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in normal if not unicodedata.combining(c))


FIJO = "\u00a0"  # entre un número y su unidad no se corta la línea


def plural(n: int, singular: str, plural_: str | None = None) -> str:
    return f"{n} {singular if n == 1 else (plural_ or singular + 's')}"


def duracion(segundos: float) -> str:
    """Duración corta y legible: «45 s», «12 min», «3 h 5 min», «2 días»."""
    s = int(max(0, segundos))
    if s < 60:
        return f"{s}{FIJO}s"
    if s < 3600:
        return f"{s // 60}{FIJO}min"
    if s < 86400:
        h, m = divmod(s // 60, 60)
        return f"{h}{FIJO}h{FIJO}{m}{FIJO}min" if m else f"{h}{FIJO}h"
    d = s // 86400
    return f"{d}{FIJO}día" if d == 1 else f"{d}{FIJO}días"


class ConexionUnix(http.client.HTTPConnection):
    """HTTPConnection que habla por un socket Unix (el de Docker)."""

    def __init__(self, ruta: str, timeout: float = 10) -> None:
        super().__init__("localhost", timeout=timeout)
        self.ruta = ruta

    def connect(self) -> None:
        conector = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        conector.settimeout(self.timeout)
        conector.connect(self.ruta)
        self.sock = conector

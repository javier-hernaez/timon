"""Clave de acceso, sesiones y freno a los intentos de entrada.

- La clave se guarda con scrypt en un fichero legible solo por el usuario.
- Las sesiones son un token aleatorio en una cookie HttpOnly; en la base de
  datos solo queda su SHA-256, así que copiar la base no da acceso.
- Tras 5 fallos desde una misma IP en 15 minutos no se aceptan más intentos
  durante ese rato, y hay un tope global por si cambian de IP.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from pathlib import Path

from .almacen import Almacen

DURACION_SESION = 30 * 86400
VENTANA_INTENTOS = 15 * 60
MAX_INTENTOS_IP = 5
MAX_INTENTOS_GLOBAL = 30
_N, _R, _P = 2**15, 8, 1


def _scrypt(clave: str, sal: bytes, n: int = _N, r: int = _R, p: int = _P) -> bytes:
    return hashlib.scrypt(clave.encode("utf-8"), salt=sal, n=n, r=r, p=p, maxmem=128 * 1024 * 1024, dklen=32)


def cifrar_clave(clave: str) -> str:
    sal = secrets.token_bytes(16)
    resumen = _scrypt(clave, sal)
    return "scrypt${}${}${}${}${}".format(
        _N, _R, _P, base64.b64encode(sal).decode(), base64.b64encode(resumen).decode()
    )


def comprobar_clave(clave: str, guardada: str) -> bool:
    try:
        tipo, n, r, p, sal, resumen = guardada.strip().split("$")
        if tipo != "scrypt":
            return False
        calculado = _scrypt(clave, base64.b64decode(sal), int(n), int(r), int(p))
        return hmac.compare_digest(calculado, base64.b64decode(resumen))
    except (ValueError, TypeError):
        return False


def guardar_clave(ruta: Path, clave: str) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(cifrar_clave(clave) + "\n", encoding="utf-8")
    temporal.chmod(0o600)
    temporal.replace(ruta)


def leer_clave(ruta: Path) -> str | None:
    try:
        return ruta.read_text(encoding="utf-8").strip() or None
    except FileNotFoundError:
        return None


def _huella(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Sesiones:
    def __init__(self, almacen: Almacen) -> None:
        self.almacen = almacen

    def crear(self, agente: str = "") -> str:
        token = secrets.token_urlsafe(32)
        ahora = int(time.time())
        self.almacen.ejecutar(
            "INSERT INTO sesiones (huella, creada, caduca, agente) VALUES (?, ?, ?, ?)",
            (_huella(token), ahora, ahora + DURACION_SESION, agente[:200]),
        )
        return token

    def valida(self, token: str | None) -> bool:
        if not token or len(token) > 100:
            return False
        ahora = int(time.time())
        fila = self.almacen.uno("SELECT caduca FROM sesiones WHERE huella = ?", (_huella(token),))
        if not fila or fila["caduca"] < ahora:
            return False
        # Sesión deslizante: se renueva como mucho una vez al día.
        if fila["caduca"] - ahora < DURACION_SESION - 86400:
            self.almacen.ejecutar(
                "UPDATE sesiones SET caduca = ? WHERE huella = ?", (ahora + DURACION_SESION, _huella(token))
            )
        return True

    def cerrar(self, token: str | None) -> None:
        if token:
            self.almacen.ejecutar("DELETE FROM sesiones WHERE huella = ?", (_huella(token),))


class Limitador:
    def __init__(self, almacen: Almacen) -> None:
        self.almacen = almacen

    def bloqueado(self, ip: str) -> int:
        """Segundos que faltan para poder volver a intentarlo (0 si puede)."""
        desde = int(time.time()) - VENTANA_INTENTOS
        de_ip = self.almacen.consulta(
            "SELECT ts FROM intentos WHERE ip = ? AND ts >= ? ORDER BY ts", (ip, desde)
        )
        total = self.almacen.uno("SELECT COUNT(*) AS n FROM intentos WHERE ts >= ?", (desde,))
        if len(de_ip) >= MAX_INTENTOS_IP:
            return max(1, de_ip[-MAX_INTENTOS_IP]["ts"] + VENTANA_INTENTOS - int(time.time()))
        if total and total["n"] >= MAX_INTENTOS_GLOBAL:
            return 60
        return 0

    def fallo(self, ip: str) -> None:
        self.almacen.ejecutar("INSERT INTO intentos (ip, ts) VALUES (?, ?)", (ip, int(time.time())))

    def exito(self, ip: str) -> None:
        self.almacen.ejecutar("DELETE FROM intentos WHERE ip = ?", (ip,))

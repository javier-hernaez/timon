"""Fuentes pequeñas: copias de seguridad, accesos públicos por IPv4/IPv6 y puertos abiertos."""

from __future__ import annotations

import json
import socket
import ssl
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from . import Fuente


# ---------------------------------------------------------------------- copias
ATASCADO = 45 * 60  # un simulacro que no avanza en este tiempo es que se cortó a medias


def _leer_estado(ruta: Path) -> dict[str, Any] | None:
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(datos, dict):
        return None
    fecha = datos.get("Fecha") or datos.get("fecha")
    ts = None
    if isinstance(fecha, str):
        try:
            ts = datetime.fromisoformat(fecha).timestamp()
        except ValueError:
            ts = None
    if ts is None:
        ts = ruta.stat().st_mtime
    detalles = {k: v for k, v in datos.items() if k not in ("resultado", "Fecha", "fecha", "dura") and isinstance(v, (str, int, float))}
    return {"resultado": datos.get("resultado"), "ts": ts, "detalles": detalles}


def _leer_simulacro(ruta: Path) -> dict[str, Any] | None:
    """El último, con lo que se probó una a una si el programa que lo hace lo cuenta."""
    prueba = _leer_estado(ruta)
    if prueba:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        prueba["dura"] = datos.get("dura") if isinstance(datos.get("dura"), (int, float)) else None
        prueba["ejercicios"] = [
            {"nombre": str(e.get("nombre") or ""), "bien": e.get("bien") is True, "texto": str(e.get("texto") or ""), "segundos": e.get("segundos")}
            for e in datos.get("ejercicios") or [] if isinstance(e, dict)]
    return prueba


def _leer_marcha(ruta: Path) -> dict[str, Any] | None:
    """Por dónde va el simulacro, si hay uno en marcha."""
    try:
        if time.time() - ruta.stat().st_mtime > ATASCADO:
            return None
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        return {"hechos": int(datos["hechos"]), "total": int(datos["total"]), "ahora": str(datos.get("ahora") or "")}
    except (OSError, ValueError, KeyError, TypeError):
        return None


class FuenteCopias(Fuente):
    """Lee estado.json (última copia), ultima-prueba.json (último simulacro de restauración) y simulacro-en-marcha.json."""

    nombre = "copias"
    intervalo = 15.0

    def __init__(self, carpeta: Path) -> None:
        self.carpeta = carpeta

    def recoger(self) -> dict[str, Any]:
        return {
            "ultima": _leer_estado(self.carpeta / "estado.json"),
            "prueba": _leer_simulacro(self.carpeta / "ultima-prueba.json"),
            "en_marcha": _leer_marcha(self.carpeta / "simulacro-en-marcha.json"),
        }


# ------------------------------------------------------------ accesos públicos
_PISTAS_BLOQUEO = ("laliga", "bloqueado por orden", "netops", "blocked by court order", "acceso a esta página")


def sondear(url: str, familia: int, timeout: float = 6) -> dict[str, Any]:
    """Abre la URL por IPv4 o IPv6 de forma explícita y dice qué pasa.

    Sirve para ver lo que el resto del mundo ve aunque el servidor salga por la
    otra familia: algunos operadores bloquean IP de Cloudflare solo por IPv4.
    """
    partes = urlsplit(url)
    host = partes.hostname or ""
    puerto = partes.port or (443 if partes.scheme == "https" else 80)
    ruta = (partes.path or "/") + (f"?{partes.query}" if partes.query else "")
    try:
        direcciones = socket.getaddrinfo(host, puerto, familia, socket.SOCK_STREAM)
    except socket.gaierror:
        return {"estado": "sin_dns", "detalle": "sin dirección " + ("IPv4" if familia == socket.AF_INET else "IPv6")}
    ip = direcciones[0][4][0]
    inicio = time.monotonic()

    def peticion(verificar: bool) -> tuple[int, bytes, dict[str, Any] | None]:
        crudo = socket.create_connection((ip, puerto), timeout=timeout)
        try:
            conexion: socket.socket = crudo
            certificado = None
            if partes.scheme == "https":
                contexto = ssl.create_default_context()
                if not verificar:
                    contexto.check_hostname = False
                    contexto.verify_mode = ssl.CERT_NONE
                conexion = contexto.wrap_socket(crudo, server_hostname=host)
                certificado = conexion.getpeercert(binary_form=False) if verificar else None
            conexion.sendall(
                f"GET {ruta} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: Timon\r\nAccept: */*\r\nConnection: close\r\n\r\n".encode()
            )
            datos = b""
            while len(datos) < 32768:
                trozo = conexion.recv(8192)
                if not trozo:
                    break
                datos += trozo
            linea = datos.split(b"\r\n", 1)[0].decode("latin-1")
            codigo = int(linea.split()[1]) if len(linea.split()) > 1 and linea.split()[1].isdigit() else 0
            return codigo, datos, certificado
        finally:
            crudo.close()

    try:
        codigo, _, _ = peticion(True)
        ms = round((time.monotonic() - inicio) * 1000)
        return {"estado": "ok" if codigo < 500 else "error", "codigo": codigo, "ms": ms, "ip": ip,
                "detalle": f"HTTP {codigo}"}
    except ssl.SSLCertVerificationError as error:
        # Certificado falso: casi siempre un bloqueo del operador que intercepta la conexión.
        try:
            _, cuerpo, _ = peticion(False)
            texto = cuerpo.decode("utf-8", "replace").casefold()
        except OSError:
            texto = ""
        bloqueo = any(p in texto for p in _PISTAS_BLOQUEO) or "netops" in str(error).casefold()
        return {"estado": "bloqueado" if bloqueo else "certificado", "ip": ip,
                "detalle": "el operador está interceptando la conexión" if bloqueo
                else f"certificado no válido: {error.verify_message}"}
    except (socket.timeout, TimeoutError):
        return {"estado": "error", "ip": ip, "detalle": f"sin respuesta en {timeout:g} s"}
    except ConnectionRefusedError:
        return {"estado": "error", "ip": ip, "detalle": "conexión rechazada"}
    except (OSError, ssl.SSLError) as error:
        return {"estado": "error", "ip": ip, "detalle": str(error)[:160]}


class FuentePublicos(Fuente):
    nombre = "publicos"
    intervalo = 300.0
    retraso_inicial = 6.0

    def __init__(self, urls: Callable[[], dict[str, str]]) -> None:
        self.urls = urls

    def recoger(self) -> dict[str, Any]:
        resultado = {}
        for app, url in sorted(self.urls().items()):
            resultado[app] = {
                "url": url,
                "ipv4": sondear(url, socket.AF_INET),
                "ipv6": sondear(url, socket.AF_INET6),
                "ts": time.time(),
            }
        return {"sondeos": resultado}


# --------------------------------------------------------------------- puertos
def _hex_ip(texto: str) -> str:
    if len(texto) == 8:
        return socket.inet_ntop(socket.AF_INET, bytes.fromhex(texto)[::-1])
    crudo = bytes.fromhex(texto)
    return socket.inet_ntop(socket.AF_INET6, b"".join(crudo[i : i + 4][::-1] for i in range(0, 16, 4)))


def puertos_abiertos() -> list[dict[str, Any]]:
    """Puertos TCP en escucha leyendo /proc/net/tcp y tcp6."""
    vistos: dict[tuple[str, int], dict[str, Any]] = {}
    for fichero in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            lineas = Path(fichero).read_text().splitlines()[1:]
        except OSError:
            continue
        for linea in lineas:
            partes = linea.split()
            if len(partes) < 10 or partes[3] != "0A":
                continue
            direccion, puerto_hex = partes[1].rsplit(":", 1)
            ip = _hex_ip(direccion)
            puerto = int(puerto_hex, 16)
            vistos[(ip, puerto)] = {"ip": ip, "puerto": puerto, "inodo": partes[9]}
    return sorted(vistos.values(), key=lambda p: (p["puerto"], p["ip"]))


def ambito(ip: str) -> str:
    if ip in ("127.0.0.1", "::1") or ip.startswith("127.") or ip == "127.0.0.53":
        return "local"
    if ip in ("0.0.0.0", "::"):
        return "todas"
    if ip.startswith("100.") or ip.startswith("fd7a:"):
        return "tailscale"
    if ip.startswith("172.17.") or ip.startswith("172.18."):
        return "docker"
    return "red"


def procesos_por_inodo() -> dict[str, dict[str, Any]]:
    """Qué proceso propio tiene cada socket (solo se ven los del mismo usuario)."""
    resultado: dict[str, dict[str, Any]] = {}
    for proceso in Path("/proc").iterdir():
        if not proceso.name.isdigit():
            continue
        try:
            nombre = (proceso / "comm").read_text().strip()
            for fd in (proceso / "fd").iterdir():
                destino = str(fd.readlink())
                if destino.startswith("socket:["):
                    resultado[destino[8:-1]] = {"pid": int(proceso.name), "proceso": nombre}
        except OSError:
            continue
    return resultado


class FuentePuertos(Fuente):
    nombre = "puertos"
    intervalo = 60.0

    def recoger(self) -> dict[str, Any]:
        procesos = procesos_por_inodo()
        lista = []
        for puerto in puertos_abiertos():
            lista.append({
                "ip": puerto["ip"],
                "puerto": puerto["puerto"],
                "ambito": ambito(puerto["ip"]),
                **(procesos.get(puerto["inodo"]) or {}),
            })
        return {"puertos": lista}

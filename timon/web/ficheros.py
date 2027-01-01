"""Los ficheros de la web, tal como están en el disco."""

from __future__ import annotations

import mimetypes
from pathlib import Path

from .protocolo import ErrorHTTP, Respuesta

ESTATICOS = Path(__file__).parent / "estaticos"


def estatico(relativa: str) -> Respuesta:
    destino = (ESTATICOS / relativa).resolve()
    if not destino.is_relative_to(ESTATICOS.resolve()) or not destino.is_file():
        raise ErrorHTTP(404, "No existe.")
    tipo = mimetypes.guess_type(destino.name)[0] or "application/octet-stream"
    if destino.suffix == ".js":
        tipo = "text/javascript"
    elif destino.suffix == ".webmanifest":
        tipo = "application/manifest+json"
    if tipo.startswith("text/") or tipo.endswith(("json", "javascript")):
        tipo += "; charset=utf-8"
    cache = "no-cache" if relativa in ("index.html", "sw.js") or destino.suffix in (".js", ".css") else "public, max-age=604800"
    return Respuesta(destino.read_bytes(), tipo=tipo, cabeceras={"Cache-Control": cache})


def pagina(ruta: str) -> Respuesta:
    if ruta in ("/sw.js", "/manifest.webmanifest", "/favicon.ico"):
        return estatico(ruta.lstrip("/").replace("favicon.ico", "iconos/icono.svg"))
    if ruta.startswith("/estaticos/"):
        return estatico(ruta.removeprefix("/estaticos/"))
    return estatico("index.html")  # es una sola página; el resto de rutas las resuelve el navegador

"""El icono de cada app: el que ella misma declara en su página, guardado aquí.

Se busca como lo haría un navegador (los <link rel="icon"> y el manifiesto) y se
queda con el que mejor se ve en grande. Guardarlo en local tiene dos motivos: la
CSP de Timón no deja cargar nada de fuera, y una app caída sigue teniendo icono.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import struct
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote_to_bytes, urljoin, urlsplit

from ..seguridad import escribir_privado
from . import Fuente

log = logging.getLogger("timon.iconos")

VALIDEZ = 12 * 3600
MAX_PAGINA = 1024 * 1024
MAX_ICONO = 1024 * 1024
TIPOS = {"svg": "image/svg+xml", "png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "ico": "image/x-icon"}
_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


class ErrorIcono(Exception):
    pass


# --------------------------------------------------------------- descarga
class _MismoOrigen(urllib.request.HTTPRedirectHandler):
    """Sigue redirecciones solo dentro de la misma app (y de http a https)."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        if urlsplit(newurl).hostname != urlsplit(req.full_url).hostname:
            fp.close()
            raise ErrorIcono(f"redirige a otro sitio ({urlsplit(newurl).hostname})")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def descargar(url: str, maximo: int, timeout: float = 8) -> tuple[bytes, str]:
    """Contenido y dirección final. Solo http(s), con tope de tamaño."""
    if urlsplit(url).scheme not in ("http", "https"):
        raise ErrorIcono("solo se descargan direcciones http y https")
    abridor = urllib.request.build_opener(_MismoOrigen)
    peticion = urllib.request.Request(url, headers={"User-Agent": "Timon", "Accept": "*/*"})  # noqa: S310
    try:
        with abridor.open(peticion, timeout=timeout) as respuesta:
            datos = respuesta.read(maximo + 1)
            final = respuesta.geturl()
    except urllib.error.HTTPError as error:
        error.close()  # lleva la respuesta abierta
        raise ErrorIcono(f"{url}: HTTP {error.code}") from error
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise ErrorIcono(f"{url}: {error}") from error
    if len(datos) > maximo:
        raise ErrorIcono(f"{url}: demasiado grande")
    return datos, final


# --------------------------------------------------------------- análisis
class _Enlaces(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.enlaces: list[dict[str, str]] = []

    def handle_starttag(self, etiqueta: str, atributos: list[tuple[str, str | None]]) -> None:
        if etiqueta == "link":
            self.enlaces.append({k: v or "" for k, v in atributos})


def tipo_de(datos: bytes) -> str | None:
    """Qué imagen es, por su contenido: lo que diga el servidor o la extensión da igual."""
    if datos.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if datos.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "webp"
    if datos.startswith(b"\x00\x00\x01\x00"):
        return "ico"
    if re.search(rb"<svg[\s>]", datos[:2000], re.IGNORECASE) and not re.search(rb"<!(DOCTYPE|ENTITY)[^>]*\[", datos, re.IGNORECASE):
        return "svg"
    return None


def _numero(texto: str | None) -> float | None:
    coincide = re.match(r"\s*([0-9.]+)\s*(px|%)?\s*$", texto or "")
    return float(coincide[1]) if coincide else None


def svg_es_ficha(datos: bytes) -> bool:
    """¿El dibujo empieza por un fondo que lo llena entero? Entonces ya es una ficha y no hay que ponerle una detrás."""
    texto = datos.decode("utf-8", "replace")
    caja = re.search(r'viewBox\s*=\s*["\']\s*([-0-9.]+)[\s,]+([-0-9.]+)[\s,]+([0-9.]+)[\s,]+([0-9.]+)', texto)
    fondo = re.search(r"<(rect|circle|path|ellipse|polygon)\b([^>]*)>", re.sub(r"<defs\b.*?</defs>", "", texto, flags=re.S))
    if not fondo or fondo[1] != "rect":
        return False
    atributos = dict(re.findall(r'([\w-]+)\s*=\s*["\']([^"\']*)["\']', fondo[2]))
    if atributos.get("fill") == "none":
        return False
    ancho, alto = _numero(atributos.get("width")), _numero(atributos.get("height"))
    if atributos.get("width", "").strip().endswith("%"):
        return (ancho or 0) >= 100 and (alto or 0) >= 100
    return bool(caja and ancho and alto and ancho >= float(caja[3]) * 0.98 and alto >= float(caja[4]) * 0.98)


def medida_png(datos: bytes) -> tuple[int, bool]:
    """Lado del PNG y si puede tener transparencia."""
    ancho, alto = struct.unpack(">II", datos[16:24])
    return min(ancho, alto), datos[25] in (4, 6) or b"tRNS" in datos[:4096]


def _de_datos(uri: str) -> bytes:
    cabecera, _, cuerpo = uri.partition(",")
    return base64.b64decode(cuerpo) if cabecera.endswith(";base64") else unquote_to_bytes(cuerpo)


def candidatos(pagina: bytes, base: str, leer: Callable[[str], bytes]) -> list[tuple[int, str]]:
    """Direcciones de iconos con su preferencia (menor es mejor), a partir del HTML y del manifiesto."""
    analizador = _Enlaces()
    analizador.feed(pagina.decode("utf-8", "replace"))
    lista: list[tuple[int, str]] = []
    for enlace in analizador.enlaces:
        rel, href = enlace.get("rel", "").lower().split(), enlace.get("href", "").strip()
        if not href:
            continue
        destino = href if href.startswith("data:") else urljoin(base, href)
        if "icon" in rel:
            es_svg = "svg" in enlace.get("type", "") or urlsplit(destino).path.endswith(".svg") or href.startswith("data:image/svg")
            lista.append((0 if es_svg else 4, destino))
        elif "apple-touch-icon" in rel or "apple-touch-icon-precomposed" in rel:
            lista.append((1, destino))
        elif "manifest" in rel and not href.startswith("data:"):
            try:
                iconos = json.loads(leer(destino)).get("icons") or []
            except (ErrorIcono, ValueError, AttributeError):
                continue
            for icono in iconos:
                medidas = [int(m) for m in re.findall(r"(\d+)x\d+", str(icono.get("sizes") or ""))]
                if icono.get("src") and max(medidas or [0]) >= 128:
                    lista.append((2 if max(medidas) <= 256 else 3, urljoin(destino, str(icono["src"]))))
    if not any(prioridad == 4 for prioridad, _ in lista):
        lista.append((5, urljoin(base, "/favicon.ico")))
    return sorted(lista, key=lambda c: c[0])


def elegir(opciones: list[tuple[int, str]], leer: Callable[[str], bytes], origen: str) -> tuple[bytes, str, str]:
    """El mejor icono que se pueda descargar: (contenido, tipo, forma).

    La forma es «ficha» si ya llena el cuadrado (como los iconos de un móvil) o
    «suelto» si es un dibujo con el fondo transparente.
    """
    suelto: tuple[bytes, str, str] | None = None
    for prioridad, url in opciones:
        try:
            if url.startswith("data:"):
                datos = _de_datos(url)
            elif urlsplit(url).hostname != urlsplit(origen).hostname:
                continue
            else:
                datos = leer(url)
        except (ErrorIcono, ValueError):
            continue
        tipo = tipo_de(datos)
        if not tipo or len(datos) > MAX_ICONO:
            continue
        if tipo == "svg":
            if svg_es_ficha(datos):
                return datos, tipo, "ficha"
        elif tipo == "png":
            lado, transparente = medida_png(datos)
            if lado >= 120 and (prioridad in (1, 2, 3) or not transparente):
                return datos, tipo, "ficha"
            if lado < 48 and suelto:
                continue
        suelto = suelto or (datos, tipo, "suelto")
    if not suelto:
        raise ErrorIcono("no declara ningún icono")
    return suelto


# ----------------------------------------------------------------- fuente
class FuenteIconos(Fuente):
    nombre = "iconos"
    intervalo = 900.0
    retraso_inicial = 5.0

    def __init__(self, apps: Callable[[], list[dict[str, Any]]], carpeta: Path) -> None:
        self.apps = apps
        self.carpeta = carpeta
        self.indice: dict[str, dict[str, Any]] = self._leer_indice()

    def _leer_indice(self) -> dict[str, dict[str, Any]]:
        try:
            datos = json.loads((self.carpeta / "indice.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in datos.items() if isinstance(v, dict) and (self.carpeta / str(v.get("fichero"))).is_file()}

    def _buscar(self, app: dict[str, Any]) -> tuple[bytes, str, str]:
        leer = lambda url: descargar(url, MAX_ICONO)[0]
        puesto = app.get("icono_config")
        if puesto and not re.match(r"https?://", puesto):
            try:
                datos = Path(puesto).expanduser().read_bytes()
            except OSError as error:
                raise ErrorIcono(f"no puedo leer {puesto}: {error.strerror}") from error
            return elegir([(1, "data:;base64," + base64.b64encode(datos).decode())], leer, "")
        if puesto:
            return elegir([(1, puesto)], leer, puesto)
        error: ErrorIcono | None = None
        for direccion in (app.get("local"), app.get("url")):
            if not direccion:
                continue
            try:
                pagina, final = descargar(direccion + "/", MAX_PAGINA)
                return elegir(candidatos(pagina, final, leer), leer, final)
            except ErrorIcono as fallo:
                error = error or fallo
        raise error or ErrorIcono("la app no tiene dirección")

    def recoger(self) -> dict[str, Any]:
        ahora = time.time()
        cambios = False
        for app in self.apps():
            ident = app["id"]
            if not _ID.match(ident) or not (app.get("url") or app.get("local") or app.get("icono_config")):
                continue
            previo = self.indice.get(ident)
            if previo and ahora - previo.get("ts", 0) < VALIDEZ and previo.get("puesto") == app.get("icono_config"):
                continue
            try:
                datos, tipo, forma = self._buscar(app)
            except ErrorIcono as fallo:
                log.debug("icono de %s: %s", ident, fallo)
                continue
            fichero = f"{ident}.{tipo}"
            escribir_privado(self.carpeta / fichero, datos)
            if previo and previo["fichero"] != fichero:
                (self.carpeta / previo["fichero"]).unlink(missing_ok=True)
            self.indice[ident] = {"fichero": fichero, "forma": forma, "version": hashlib.sha256(datos).hexdigest()[:10],
                                  "ts": ahora, "puesto": app.get("icono_config")}
            cambios = True
        if cambios:
            escribir_privado(self.carpeta / "indice.json", json.dumps(self.indice, ensure_ascii=False))
        return {"iconos": {k: {"version": v["version"], "forma": v["forma"]} for k, v in self.indice.items()}}

    def leer(self, ident: str) -> tuple[bytes, str] | None:
        """El icono guardado de una app y su tipo."""
        entrada = self.indice.get(ident)
        if not entrada:
            return None
        ruta = self.carpeta / entrada["fichero"]
        try:
            return ruta.read_bytes(), TIPOS.get(ruta.suffix.lstrip("."), "application/octet-stream")
        except OSError:
            return None

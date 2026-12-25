"""¿Hay una imagen más nueva que la que usa cada contenedor?

Se pregunta al registro (Docker Hub, GHCR…) qué digest tiene ahora la etiqueta y
se compara con el de la imagen del contenedor. Solo se pide la cabecera del
manifiesto, sin cuenta y sin descargar nada: a Docker Hub no le cuenta como
descarga. Las imágenes construidas en el equipo no se consultan, así que sus
nombres no salen de él.
"""

from __future__ import annotations

import http.client
import json
import re
import time
from typing import Any, Callable
from urllib.parse import quote, urlencode, urlsplit

from . import Fuente
from .docker import ClienteDocker, ErrorDocker

_MANIFIESTOS = ", ".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))
_IDENTIFICADOR = re.compile(r"^(sha256:)?[0-9a-f]{12,64}$")
_REPO = re.compile(r"^[a-z0-9]+(?:[._/-]+[a-z0-9]+)*$")
_ETIQUETA = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]{0,127}$")
_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_HOST = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::\d{1,5})?$")


class ErrorRegistro(RuntimeError):
    """El registro no contesta o contesta algo que no se entiende: ya se volverá a probar."""


class SinAcceso(ErrorRegistro):
    """Imagen privada o que no está en ningún registro. No es un fallo."""


def analizar(imagen: str | None) -> tuple[str, str, str] | None:
    """«postgres:17» → (registry-1.docker.io, library/postgres, 17). None si no hay nada que comparar."""
    nombre, _, digest = (imagen or "").partition("@")
    if _IDENTIFICADOR.match(nombre):
        return None
    primero, barra, resto = nombre.partition("/")
    if barra and ("." in primero or ":" in primero or primero == "localhost"):
        servidor, ruta = primero.lower(), resto
    else:
        servidor, ruta = "docker.io", nombre
    ruta, _, etiqueta = ruta.partition(":")
    if digest and not etiqueta:
        return None  # fijada solo por digest: no hay etiqueta que seguir
    etiqueta = etiqueta or "latest"
    if servidor.split(":")[0] in ("localhost", "127.0.0.1") or etiqueta == "local":
        return None
    if servidor in ("docker.io", "index.docker.io"):
        servidor = "registry-1.docker.io"
        ruta = ruta if "/" in ruta else f"library/{ruta}"
    if not (_HOST.match(servidor) and _REPO.match(ruta) and _ETIQUETA.match(etiqueta)):
        return None
    return servidor, ruta, etiqueta


def _pedir(metodo: str, servidor: str, ruta: str, cabeceras: dict[str, str]) -> tuple[int, Any, bytes]:
    conexion = http.client.HTTPSConnection(servidor, timeout=15)
    try:
        conexion.request(metodo, ruta, headers={"User-Agent": "Timon", **cabeceras})
        respuesta = conexion.getresponse()
        return respuesta.status, respuesta.headers, respuesta.read(65536)
    except (OSError, http.client.HTTPException) as error:
        raise ErrorRegistro(f"{servidor} no responde: {error}") from error
    finally:
        conexion.close()


def _permiso(reto: str) -> str:
    """Cambia el reto del registro («Bearer realm=…») por un permiso anónimo de lectura."""
    datos = dict(re.findall(r'(\w+)="([^"]*)"', reto))
    destino = urlsplit(datos.get("realm", ""))
    if not reto.lower().startswith("bearer") or destino.scheme != "https" or not destino.hostname:
        raise SinAcceso("el registro pide una cuenta")
    consulta = urlencode({k: datos[k] for k in ("service", "scope") if k in datos})
    estado, _, cuerpo = _pedir("GET", destino.netloc, f"{destino.path or '/'}?{consulta}", {})
    if estado in (401, 403, 404):
        raise SinAcceso("la imagen es privada")
    try:
        respuesta = json.loads(cuerpo)
        permiso = respuesta.get("token") or respuesta.get("access_token")
    except (ValueError, AttributeError):
        permiso = None
    if estado != 200 or not permiso:
        raise ErrorRegistro(f"{destino.hostname} no da permiso (HTTP {estado})")
    return str(permiso)


def digest_actual(servidor: str, ruta: str, etiqueta: str) -> str:
    """Digest que tiene ahora la etiqueta en su registro."""
    camino = f"/v2/{quote(ruta)}/manifests/{quote(etiqueta)}"
    estado, cabeceras, _ = _pedir("HEAD", servidor, camino, {"Accept": _MANIFIESTOS})
    if estado == 401:
        permiso = _permiso(cabeceras.get("WWW-Authenticate") or "")
        estado, cabeceras, _ = _pedir("HEAD", servidor, camino,
                                      {"Accept": _MANIFIESTOS, "Authorization": f"Bearer {permiso}"})
    if estado in (401, 403, 404):
        raise SinAcceso("la imagen es privada o ya no existe en el registro")
    digest = cabeceras.get("Docker-Content-Digest") or ""
    if estado != 200 or not _DIGEST.match(digest):
        raise ErrorRegistro(f"{servidor} contesta HTTP {estado}")
    return digest


class FuenteImagenes(Fuente):
    nombre = "imagenes"
    intervalo = 6 * 3600.0
    retraso_inicial = 45.0
    # «Comprobar todo» no tiene por qué volver a preguntar a los registros cada vez.
    MINIMO = 600.0

    def __init__(self, cliente: ClienteDocker, almacen: Any,
                 consultar: Callable[[str, str, str], str] = digest_actual) -> None:
        self.cliente = cliente
        self.almacen = almacen
        self.consultar = consultar
        self._ultima: tuple[float, dict[str, Any]] | None = None

    def _propios(self, contenedor: dict[str, Any]) -> tuple[set[str], bool]:
        """Digests por los que se conoce la imagen del contenedor y si se construyó en el equipo."""
        ident = contenedor["imagen_digest"]
        try:
            detalle = self.cliente.json(f"/images/{quote(ident, safe=':')}/json")
        except ErrorDocker:
            return {ident}, False
        etiquetas = (detalle.get("Config") or {}).get("Labels") or {}
        digests = {d.partition("@")[2] for d in detalle.get("RepoDigests") or []}
        # Compose etiqueta las imágenes que construye él.
        return digests | {ident}, "com.docker.compose.project" in etiquetas

    def recoger(self) -> dict[str, Any]:
        if self._ultima and time.monotonic() - self._ultima[0] < self.MINIMO:
            return self._ultima[1]
        recuerdo = self.almacen.recuerdo("imagenes") or {}
        por_imagen: dict[str, list[tuple[dict[str, Any], set[str]]]] = {}
        for contenedor in self.cliente.contenedores():
            if contenedor["estado"] != "running" or contenedor["una_vez"] or not analizar(contenedor["imagen"]):
                continue
            propios, construida = self._propios(contenedor)
            if not construida:
                por_imagen.setdefault(contenedor["imagen"], []).append((contenedor, propios))

        resultado, vistas = [], {}
        for imagen, usos in sorted(por_imagen.items()):
            entrada: dict[str, Any] = {"imagen": imagen, "estado": "al_dia", "viejos": [], "desde": None, "detalle": None}
            previo = recuerdo.get(imagen) or {}
            try:
                digest = self.consultar(*analizar(imagen))  # type: ignore[misc]
            except SinAcceso as error:
                entrada.update(estado="sin_acceso", detalle=str(error))
                resultado.append(entrada)
                continue
            except ErrorRegistro as error:
                entrada.update(estado="error", detalle=str(error))
                digest = previo.get("digest")  # con lo último que se supo se puede seguir comparando
            viejos = [c["nombre"] for c, propios in usos if digest and digest not in propios]
            if viejos:
                desde = previo["desde"] if previo.get("digest") == digest and previo.get("desde") else int(time.time())
                entrada.update(estado="nueva", viejos=viejos, desde=desde)
            if digest:
                vistas[imagen] = {"digest": digest, "desde": entrada["desde"]}
            resultado.append(entrada)
        self.almacen.recordar("imagenes", vistas)
        datos = {"imagenes": resultado}
        self._ultima = (time.monotonic(), datos)
        return datos

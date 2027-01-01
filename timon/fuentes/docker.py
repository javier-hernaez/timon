"""Contenedores de Docker hablando directamente con la API por el socket.

Además del estado de cada contenedor sabe:
- si el docker-compose.yml ha cambiado y no se ha aplicado (Watchtower recrea
  los contenedores con la configuración antigua),
- qué commit lleva la imagen desplegada (etiqueta org.opencontainers.image.revision),
- cuánto espacio se puede recuperar.
"""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urlencode

from ..util import ConexionUnix, OrdenFallida, ejecutar
from . import Fuente

API = "/v1.44"
_NOMBRE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")


class ErrorDocker(RuntimeError):
    pass


def _fecha(texto: str | None) -> float | None:
    if not texto or texto.startswith("0001-"):
        return None
    texto = re.sub(r"\.(\d{6})\d*", r".\1", texto.replace("Z", "+00:00"))
    try:
        return datetime.fromisoformat(texto).timestamp()
    except ValueError:
        return None


class ClienteDocker:
    def __init__(self, socket: str = "/var/run/docker.sock") -> None:
        self.socket = socket
        self._api = API

    def peticion(self, metodo: str, ruta: str, timeout: float = 15) -> tuple[int, bytes]:
        conexion = ConexionUnix(self.socket, timeout=timeout)
        try:
            conexion.request(metodo, self._api + ruta, headers={"Host": "docker"})
            respuesta = conexion.getresponse()
            return respuesta.status, respuesta.read()
        except FileNotFoundError as error:
            raise ErrorDocker("Docker no está arrancado (no existe el socket)") from error
        except PermissionError as error:
            raise ErrorDocker("sin permiso para hablar con Docker (¿usuario en el grupo docker?)") from error
        except (ConnectionError, OSError) as error:
            raise ErrorDocker(f"Docker no responde: {error}") from error
        finally:
            conexion.close()

    def json(self, ruta: str, timeout: float = 15) -> Any:
        estado, cuerpo = self.peticion("GET", ruta, timeout)
        if estado >= 400:
            raise ErrorDocker(_mensaje(cuerpo) or f"HTTP {estado}")
        return json.loads(cuerpo)

    def contenedores(self) -> list[dict[str, Any]]:
        lista = self.json("/containers/json?all=1")
        resultado = []
        for resumen in lista:
            try:
                detalle = self.json(f"/containers/{resumen['Id']}/json")
            except ErrorDocker:
                continue
            resultado.append(_contenedor(resumen, detalle))
        _devolver_a_su_proyecto(resultado)
        resultado.sort(key=lambda c: (c["proyecto"] or "~", c["nombre"]))
        return resultado

    def registros(self, nombre: str, lineas: int = 300) -> list[dict[str, Any]]:
        parametros = urlencode({"stdout": 1, "stderr": 1, "tail": max(1, min(lineas, 2000)), "timestamps": 1})
        estado, cuerpo = self.peticion("GET", f"/containers/{quote(nombre)}/logs?{parametros}", timeout=20)
        if estado >= 400:
            raise ErrorDocker(_mensaje(cuerpo) or f"HTTP {estado}")
        return _registros(cuerpo)

    def en_marcha(self) -> list[str]:
        return [(c.get("Names") or ["/?"])[0].lstrip("/") for c in self.json("/containers/json")]

    def medir(self, nombre: str) -> dict[str, int] | None:
        """Contadores de CPU y memoria de un contenedor en este instante; None si acaba de pararse."""
        try:
            datos = self.json(f"/containers/{quote(nombre)}/stats?stream=false&one-shot=true")
        except ErrorDocker:
            return None
        cpu, memoria = datos.get("cpu_stats") or {}, datos.get("memory_stats") or {}
        if not memoria.get("usage"):
            return None
        # La caché de ficheros que se puede soltar no cuenta, igual que en `docker stats`.
        cache = (memoria.get("stats") or {}).get("inactive_file") or 0
        return {
            "cpu": (cpu.get("cpu_usage") or {}).get("total_usage") or 0,
            "sistema": cpu.get("system_cpu_usage") or 0,
            "memoria": max(0, memoria["usage"] - cache),
            "limite": memoria.get("limit") or 0,
        }

    def accion(self, nombre: str, accion: str) -> None:
        rutas = {
            "reiniciar": ("POST", f"/containers/{quote(nombre)}/restart?t=10"),
            "arrancar": ("POST", f"/containers/{quote(nombre)}/start"),
            "parar": ("POST", f"/containers/{quote(nombre)}/stop?t=10"),
            "eliminar": ("DELETE", f"/containers/{quote(nombre)}"),
        }
        metodo, ruta = rutas[accion]
        estado, cuerpo = self.peticion(metodo, ruta, timeout=60)
        if estado >= 400 and estado != 304:
            raise ErrorDocker(_mensaje(cuerpo) or f"HTTP {estado}")

    def peticion_version(self, version: str, ruta: str, timeout: float = 15) -> Any:
        """Como json(), pero con otra versión de la API (para campos que solo dan las nuevas)."""
        anterior = self._api
        self._api = f"/v{version}"
        try:
            return self.json(ruta, timeout)
        finally:
            self._api = anterior

    def uso_disco(self) -> dict[str, Any]:
        """Espacio que ocupa Docker y cuánto se podría liberar.

        Las imágenes comparten capas, así que sumar tamaños no sirve: desde la
        API 1.52 el propio Docker calcula lo recuperable (lo mismo que enseña
        `docker system df`). Con un Docker más viejo solo se cuentan las imágenes
        colgadas, que es lo único que seguro se libera entero.
        """
        try:
            datos = self.peticion_version("1.52", "/system/df", timeout=120)
        except ErrorDocker:
            datos = self.json("/system/df", timeout=120)
        imagenes = datos.get("Images") or []
        volumenes = datos.get("Volumes") or []
        cache = datos.get("BuildCache") or []
        contenedores = datos.get("Containers") or []
        uso = {k: datos.get(k) or {} for k in ("ImageUsage", "ContainerUsage", "VolumeUsage", "BuildCacheUsage")}

        def tamano_volumen(v: dict[str, Any]) -> int:
            return max(0, ((v.get("UsageData") or {}).get("Size") or 0))

        colgadas = [i for i in imagenes if (i.get("RepoTags") or ["<none>:<none>"]) == ["<none>:<none>"]
                    and not i.get("Containers")]
        return {
            "imagenes": {
                "total": uso["ImageUsage"].get("TotalCount", len(imagenes)),
                "bytes": uso["ImageUsage"].get("TotalSize", datos.get("LayersSize", 0)),
                "sin_usar": (uso["ImageUsage"]["TotalCount"] - uso["ImageUsage"].get("ActiveCount", 0)
                             if "TotalCount" in uso["ImageUsage"] else sum(1 for i in imagenes if not i.get("Containers"))),
                "recuperable": uso["ImageUsage"].get(
                    "Reclaimable", sum(i.get("Size", 0) - max(0, i.get("SharedSize", 0)) for i in colgadas)),
                "colgadas": len(colgadas),
            },
            "contenedores": {
                "total": len(contenedores),
                "bytes": uso["ContainerUsage"].get("TotalSize", sum(c.get("SizeRw", 0) or 0 for c in contenedores)),
                "recuperable": uso["ContainerUsage"].get(
                    "Reclaimable", sum(c.get("SizeRw", 0) or 0 for c in contenedores if c.get("State") != "running")),
            },
            "volumenes": {
                "total": len(volumenes),
                "bytes": uso["VolumeUsage"].get("TotalSize", sum(tamano_volumen(v) for v in volumenes)),
                "sin_usar": sum(1 for v in volumenes if (v.get("UsageData") or {}).get("RefCount") == 0),
                "recuperable": uso["VolumeUsage"].get(
                    "Reclaimable", sum(tamano_volumen(v) for v in volumenes if (v.get("UsageData") or {}).get("RefCount") == 0)),
            },
            "cache": {
                "bytes": uso["BuildCacheUsage"].get("TotalSize", sum(c.get("Size", 0) for c in cache)),
                "recuperable": sum(c.get("Size", 0) for c in cache if not c.get("InUse") and not c.get("Shared")),
            },
        }

    def escuchar(self, aviso: Callable[[dict[str, Any]], None], parar: threading.Event) -> None:
        """Sigue el flujo /events y llama a `aviso` por cada evento de contenedor.

        Si Docker se reinicia o el socket desaparece, vuelve a intentarlo.
        """
        filtros = quote(json.dumps({"type": ["container"]}))
        while not parar.is_set():
            conexion = ConexionUnix(self.socket, timeout=None)  # type: ignore[arg-type]
            try:
                conexion.request("GET", f"{API}/events?filters={filtros}", headers={"Host": "docker"})
                respuesta = conexion.getresponse()
                while not parar.is_set():
                    linea = respuesta.readline()
                    if not linea:
                        break
                    try:
                        aviso(json.loads(linea))
                    except (ValueError, KeyError):
                        continue
            except OSError:
                pass
            finally:
                conexion.close()
            parar.wait(10)


def _mensaje(cuerpo: bytes) -> str | None:
    try:
        return json.loads(cuerpo).get("message")
    except (ValueError, AttributeError):
        return None


def _registros(cuerpo: bytes) -> list[dict[str, Any]]:
    """Separa el flujo multiplexado de Docker (cabecera de 8 bytes por trozo)."""
    lineas: list[dict[str, Any]] = []

    def anadir(flujo: str, texto: str) -> None:
        for linea in texto.splitlines():
            momento, _, mensaje = linea.partition(" ")
            lineas.append({"ts": _fecha(momento), "flujo": flujo, "texto": mensaje})

    if len(cuerpo) >= 8 and cuerpo[0] in (0, 1, 2) and cuerpo[1:4] == b"\0\0\0":
        posicion = 0
        while posicion + 8 <= len(cuerpo):
            tipo = cuerpo[posicion]
            tamano = int.from_bytes(cuerpo[posicion + 4 : posicion + 8], "big")
            trozo = cuerpo[posicion + 8 : posicion + 8 + tamano]
            anadir("error" if tipo == 2 else "salida", trozo.decode("utf-8", "replace"))
            posicion += 8 + tamano
    else:
        anadir("salida", cuerpo.decode("utf-8", "replace"))
    return lineas


def _contenedor(resumen: dict[str, Any], detalle: dict[str, Any]) -> dict[str, Any]:
    etiquetas = resumen.get("Labels") or {}
    estado = detalle.get("State") or {}
    salud = (estado.get("Health") or {}).get("Status")
    ultimo_chequeo = ((estado.get("Health") or {}).get("Log") or [{}])[-1]
    puertos = []
    for puerto in resumen.get("Ports") or []:
        if puerto.get("PublicPort"):
            puertos.append({
                "ip": puerto.get("IP") or "0.0.0.0",
                "publico": puerto["PublicPort"],
                "privado": puerto.get("PrivatePort"),
                "protocolo": puerto.get("Type", "tcp"),
            })
    # Docker publica cada puerto en IPv4 e IPv6: nos quedamos con uno.
    vistos, unicos = set(), []
    for puerto in puertos:
        clave = (puerto["publico"], puerto["protocolo"], puerto["ip"] in ("0.0.0.0", "::"))
        if clave not in vistos:
            vistos.add(clave)
            unicos.append(puerto)
    nombre = (resumen.get("Names") or ["/?"])[0].lstrip("/")
    return {
        "id": resumen["Id"][:12],
        "nombre": nombre,
        # La lista de Docker enseña un identificador si la etiqueta ya es de otra imagen; el detalle, no.
        "imagen": (detalle.get("Config") or {}).get("Image") or resumen.get("Image"),
        "imagen_id": (detalle.get("Image") or "")[7:19],
        "imagen_digest": detalle.get("Image") or "",
        "estado": estado.get("Status") or resumen.get("State"),
        "salud": salud,
        "salud_detalle": (ultimo_chequeo.get("Output") or "").strip()[-300:] if salud == "unhealthy" else None,
        "codigo_salida": estado.get("ExitCode"),
        "oom": bool(estado.get("OOMKilled")),
        "error": estado.get("Error") or None,
        "iniciado": _fecha(estado.get("StartedAt")),
        "terminado": _fecha(estado.get("FinishedAt")),
        "creado": resumen.get("Created"),
        "reinicios": detalle.get("RestartCount", 0),
        "politica": ((detalle.get("HostConfig") or {}).get("RestartPolicy") or {}).get("Name") or "no",
        "proyecto": etiquetas.get("com.docker.compose.project"),
        "servicio": etiquetas.get("com.docker.compose.service"),
        "carpeta": etiquetas.get("com.docker.compose.project.working_dir"),
        "ficheros_compose": [f for f in (etiquetas.get("com.docker.compose.project.config_files") or "").split(",") if f],
        "hash_compose": etiquetas.get("com.docker.compose.config-hash"),
        "revision": etiquetas.get("org.opencontainers.image.revision"),
        "fuente": etiquetas.get("org.opencontainers.image.source"),
        "titulo": etiquetas.get("org.opencontainers.image.title"),
        "watchtower": etiquetas.get("com.centurylinklabs.watchtower.enable") == "true",
        # Los de un simulacro de restauración también se van solos: no son otra app ni una caída.
        "una_vez": etiquetas.get("com.docker.compose.oneoff") == "True" or "simulacro" in etiquetas,
        "perdido": False,
        "puertos": unicos,
    }


def _devolver_a_su_proyecto(contenedores: list[dict[str, Any]]) -> None:
    """Reconoce los contenedores de Compose que han perdido la etiqueta del proyecto y los marca como perdidos.

    Pasa cuando la imagen se construyó en este equipo con `docker compose build`, que deja esas etiquetas dentro de la
    imagen: al cambiarla por la del registro, Watchtower las da por heredadas y no las copia. El contenedor sigue
    funcionando, pero Compose deja de verlo y `docker compose up` falla porque el nombre ya está cogido.
    """
    por_fichero = {tuple(c["ficheros_compose"]): c["proyecto"] for c in contenedores if c["proyecto"] and c["ficheros_compose"]}
    for c in contenedores:
        if c["proyecto"] or not c["ficheros_compose"]:
            continue
        # Lo dicen sus compañeros; si no queda ninguno, el nombre (tienda-app-1) o la carpeta, que es lo que usa Compose.
        partes = re.fullmatch(r"(.+)-[^-]+-\d+", c["nombre"])
        c["proyecto"] = (por_fichero.get(tuple(c["ficheros_compose"])) or (partes[1] if partes else None)
                         or Path(c["carpeta"] or c["nombre"]).name.lower())
        servicio = re.fullmatch(re.escape(c["proyecto"]) + r"-(.+)-\d+", c["nombre"])
        c["servicio"] = c["servicio"] or (servicio[1] if servicio else None)
        c["perdido"] = True


def nombre_valido(nombre: str) -> bool:
    return bool(_NOMBRE.match(nombre or ""))


def hashes_compose(carpeta: str, ficheros: list[str], proyecto: str) -> dict[str, str]:
    """Hash de la configuración actual de cada servicio, como lo calcula Compose."""
    orden = ["docker", "compose", "--project-directory", carpeta, "-p", proyecto]
    for fichero in ficheros:
        orden += ["-f", fichero]
    salida = ejecutar([*orden, "config", "--hash", "*"], cwd=carpeta, timeout=30)
    hashes = {}
    for linea in salida.splitlines():
        partes = linea.split()
        if len(partes) == 2:
            hashes[partes[0]] = partes[1]
    return hashes


class FuenteDocker(Fuente):
    nombre = "docker"
    intervalo = 20.0

    def __init__(self, cliente: ClienteDocker) -> None:
        self.cliente = cliente

    def recoger(self) -> dict[str, Any]:
        return {"contenedores": self.cliente.contenedores()}


class FuenteConsumo(Fuente):
    """CPU y memoria de cada contenedor. La CPU es el tanto por ciento de todo el equipo, no de un núcleo."""

    nombre = "consumo"
    intervalo = 30.0
    GUARDAR = 300  # segundos entre puntos del historial

    def __init__(self, cliente: ClienteDocker, almacen: Any, memoria_total: Callable[[], int]) -> None:
        self.cliente = cliente
        self.almacen = almacen
        self.memoria_total = memoria_total
        self._previas: dict[str, dict[str, int]] = {}
        self._tramo: dict[str, list[tuple[float, int]]] = {}
        self._guardado = time.time()

    def recoger(self) -> dict[str, Any]:
        total = self.memoria_total()
        medidas = {n: m for n in self.cliente.en_marcha() if (m := self.cliente.medir(n))}
        resultado = {}
        for nombre, medida in medidas.items():
            previa = self._previas.get(nombre)
            cpu = None
            # Tras un reinicio los contadores empiezan de cero: esa vuelta no dice nada.
            if previa and medida["sistema"] > previa["sistema"] and medida["cpu"] >= previa["cpu"]:
                cpu = round(100 * (medida["cpu"] - previa["cpu"]) / (medida["sistema"] - previa["sistema"]), 2)
                self._tramo.setdefault(nombre, []).append((cpu, medida["memoria"]))
            # Sin límite propio, Docker da como límite la memoria del equipo.
            limite = medida["limite"] if 0 < medida["limite"] < total * 0.98 else None
            resultado[nombre] = {"cpu": cpu, "memoria": medida["memoria"], "limite": limite}
        self._previas = medidas
        ahora = time.time()
        if ahora - self._guardado >= self.GUARDAR:
            self._guardado = ahora
            self.almacen.guardar_consumo(int(ahora), {
                nombre: (sum(c for c, _ in puntos) / len(puntos), max(m for _, m in puntos))
                for nombre, puntos in self._tramo.items()})
            self._tramo = {}
        return {"contenedores": resultado}


class FuenteCompose(Fuente):
    """Compara la configuración de cada proyecto de Compose con la de sus contenedores."""

    nombre = "compose"
    intervalo = 600.0

    def __init__(self, cliente: ClienteDocker) -> None:
        self.cliente = cliente
        self._faltaban: dict[str, set[str]] = {}

    def recoger(self) -> dict[str, Any]:
        proyectos: dict[str, dict[str, Any]] = {}
        for contenedor in self.cliente.contenedores():
            if not contenedor["proyecto"] or contenedor["una_vez"] or not contenedor["carpeta"]:
                continue
            proyecto = proyectos.setdefault(contenedor["proyecto"], {
                "carpeta": contenedor["carpeta"],
                "ficheros": contenedor["ficheros_compose"],
                "contenedores": [],
            })
            proyecto["contenedores"].append(contenedor)

        resultado = {}
        faltaban, self._faltaban = self._faltaban, {}
        for nombre, proyecto in proyectos.items():
            entrada: dict[str, Any] = {"carpeta": proyecto["carpeta"], "desfasados": [], "faltan": [], "error": None}
            if not all(Path(f).exists() for f in proyecto["ficheros"]):
                entrada["error"] = "el docker-compose.yml ya no está donde se lanzó"
            else:
                try:
                    hashes = hashes_compose(proyecto["carpeta"], proyecto["ficheros"], nombre)
                    for contenedor in proyecto["contenedores"]:
                        actual = hashes.get(contenedor["servicio"] or "")
                        if actual and contenedor["hash_compose"] and actual != contenedor["hash_compose"]:
                            entrada["desfasados"].append(contenedor["nombre"])
                    # Un contenedor borrado no está parado: no está. Se dice a la segunda, porque al actualizarse una
                    # imagen el contenedor desaparece unos segundos.
                    hay = {c["servicio"] for c in proyecto["contenedores"]}
                    if None not in hay:  # de uno que ha perdido las etiquetas no siempre se sabe qué servicio es
                        self._faltaban[nombre] = set(hashes) - hay
                        entrada["faltan"] = sorted(self._faltaban[nombre] & faltaban.get(nombre, set()))
                except OrdenFallida as error:
                    entrada["error"] = str(error)
            resultado[nombre] = entrada
        return {"proyectos": resultado}


class FuenteDiscoDocker(Fuente):
    nombre = "docker_disco"
    intervalo = 1800.0

    def __init__(self, cliente: ClienteDocker) -> None:
        self.cliente = cliente

    def recoger(self) -> dict[str, Any]:
        return self.cliente.uso_disco()

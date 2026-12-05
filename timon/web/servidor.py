"""Servidor HTTP de Timón: API JSON, eventos en directo (SSE) y la web.

Solo biblioteca estándar. Pensado para escuchar en 127.0.0.1 detrás de un túnel
(Cloudflare, Tailscale…) que pone el HTTPS.
"""

from __future__ import annotations

import gzip
import ipaddress
import json
import logging
import mimetypes
import re
import threading
import time
from datetime import date, datetime, timedelta
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlsplit

from .. import __version__, rutas
from ..claude import ErrorEncargo
from ..fuentes import docker as fdocker
from ..fuentes import git as fgit
from ..fuentes import systemd as fsystemd
from ..nucleo import Timon
from ..pendientes import ErrorValidacion, analizar
from ..seguridad import DURACION_SESION, Limitador, Sesiones, comprobar_clave, guardar_clave, leer_clave

log = logging.getLogger("timon.web")

ESTATICOS = Path(__file__).parent / "estaticos"
COOKIE = "timon_sesion"
MAX_CUERPO = 64 * 1024
MAX_SSE = 40
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
    "connect-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
    "form-action 'self'; object-src 'none'"
)
CABECERAS_SEGURIDAD = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
REDES_TAILSCALE = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))
COMPRIMIBLES = ("application/json", "text/", "application/javascript", "image/svg+xml", "application/manifest+json")


class ErrorHTTP(Exception):
    def __init__(self, estado: int, mensaje: str) -> None:
        super().__init__(mensaje)
        self.estado = estado
        self.mensaje = mensaje


class Peticion:
    def __init__(self, manejador: "Manejador", metodo: str) -> None:
        self.manejador = manejador
        self.metodo = metodo
        partes = urlsplit(manejador.path)
        self.ruta = unquote(partes.path)
        self.consulta = {k: v[-1] for k, v in parse_qs(partes.query).items()}
        self.cabeceras = manejador.headers
        self.parametros: dict[str, str] = {}
        self._cuerpo: Any = None

    @property
    def cookies(self) -> dict[str, str]:
        galleta = SimpleCookie()
        try:
            galleta.load(self.cabeceras.get("Cookie", ""))
        except Exception:
            return {}
        return {k: v.value for k, v in galleta.items()}

    def json(self) -> dict[str, Any]:
        if self._cuerpo is None:
            largo = int(self.cabeceras.get("Content-Length") or 0)
            if largo > MAX_CUERPO:
                raise ErrorHTTP(413, "La petición es demasiado grande.")
            crudo = self.manejador.rfile.read(largo) if largo else b""
            try:
                self._cuerpo = json.loads(crudo or b"{}")
            except ValueError as error:
                raise ErrorHTTP(400, "El cuerpo no es JSON válido.") from error
            if not isinstance(self._cuerpo, dict):
                raise ErrorHTTP(400, "Se esperaba un objeto JSON.")
        return self._cuerpo

    @property
    def ip(self) -> str:
        remota = self.manejador.client_address[0]
        try:
            de_confianza = ipaddress.ip_address(remota).is_loopback
        except ValueError:
            de_confianza = False
        if de_confianza:
            for cabecera in ("CF-Connecting-IP", "X-Real-IP"):
                if self.cabeceras.get(cabecera):
                    return self.cabeceras[cabecera].strip()
            reenviada = self.cabeceras.get("X-Forwarded-For")
            if reenviada:
                return reenviada.split(",")[0].strip()
        return remota

    @property
    def es_local(self) -> bool:
        """Directa desde el propio equipo, sin pasar por un túnel ni un proxy."""
        if any(self.cabeceras.get(c) for c in ("CF-Connecting-IP", "X-Forwarded-For", "X-Real-IP", "Forwarded")):
            return False
        try:
            return ipaddress.ip_address(self.manejador.client_address[0]).is_loopback
        except ValueError:
            return False

    @property
    def https(self) -> bool:
        return (self.cabeceras.get("X-Forwarded-Proto") == "https"
                or '"https"' in (self.cabeceras.get("CF-Visitor") or ""))


class Respuesta:
    def __init__(self, cuerpo: Any = None, estado: int = 200, tipo: str | None = None,
                 cabeceras: dict[str, str] | None = None) -> None:
        self.estado = estado
        self.cabeceras = cabeceras or {}
        if isinstance(cuerpo, bytes):
            self.cuerpo = cuerpo
            self.tipo = tipo or "application/octet-stream"
        elif cuerpo is None and estado in (204, 304):
            self.cuerpo = b""
            self.tipo = tipo or "text/plain"
        else:
            self.cuerpo = json.dumps(cuerpo, ensure_ascii=False, separators=(",", ":"), default=str).encode()
            self.tipo = tipo or "application/json; charset=utf-8"


Ruta = tuple[str, re.Pattern[str], Callable[["Api", Peticion], Respuesta], bool]


class Api:
    """Las operaciones de la API. Cada método recibe la petición y devuelve una respuesta."""

    def __init__(self, timon: Timon) -> None:
        self.timon = timon
        self.sesiones = Sesiones(timon.almacen)
        self.limitador = Limitador(timon.almacen)
        self.sse_activos = threading.BoundedSemaphore(MAX_SSE)
        self.rutas: list[Ruta] = []
        self._registrar()

    def _ruta(self, metodo: str, patron: str, funcion: Callable[["Api", Peticion], Respuesta], sesion: bool = True) -> None:
        self.rutas.append((metodo, re.compile("^" + patron + "$"), funcion, sesion))

    def _registrar(self) -> None:
        r = self._ruta
        r("GET", "/salud", Api.salud, False)
        r("GET", "/api/sesion", Api.sesion, False)
        r("POST", "/api/entrar", Api.entrar, False)
        r("POST", "/api/salir", Api.salir, False)
        r("POST", "/api/clave", Api.clave, False)
        r("GET", "/api/estado", Api.estado)
        r("GET", "/api/metricas", Api.metricas)
        r("POST", "/api/actualizar", Api.actualizar)
        r("POST", "/api/repos/fetch", Api.fetch_todos)
        r("POST", r"/api/repos/(?P<repo>[^/]+)/fetch", Api.fetch)
        r("GET", r"/api/repos/(?P<repo>[^/]+)/diff", Api.diff)
        r("GET", r"/api/repos/(?P<repo>[^/]+)/commit/(?P<sha>[0-9a-f]{7,40})", Api.commit)
        r("GET", r"/api/registros/contenedor/(?P<nombre>[^/]+)", Api.registros_contenedor)
        r("GET", r"/api/registros/unidad/(?P<nombre>[^/]+)", Api.registros_unidad)
        r("POST", r"/api/contenedores/(?P<nombre>[^/]+)/(?P<accion>reiniciar|arrancar|parar|eliminar)", Api.accion_contenedor)
        r("POST", r"/api/unidades/(?P<nombre>[^/]+)/(?P<accion>reiniciar|arrancar|parar)", Api.accion_unidad)
        r("GET", "/api/pendientes", Api.pendientes)
        r("POST", "/api/pendientes", Api.crear_pendiente)
        r("POST", "/api/pendientes/analizar", Api.analizar_pendiente)
        r("PATCH", r"/api/pendientes/(?P<id>\d+)", Api.cambiar_pendiente)
        r("DELETE", r"/api/pendientes/(?P<id>\d+)", Api.borrar_pendiente)
        r("GET", r"/api/notas/(?P<app>[a-z0-9._-]+)", Api.nota)
        r("PUT", r"/api/notas/(?P<app>[a-z0-9._-]+)", Api.guardar_nota)
        r("POST", "/api/silencios", Api.silenciar)
        r("DELETE", r"/api/silencios/(?P<id>.+)", Api.quitar_silencio)
        r("GET", "/api/bitacora", Api.bitacora)
        r("GET", "/api/claude", Api.claude)
        r("POST", "/api/claude", Api.encargar)
        r("GET", r"/api/claude/(?P<id>\d+)", Api.encargo)
        r("POST", r"/api/claude/(?P<id>\d+)/seguir", Api.seguir_encargo)
        r("POST", r"/api/claude/(?P<id>\d+)/cancelar", Api.cancelar_encargo)
        r("GET", "/api/preferencias", Api.preferencias)
        r("PUT", "/api/preferencias", Api.guardar_preferencias)

    # -------------------------------------------------------------- sesión
    def sesion_valida(self, peticion: Peticion) -> bool:
        return self.sesiones.valida(peticion.cookies.get(COOKIE))

    def salud(self, peticion: Peticion) -> Respuesta:
        return Respuesta({"ok": True, "version": __version__})

    def sesion(self, peticion: Peticion) -> Respuesta:
        return Respuesta({
            "autenticado": self.sesion_valida(peticion),
            "tiene_clave": leer_clave(rutas.fichero_clave()) is not None,
            "local": peticion.es_local,
            "version": __version__,
        })

    def _galleta(self, peticion: Peticion, valor: str, edad: int) -> str:
        partes = [f"{COOKIE}={valor}", "Path=/", "HttpOnly", "SameSite=Strict", f"Max-Age={edad}"]
        if peticion.https:
            partes.append("Secure")
        return "; ".join(partes)

    def entrar(self, peticion: Peticion) -> Respuesta:
        ip = peticion.ip
        espera = self.limitador.bloqueado(ip)
        if espera:
            minutos = max(1, round(espera / 60))
            raise ErrorHTTP(429, f"Demasiados intentos. Prueba otra vez dentro de {minutos} min.")
        guardada = leer_clave(rutas.fichero_clave())
        if not guardada:
            raise ErrorHTTP(409, "Todavía no hay clave. Créala con: python3 -m timon clave")
        clave = str(peticion.json().get("clave") or "")
        if not clave or not comprobar_clave(clave, guardada):
            self.limitador.fallo(ip)
            time.sleep(0.4)
            raise ErrorHTTP(401, "Esa clave no es.")
        self.limitador.exito(ip)
        token = self.sesiones.crear(peticion.cabeceras.get("User-Agent", ""))
        return Respuesta({"ok": True}, cabeceras={"Set-Cookie": self._galleta(peticion, token, DURACION_SESION)})

    def salir(self, peticion: Peticion) -> Respuesta:
        self.sesiones.cerrar(peticion.cookies.get(COOKIE))
        return Respuesta({"ok": True}, cabeceras={"Set-Cookie": self._galleta(peticion, "", 0)})

    def clave(self, peticion: Peticion) -> Respuesta:
        datos = peticion.json()
        nueva = str(datos.get("nueva") or "")
        guardada = leer_clave(rutas.fichero_clave())
        if guardada:
            if not self.sesion_valida(peticion):
                raise ErrorHTTP(401, "Entra primero.")
            if not comprobar_clave(str(datos.get("actual") or ""), guardada):
                raise ErrorHTTP(403, "La clave actual no es correcta.")
        elif not peticion.es_local:
            raise ErrorHTTP(403, "La primera clave solo se puede crear desde el propio equipo.")
        if len(nueva) < 10:
            raise ErrorHTTP(400, "La clave necesita al menos 10 caracteres.")
        guardar_clave(rutas.fichero_clave(), nueva)
        if guardada:
            self.timon.almacen.ejecutar("DELETE FROM sesiones")
        token = self.sesiones.crear(peticion.cabeceras.get("User-Agent", ""))
        return Respuesta({"ok": True}, cabeceras={"Set-Cookie": self._galleta(peticion, token, DURACION_SESION)})

    # -------------------------------------------------------------- estado
    def estado(self, peticion: Peticion) -> Respuesta:
        etiqueta = f'W/"{self.timon.estado.version}-{len(self.timon.estado.cuerpo)}"'
        if peticion.cabeceras.get("If-None-Match") == etiqueta:
            return Respuesta(None, 304, cabeceras={"ETag": etiqueta})
        return Respuesta(self.timon.estado.cuerpo, tipo="application/json; charset=utf-8",
                         cabeceras={"ETag": etiqueta, "Cache-Control": "no-cache"})

    def metricas(self, peticion: Peticion) -> Respuesta:
        horas = min(max(int(peticion.consulta.get("horas", "24") or 24), 1), 24 * 7)
        paso = 300 if horas <= 24 else 1800
        historial = self.timon.almacen.metricas(int(time.time()) - horas * 3600, paso)
        return Respuesta({"vivas": self.timon.metricas_vivas(), "historial": historial, "paso": paso})

    def actualizar(self, peticion: Peticion) -> Respuesta:
        fuentes = peticion.json().get("fuentes") or []
        self.timon.planificador.forzar(*[str(f) for f in fuentes if isinstance(f, str)])
        return Respuesta({"ok": True})

    # ---------------------------------------------------------------- repos
    def _repo(self, nombre: str) -> dict[str, Any]:
        repo = self.timon.repo(nombre)
        if not repo:
            raise ErrorHTTP(404, f"No conozco el repo «{nombre}».")
        return repo

    def fetch(self, peticion: Peticion) -> Respuesta:
        self._repo(peticion.parametros["repo"])
        errores = self.timon.fetch(peticion.parametros["repo"])
        return Respuesta({"errores": errores})

    def fetch_todos(self, peticion: Peticion) -> Respuesta:
        return Respuesta({"errores": self.timon.fetch()})

    def diff(self, peticion: Peticion) -> Respuesta:
        repo = self._repo(peticion.parametros["repo"])
        ruta = peticion.consulta.get("ruta", "")
        fichero = next((f for f in repo.get("cambios", {}).get("ficheros", []) if f["ruta"] == ruta), None)
        if not fichero:
            raise ErrorHTTP(404, "Ese fichero ya no tiene cambios.")
        carpeta = Path(repo["ruta"])
        try:
            if fichero["tipo"] == "nuevo":
                return Respuesta(fgit.contenido_nuevo(carpeta, ruta))
            preparado = peticion.consulta.get("preparado") == "1"
            return Respuesta({"tipo": "diff", "diff": fgit.diferencias(carpeta, ruta, preparado)})
        except (OSError, ValueError, fgit.OrdenFallida) as error:
            raise ErrorHTTP(500, str(error)) from error

    def commit(self, peticion: Peticion) -> Respuesta:
        repo = self._repo(peticion.parametros["repo"])
        try:
            return Respuesta(fgit.commit(Path(repo["ruta"]), peticion.parametros["sha"]))
        except (ValueError, fgit.OrdenFallida) as error:
            raise ErrorHTTP(404, str(error)) from error

    # ---------------------------------------------------- docker y systemd
    def _lineas(self, peticion: Peticion) -> int:
        try:
            return min(max(int(peticion.consulta.get("lineas", "300")), 10), 2000)
        except ValueError:
            return 300

    def registros_contenedor(self, peticion: Peticion) -> Respuesta:
        nombre = peticion.parametros["nombre"]
        if not fdocker.nombre_valido(nombre) or not self.timon.contenedor(nombre):
            raise ErrorHTTP(404, f"No hay ningún contenedor «{nombre}».")
        try:
            return Respuesta({"lineas": self.timon.docker.registros(nombre, self._lineas(peticion))})
        except fdocker.ErrorDocker as error:
            raise ErrorHTTP(502, str(error)) from error

    def registros_unidad(self, peticion: Peticion) -> Respuesta:
        nombre = peticion.parametros["nombre"]
        usuario = peticion.consulta.get("usuario", "1") == "1"
        conocidas = {(u["nombre"], u["usuario"]) for u in self.timon.estado.publico.get("unidades", [])}
        if not fsystemd.unidad_valida(nombre) or (nombre, usuario) not in conocidas:
            raise ErrorHTTP(404, f"No vigilo ningún servicio «{nombre}».")
        try:
            return Respuesta({"lineas": fsystemd.registro(nombre, usuario, self._lineas(peticion))})
        except fsystemd.OrdenFallida as error:
            raise ErrorHTTP(502, str(error)) from error

    def accion_contenedor(self, peticion: Peticion) -> Respuesta:
        nombre, accion = peticion.parametros["nombre"], peticion.parametros["accion"]
        contenedor = self.timon.contenedor(nombre) if fdocker.nombre_valido(nombre) else None
        if not contenedor:
            raise ErrorHTTP(404, f"No hay ningún contenedor «{nombre}».")
        if accion == "eliminar" and (contenedor["estado"] == "running" or contenedor["proyecto"]):
            raise ErrorHTTP(409, "Solo se pueden eliminar desde aquí contenedores parados que no son de ningún proyecto.")
        try:
            self.timon.docker.accion(nombre, accion)
        except fdocker.ErrorDocker as error:
            raise ErrorHTTP(502, str(error)) from error
        verbo = {"reiniciar": "reiniciado", "arrancar": "arrancado", "parar": "parado", "eliminar": "eliminado"}[accion]
        self.timon.almacen.anotar("info", "accion", f"Has {verbo} {nombre} desde Timón",
                                  next((a["id"] for a in self.timon.apps if nombre in a["contenedores"]), None))
        self.timon.planificador.forzar("docker")
        return Respuesta({"ok": True})

    def accion_unidad(self, peticion: Peticion) -> Respuesta:
        nombre, accion = peticion.parametros["nombre"], peticion.parametros["accion"]
        if not fsystemd.unidad_valida(nombre) or nombre not in self.timon.unidades_permitidas:
            raise ErrorHTTP(404, f"No puedo tocar «{nombre}»: solo los servicios de tu usuario que vigilo.")
        try:
            fsystemd.accion(nombre, accion, usuario=True)
        except fsystemd.OrdenFallida as error:
            raise ErrorHTTP(502, str(error)) from error
        verbo = {"reiniciar": "reiniciado", "arrancar": "arrancado", "parar": "parado"}[accion]
        self.timon.almacen.anotar("info", "accion", f"Has {verbo} {nombre} desde Timón")
        self.timon.planificador.forzar("systemd")
        return Respuesta({"ok": True})

    # ----------------------------------------------------------- pendientes
    def pendientes(self, peticion: Peticion) -> Respuesta:
        return Respuesta({"pendientes": self.timon.pendientes.lista()})

    def crear_pendiente(self, peticion: Peticion) -> Respuesta:
        datos = dict(peticion.json())
        if datos.get("texto"):
            datos = {**analizar(str(datos["texto"])[:500], self.timon.apps), **{k: v for k, v in datos.items() if k not in ("texto",)}}
        try:
            tarea = self.timon.pendientes.crear(datos)
        except ErrorValidacion as error:
            raise ErrorHTTP(400, str(error)) from error
        self.timon.recomponer()
        return Respuesta(tarea, 201)

    def analizar_pendiente(self, peticion: Peticion) -> Respuesta:
        return Respuesta(analizar(str(peticion.json().get("texto") or "")[:500], self.timon.apps))

    def cambiar_pendiente(self, peticion: Peticion) -> Respuesta:
        try:
            tarea = self.timon.pendientes.cambiar(int(peticion.parametros["id"]), peticion.json())
        except ErrorValidacion as error:
            raise ErrorHTTP(400, str(error)) from error
        if not tarea:
            raise ErrorHTTP(404, "Ese pendiente ya no existe.")
        self.timon.recomponer()
        return Respuesta(tarea)

    def borrar_pendiente(self, peticion: Peticion) -> Respuesta:
        if not self.timon.pendientes.borrar(int(peticion.parametros["id"])):
            raise ErrorHTTP(404, "Ese pendiente ya no existe.")
        self.timon.recomponer()
        return Respuesta(None, 204)

    # ---------------------------------------------------------------- notas
    def nota(self, peticion: Peticion) -> Respuesta:
        fila = self.timon.almacen.uno("SELECT texto, editada FROM notas WHERE app = ?", (peticion.parametros["app"],))
        return Respuesta(fila or {"texto": "", "editada": None})

    def guardar_nota(self, peticion: Peticion) -> Respuesta:
        texto = str(peticion.json().get("texto") or "")
        if len(texto) > 50_000:
            raise ErrorHTTP(400, "La nota es demasiado larga.")
        ahora = int(time.time())
        if texto.strip():
            self.timon.almacen.ejecutar(
                "INSERT INTO notas (app, texto, editada) VALUES (?, ?, ?) "
                "ON CONFLICT (app) DO UPDATE SET texto = excluded.texto, editada = excluded.editada",
                (peticion.parametros["app"], texto, ahora))
        else:
            self.timon.almacen.ejecutar("DELETE FROM notas WHERE app = ?", (peticion.parametros["app"],))
        return Respuesta({"texto": texto, "editada": ahora})

    # ------------------------------------------------------------ silencios
    def silenciar(self, peticion: Peticion) -> Respuesta:
        datos = peticion.json()
        ident = str(datos.get("id") or "")
        aviso = next((a for a in self.timon.estado.publico.get("atencion", []) if a["id"] == ident), None)
        if not aviso:
            raise ErrorHTTP(404, "Ese aviso ya no está.")
        ahora = datetime.now()
        plazos = {
            "hora": ahora + timedelta(hours=1),
            "manana": datetime.combine(date.today() + timedelta(days=1), datetime.min.time()).replace(hour=8),
            "semana": ahora + timedelta(days=7),
        }
        plazo = str(datos.get("hasta") or "cambio")
        if plazo not in (*plazos, "cambio"):
            raise ErrorHTTP(400, "Plazo no válido.")
        hasta = int(plazos[plazo].timestamp()) if plazo in plazos else None
        self.timon.almacen.ejecutar(
            "INSERT INTO silencios (clave, hasta, huella, creado) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (clave) DO UPDATE SET hasta = excluded.hasta, huella = excluded.huella, creado = excluded.creado",
            (ident, hasta, aviso["huella"] if plazo == "cambio" else None, int(time.time())))
        self.timon.recomponer()
        return Respuesta({"ok": True, "hasta": hasta})

    def quitar_silencio(self, peticion: Peticion) -> Respuesta:
        self.timon.almacen.ejecutar("DELETE FROM silencios WHERE clave = ?", (peticion.parametros["id"],))
        self.timon.recomponer()
        return Respuesta(None, 204)

    # ------------------------------------------------------------- bitácora
    def bitacora(self, peticion: Peticion) -> Respuesta:
        c = peticion.consulta
        antes = int(c["antes"]) if c.get("antes", "").isdigit() else None
        nivel = c.get("nivel") if c.get("nivel") in ("ok", "info", "aviso", "critico") else None
        return Respuesta({"eventos": self.timon.almacen.bitacora(antes=antes, app=c.get("app") or None, nivel=nivel,
                                                                 limite=int(c.get("limite", "60") or 60))})

    # -------------------------------------------------------- preferencias
    def preferencias(self, peticion: Peticion) -> Respuesta:
        return Respuesta(self.timon.almacen.recuerdo("preferencias") or {})

    def guardar_preferencias(self, peticion: Peticion) -> Respuesta:
        datos = peticion.json()
        actuales = self.timon.almacen.recuerdo("preferencias") or {}
        if "favoritas" in datos:
            favoritas = datos["favoritas"]
            if not isinstance(favoritas, list) or not all(isinstance(x, str) and len(x) < 80 for x in favoritas):
                raise ErrorHTTP(400, "favoritas tiene que ser una lista de ids.")
            actuales["favoritas"] = favoritas[:60]
        self.timon.almacen.recordar("preferencias", actuales)
        return Respuesta(actuales)

    # ---------------------------------------------------------------- Claude
    def _red_de_confianza(self, peticion: Peticion) -> bool:
        """El propio equipo, la red de casa o Tailscale; no lo que llega por un túnel público."""
        if self.timon.config.claude_desde_internet or peticion.es_local:
            return True
        try:
            ip = ipaddress.ip_address(peticion.ip)
        except ValueError:
            return False
        if ip.is_loopback or ip.is_private and not ip.is_global:
            return not peticion.cabeceras.get("CF-Connecting-IP")
        return any(ip in red for red in REDES_TAILSCALE)

    def _poder_encargar(self, peticion: Peticion) -> None:
        if not self._red_de_confianza(peticion):
            raise ErrorHTTP(403, "Por seguridad, a Claude solo se le pueden pedir cosas desde casa o por Tailscale. "
                                 "Se puede cambiar con desde_internet = true en [claude].")

    def claude(self, peticion: Peticion) -> Respuesta:
        resumen = self.timon.claude.resumen()
        resumen["aqui"] = self._red_de_confianza(peticion)
        return Respuesta({"resumen": resumen, "encargos": self.timon.claude.lista()})

    def _id_encargo(self, peticion: Peticion) -> int:
        return int(peticion.parametros["id"])

    def encargo(self, peticion: Peticion) -> Respuesta:
        ident = self._id_encargo(peticion)
        desde = peticion.consulta.get("desde", "")
        encargo = self.timon.claude.obtener(ident, pasos=not desde.isdigit())
        if not encargo:
            raise ErrorHTTP(404, "Ese encargo no existe.")
        if desde.isdigit():
            encargo["pasos"] = self.timon.claude.pasos(ident, int(desde))
            encargo["parcial"] = True
        return Respuesta(encargo)

    def encargar(self, peticion: Peticion) -> Respuesta:
        self._poder_encargar(peticion)
        cuerpo = peticion.json()
        datos = {k: cuerpo.get(k) for k in ("texto", "modo", "aviso", "app", "repo") if cuerpo.get(k) is not None}
        for clave in ("aviso", "app", "repo", "modo"):
            if clave in datos and (not isinstance(datos[clave], str) or len(datos[clave]) > 300):
                raise ErrorHTTP(400, f"«{clave}» no es válido.")
        try:
            return Respuesta(self.timon.claude.encargar(datos), 201)
        except ErrorEncargo as error:
            raise ErrorHTTP(409 if "esperando" in str(error) else 400, str(error)) from error

    def seguir_encargo(self, peticion: Peticion) -> Respuesta:
        self._poder_encargar(peticion)
        cuerpo = peticion.json()
        try:
            return Respuesta(self.timon.claude.seguir(self._id_encargo(peticion),
                                                     {"texto": cuerpo.get("texto"), "modo": cuerpo.get("modo")}))
        except ErrorEncargo as error:
            raise ErrorHTTP(409, str(error)) from error

    def cancelar_encargo(self, peticion: Peticion) -> Respuesta:
        try:
            return Respuesta(self.timon.claude.cancelar(self._id_encargo(peticion)))
        except ErrorEncargo as error:
            raise ErrorHTTP(404, str(error)) from error

    # ------------------------------------------------------------------ SSE
    def eventos(self, manejador: "Manejador", peticion: Peticion) -> None:
        if not self.sse_activos.acquire(blocking=False):
            manejador.responder(Respuesta({"error": "Demasiadas conexiones abiertas."}, 503))
            return
        try:
            manejador.send_response(200)
            manejador.send_header("Content-Type", "text/event-stream; charset=utf-8")
            manejador.send_header("Cache-Control", "no-cache, no-transform")
            manejador.send_header("X-Accel-Buffering", "no")
            manejador.send_header("Connection", "close")
            for clave, valor in CABECERAS_SEGURIDAD.items():
                manejador.send_header(clave, valor)
            manejador.end_headers()
            manejador.close_connection = True
            ultimo = peticion.cabeceras.get("Last-Event-ID")
            desde = int(ultimo) if ultimo and ultimo.isdigit() else self.timon.estado.secuencia
            manejador.wfile.write(f"retry: 3000\nevent: hola\ndata: {json.dumps({'version': self.timon.estado.version})}\n\n".encode())
            manejador.wfile.flush()
            inicio = time.time()
            while time.time() - inicio < 3600:
                mensajes = self.timon.estado.esperar(desde, 20)
                if not mensajes:
                    manejador.wfile.write(b": latido\n\n")
                for secuencia, tipo, datos in mensajes:
                    desde = secuencia
                    cuerpo = json.dumps(datos, ensure_ascii=False, separators=(",", ":"), default=str)
                    manejador.wfile.write(f"id: {secuencia}\nevent: {tipo}\ndata: {cuerpo}\n\n".encode())
                manejador.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
            pass
        finally:
            self.sse_activos.release()


class Manejador(BaseHTTPRequestHandler):
    server_version = "Timon"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    api: Api

    def log_message(self, formato: str, *args: Any) -> None:
        log.debug("%s %s", self.address_string(), formato % args)

    def responder(self, respuesta: Respuesta, cabeza: bool = False) -> None:
        cuerpo = respuesta.cuerpo
        comprimir = (len(cuerpo) > 1024 and "gzip" in (self.headers.get("Accept-Encoding") or "")
                     and respuesta.tipo.startswith(COMPRIMIBLES))
        if comprimir:
            cuerpo = gzip.compress(cuerpo, compresslevel=5)
        self.send_response(respuesta.estado)
        self.send_header("Content-Type", respuesta.tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        if comprimir:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        for clave, valor in CABECERAS_SEGURIDAD.items():
            self.send_header(clave, valor)
        if "Cache-Control" not in respuesta.cabeceras:
            self.send_header("Cache-Control", "no-store")
        for clave, valor in respuesta.cabeceras.items():
            self.send_header(clave, valor)
        self.end_headers()
        if not cabeza and respuesta.estado not in (204, 304):
            self.wfile.write(cuerpo)

    def do_GET(self) -> None:
        self._despachar("GET")

    def do_HEAD(self) -> None:
        self._despachar("GET", cabeza=True)

    def do_POST(self) -> None:
        self._despachar("POST")

    def do_PUT(self) -> None:
        self._despachar("PUT")

    def do_PATCH(self) -> None:
        self._despachar("PATCH")

    def do_DELETE(self) -> None:
        self._despachar("DELETE")

    def _despachar(self, metodo: str, cabeza: bool = False) -> None:
        peticion = Peticion(self, metodo)
        try:
            if metodo != "GET":
                self._comprobar_origen(peticion)
            if peticion.ruta == "/api/eventos" and metodo == "GET":
                if not self.api.sesion_valida(peticion):
                    raise ErrorHTTP(401, "Entra primero.")
                self.api.eventos(self, peticion)
                return
            if not peticion.ruta.startswith("/api/") and peticion.ruta != "/salud":
                if metodo != "GET":
                    raise ErrorHTTP(405, "Método no permitido.")
                self.responder(self._estatico(peticion), cabeza)
                return
            permitidos = set()
            for metodo_ruta, patron, funcion, sesion in self.api.rutas:
                coincidencia = patron.match(peticion.ruta)
                if not coincidencia:
                    continue
                permitidos.add(metodo_ruta)
                if metodo_ruta != metodo:
                    continue
                if sesion and not self.api.sesion_valida(peticion):
                    raise ErrorHTTP(401, "Entra primero.")
                peticion.parametros = coincidencia.groupdict()
                self.responder(funcion(self.api, peticion), cabeza)
                return
            if permitidos:
                raise ErrorHTTP(405, "Método no permitido.")
            raise ErrorHTTP(404, "No existe.")
        except ErrorHTTP as error:
            self.responder(Respuesta({"error": error.mensaje}, error.estado), cabeza)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            log.exception("error en %s %s", metodo, peticion.ruta)
            try:
                self.responder(Respuesta({"error": "Error interno. Mira el registro de Timón."}, 500), cabeza)
            except OSError:
                pass

    def _comprobar_origen(self, peticion: Peticion) -> None:
        """Las peticiones que cambian algo tienen que venir de la propia web."""
        if peticion.cabeceras.get("X-Timon") != "1":
            raise ErrorHTTP(403, "Falta la cabecera X-Timon.")
        origen = peticion.cabeceras.get("Origin")
        if origen and origen != "null":
            host = urlsplit(origen).netloc
            if host and host != peticion.cabeceras.get("Host"):
                raise ErrorHTTP(403, "Origen no permitido.")

    def _estatico(self, peticion: Peticion) -> Respuesta:
        ruta = peticion.ruta
        if ruta in ("/sw.js", "/manifest.webmanifest", "/favicon.ico"):
            relativa = ruta.lstrip("/").replace("favicon.ico", "iconos/icono.svg")
        elif ruta.startswith("/estaticos/"):
            relativa = ruta.removeprefix("/estaticos/")
        else:
            relativa = "index.html"  # la web es una sola página; el resto de rutas las resuelve el navegador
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


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def crear(timon: Timon, host: str, puerto: int) -> Servidor:
    api = Api(timon)
    manejador = type("ManejadorTimon", (Manejador,), {"api": api})
    return Servidor((host, puerto), manejador)

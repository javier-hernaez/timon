"""Servidor HTTP de Timón: API JSON, eventos en directo (SSE) y la web.

Solo biblioteca estándar. Pensado para escuchar en 127.0.0.1 detrás de un túnel
(Cloudflare, Tailscale…) que pone el HTTPS.

Defensas, además de la clave y las sesiones (ver seguridad.py):
- Solo responde a los nombres que conoce en la cabecera Host (DNS rebinding).
- Lo que cambia algo exige la cabecera X-Timon y el mismo origen (CSRF); la API
  tampoco responde a peticiones de otras webs (Sec-Fetch-Site).
- Cabeceras estrictas (CSP sin nada en línea, sin marcos, aislamiento entre
  orígenes), tope de conexiones a la vez y tiempo máximo para mandar la petición.
- Por HTTPS las cookies llevan el prefijo __Host-: ninguna otra web del mismo
  dominio puede ponerlas ni cambiarlas.
- Lo que cambia la propia seguridad (las llaves de acceso) pide confirmar quién
  eres si hace más de cinco minutos de la última vez.
- /abrir/<app> entrega a cada app un pase firmado (ver pases.py); es la única
  página que puede mandar un formulario fuera, y solo a esa app.
- Desde una sesión se pueden cerrar webs, pero para volver a abrirlas o perdonar a
  alguien hay que confirmar quién eres.
- Los encargos a Claude piden una clave aparte y solo se aceptan desde el propio
  equipo, la red de casa o Tailscale.
"""

from __future__ import annotations

import contextlib
import gzip
import html
import ipaddress
import json
import logging
import mimetypes
import re
import sys
import threading
import time
from datetime import date, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlsplit

from .. import __version__, pases, rutas
from ..claude import ErrorEncargo
from ..equipo import ErrorEquipo
from ..fuentes.docker import nombre_valido
from ..fuentes.systemd import unidad_valida
from ..llaves import ErrorLlave, Llaves
from ..nucleo import Timon
from ..pendientes import ErrorValidacion, analizar
from ..seguridad import (
    DURACION_EQUIPO,
    DURACION_SESION,
    MINIMO_PANEL,
    Cerradura,
    Equipos,
    ErrorGuardia,
    GuardiaClaude,
    Limitador,
    Saturado,
    Sesiones,
    comprobar_clave,
    guardar_clave,
    huella,
    leer_clave,
    problemas_clave,
)
from ..textos import navegador

log = logging.getLogger("timon.web")

ESTATICOS = Path(__file__).parent / "estaticos"
COOKIE = "timon"
COOKIE_EQUIPO = "timon-equipo"
# La que enseña a la puerta de las webs un equipo que ya conoce. De ella solo se guarda el principio, que es como se le nombra.
COOKIE_PUERTA = "__Secure-puerta"
LARGO_EQUIPO = 8
MAX_CUERPO = 64 * 1024
MAX_SSE = 40
MAX_CONEXIONES = 120
TIEMPO_PETICION = 30
TIEMPO_CUERPO = 10.0
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
    "connect-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
    "form-action 'self'; object-src 'none'"
)
CABECERAS_SEGURIDAD = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": ("camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), hid=(), "
                           "midi=(), display-capture=(), clipboard-read=()"),
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Embedder-Policy": "require-corp",
    "X-Permitted-Cross-Domain-Policies": "none",
    "Origin-Agent-Cluster": "?1",
}
HSTS = "max-age=31536000"
# La página que lleva el pase: se manda sola y no deja cargar nada más.
CSP_ABRIR = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; frame-ancestors 'none'; "
             "base-uri 'none'; form-action {origen}")
CSP_ICONO = "default-src 'none'; style-src 'unsafe-inline'; sandbox"  # un SVG abierto suelto no puede ejecutar nada
PAGINA_ABRIR = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{nombre}</title>
<link rel="icon" href="/estaticos/iconos/icono.svg" type="image/svg+xml">
<link rel="stylesheet" href="/estaticos/css/abrir.css">
</head>
<body>
<form method="post" action="{accion}">
<input type="hidden" name="pase" value="{pase}">
<p>Abriendo {nombre}…</p>
<noscript><button>Entrar en {nombre}</button></noscript>
</form>
<script src="/estaticos/js/abrir.js"></script>
</body>
</html>
"""
# Lo que se le puede mandar a la puerta de las webs, con el nivel y el texto que deja en la bitácora.
ORDENES = {
    "vetar": ("info", "Has bloqueado {}"), "perdonar": ("info", "Has desbloqueado {}"),
    "ataque": ("aviso", "Has puesto el modo ataque en {}"), "calma": ("info", "Has quitado el modo ataque en {}"),
    "cortar": ("aviso", "Has cerrado {}"), "abrir": ("info", "Has vuelto a abrir {}"), "expulsar": ("aviso", "Has cerrado las sesiones de {}"),
    "congelar": ("aviso", "Has congelado {}"), "descongelar": ("info", "Has descongelado {}"), "olvidar": ("info", "Has olvidado el equipo «{}»"),
    "pruebas": ("info", "Has guardado pruebas"), "emergencia": ("critico", "Emergencia: lo has cerrado todo"),
    "fin": ("aviso", "Fin de la emergencia: lo has vuelto a abrir todo"),
}
BAJAN_LA_GUARDIA = {"perdonar", "calma", "abrir", "descongelar", "olvidar", "fin"}
DIRECCION = re.compile(r"[0-9A-Fa-f:.]{2,45}(/64)?")
REDES_TAILSCALE = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))
COMPRIMIBLES = ("application/json", "text/", "application/javascript", "image/svg+xml", "application/manifest+json")


class ErrorHTTP(Exception):
    def __init__(self, estado: int, mensaje: str, **datos: Any) -> None:
        super().__init__(mensaje)
        self.estado = estado
        self.mensaje = mensaje
        self.datos = datos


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
        # Una a una: con SimpleCookie, una rara puesta por otra web del mismo dominio dejaría sin leer las demás.
        pares = (trozo.partition("=") for trozo in self.cabeceras.get("Cookie", "").split(";"))
        return {nombre.strip(): valor.strip() for nombre, igual, valor in pares if igual}

    def galleta(self, nombre: str) -> str | None:
        """El valor de una cookie de Timón. Por HTTPS solo vale la que lleva el prefijo __Host-."""
        return self.cookies.get(self.nombre_galleta(nombre))

    def nombre_galleta(self, nombre: str) -> str:
        return f"__Host-{nombre}" if self.https else nombre

    def json(self) -> dict[str, Any]:
        if self._cuerpo is None:
            try:
                self._cuerpo = json.loads(self.manejador.cuerpo or b"{}")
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
                # La última la añade el proxy de este equipo; las anteriores las puede inventar el cliente.
                return reenviada.split(",")[-1].strip()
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
    def pais(self) -> str:
        """El país desde el que se entra, según Cloudflare; vacío si no se sabe."""
        pais = (self.cabeceras.get("CF-IPCountry") or "").strip().upper()
        return pais if re.fullmatch(r"[A-Z][A-Z0-9]", pais) and pais != "XX" else ""

    @property
    def anfitrion(self) -> str:
        """El nombre por el que se entra, sin puerto."""
        return urlsplit("//" + (self.cabeceras.get("Host") or "").strip().lower()).hostname or ""

    @property
    def origen(self) -> str:
        """El origen de la web tal como lo ve el navegador (https://timon.ejemplo.com)."""
        return f"{'https' if self.https else 'http'}://{(self.cabeceras.get('Host') or '').strip().lower()}"

    @property
    def https(self) -> bool:
        return (self.cabeceras.get("X-Forwarded-Proto") == "https"
                or '"https"' in (self.cabeceras.get("CF-Visitor") or ""))


class Respuesta:
    def __init__(self, cuerpo: Any = None, estado: int = 200, tipo: str | None = None,
                 cabeceras: dict[str, str | list[str]] | None = None) -> None:
        self.estado = estado
        self.cabeceras = cabeceras or {}
        if isinstance(cuerpo, bytes):
            self.cuerpo = cuerpo
            self.tipo = tipo or "application/octet-stream"
        elif cuerpo is None and estado in (204, 303, 304):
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
        self.cerradura = Cerradura(rutas.fichero_clave(), timon.config.clave_centinela, timon.config.clave_propia)
        self.sesiones = Sesiones(timon.almacen, self.cerradura)
        self.limitador = Limitador(timon.almacen)
        self.equipos = Equipos(rutas.fichero_secreto())
        self.llaves = Llaves(timon.almacen, rutas.fichero_secreto())
        self.guardia = GuardiaClaude(timon.almacen, rutas.fichero_clave_claude())
        self.hosts: set[str] = set()
        self.sse_activos = threading.BoundedSemaphore(MAX_SSE)
        self._presentando = threading.Lock()
        self.rutas: list[Ruta] = []
        self._registrar()

    def _ruta(self, metodo: str, patron: str, funcion: Callable[["Api", Peticion], Respuesta], sesion: bool = True) -> None:
        self.rutas.append((metodo, re.compile("^" + patron + "$"), funcion, sesion))

    def _registrar(self) -> None:
        r = self._ruta
        r("GET", "/salud", Api.salud, False)
        r("GET", r"/abrir/(?P<app>[a-z0-9._-]+)", Api.abrir, False)
        r("GET", r"/iconos/(?P<app>[a-z0-9._-]+)", Api.icono)
        r("GET", "/api/sesion", Api.sesion, False)
        r("POST", "/api/entrar", Api.entrar, False)
        r("POST", "/api/salir", Api.salir, False)
        r("POST", "/api/clave", Api.clave, False)
        r("POST", "/api/llave/reto", Api.reto_entrar, False)
        r("POST", "/api/llave/entrar", Api.entrar_con_llave, False)
        r("POST", "/api/confirmar/reto", Api.reto_confirmar)
        r("POST", "/api/confirmar", Api.confirmar)
        r("GET", "/api/llaves", Api.lista_llaves)
        r("POST", "/api/llaves/reto", Api.reto_llave)
        r("POST", "/api/llaves", Api.crear_llave)
        r("POST", "/api/llaves/codigos", Api.codigos)
        r("DELETE", r"/api/llaves/(?P<id>[A-Za-z0-9_-]{20,1400})", Api.quitar_llave)
        r("GET", "/api/sesiones", Api.lista_sesiones)
        r("POST", "/api/sesiones/cerrar-otras", Api.cerrar_otras)
        r("GET", "/api/estado", Api.estado)
        r("GET", "/api/metricas", Api.metricas)
        r("GET", "/api/consumo", Api.consumo)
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
        r("GET", "/api/seguridad", Api.seguridad)
        r("POST", rf"/api/seguridad/(?P<orden>{'|'.join(ORDENES)})", Api.mandar_puerta)
        r("GET", "/api/claude", Api.claude)
        r("POST", "/api/claude", Api.encargar)
        r("GET", r"/api/claude/(?P<id>\d+)", Api.encargo)
        r("POST", r"/api/claude/(?P<id>\d+)/seguir", Api.seguir_encargo)
        r("POST", r"/api/claude/(?P<id>\d+)/cancelar", Api.cancelar_encargo)
        r("POST", "/api/claude/bloquear", Api.bloquear_claude)
        r("GET", "/api/preferencias", Api.preferencias)
        r("PUT", "/api/preferencias", Api.guardar_preferencias)

    # -------------------------------------------------------------- sesión
    def permitir_hosts(self, host: str, puerto: int) -> None:
        nombres = {"127.0.0.1", "localhost", "[::1]", host if ":" not in host else f"[{host}]"}
        self.hosts = {f"{n}:{puerto}" for n in nombres} | {d.lower() for d in self.timon.config.dominios}

    def host_permitido(self, peticion: Peticion) -> bool:
        return (peticion.cabeceras.get("Host") or "").strip().lower() in self.hosts

    def sesion_valida(self, peticion: Peticion) -> bool:
        return self.sesiones.valida(peticion.galleta(COOKIE), peticion.pais)

    def salud(self, peticion: Peticion) -> Respuesta:
        """503 si el panel se ha quedado parado. No pide sesión, así que el motivo solo va al registro."""
        bien = not self.timon.problemas()
        return Respuesta({"ok": bien, "version": __version__}, 200 if bien else 503)

    def sesion(self, peticion: Peticion) -> Respuesta:
        token = peticion.galleta(COOKIE)
        situacion = self.sesiones.situacion(token, peticion.pais)
        cookies = self._presentar(peticion, token) if situacion == "abierta" else []
        return Respuesta({
            "autenticado": situacion == "abierta",
            "otro_pais": situacion == "otro_pais",
            "tiene_clave": self.cerradura.puesta,
            "clave_de_centinela": self.cerradura.es_de_centinela,
            "valen_dos_claves": self.cerradura.valen_dos,
            "pide_llave": self._pide_llave(peticion),
            "local": peticion.es_local,
            "navegador": navegador(peticion.cabeceras.get("User-Agent", "")),
            "version": __version__,
        }, cabeceras={"Set-Cookie": cookies})

    @staticmethod
    def _galleta(peticion: Peticion, valor: str, edad: int, nombre: str = COOKIE) -> str:
        partes = [f"{peticion.nombre_galleta(nombre)}={valor}", "Path=/", "HttpOnly", "SameSite=Strict", f"Max-Age={edad}"]
        if peticion.https:
            partes.append("Secure")
        return "; ".join(partes)

    def _abrir_sesion(self, peticion: Peticion, metodo: str) -> Respuesta:
        """Sesión nueva en lugar de la que hubiera, y la marca de que en este equipo ya se ha entrado alguna vez."""
        anterior = peticion.galleta(COOKIE)
        paises = self.sesiones.paises(anterior) | ({peticion.pais} if peticion.pais else set())
        token = self.sesiones.crear(peticion.cabeceras.get("User-Agent", ""), peticion.ip, metodo, paises)
        self.sesiones.cerrar(anterior)
        marca = peticion.galleta(COOKIE_EQUIPO)
        if not self.equipos.reconocer(marca):
            marca = self.equipos.nuevo()
        como = {"clave": "con la contraseña", "llave": "con una llave de acceso", "codigo": "con un código de recuperación"}[metodo]
        self._anotar(peticion, "aviso" if metodo == "codigo" else "info", f"Entrada en Timón {como} desde {peticion.ip}")
        return Respuesta({"ok": True}, cabeceras={"Set-Cookie": [
            self._galleta(peticion, token, DURACION_SESION), self._galleta(peticion, str(marca), DURACION_EQUIPO, COOKIE_EQUIPO),
            *self._presentar(peticion, token)]})

    def _presentar(self, peticion: Peticion, token: str | None) -> list[str]:
        """La cookie con la que la puerta de las webs conocerá este equipo, si aún no lo conoce.

        Cada sesión recibe una: si el navegador no la guarda, no se le hace otra en cada visita.
        """
        dominio = self.timon.puerta().get("dominio")
        if not token or not dominio or not peticion.https or not peticion.anfitrion.endswith(f".{dominio}"):
            return []
        with self._presentando:
            conocidos = {e["id"] for e in self.timon.puerta()["equipos"]}
            trae, suyo = (peticion.cookies.get(COOKIE_PUERTA) or "")[:LARGO_EQUIPO], self.sesiones.equipo(token)
            if trae in conocidos and trae != suyo:
                self.sesiones.poner_equipo(token, trae)
            if trae in conocidos or suyo in conocidos:
                return []
            try:
                cookie = self.timon.equipo.equipo_nuevo(navegador(peticion.cabeceras.get("User-Agent", "")))
            except ErrorEquipo as error:
                log.warning("la puerta de las webs no ha apuntado este equipo: %s", error)
                return []
            self.sesiones.poner_equipo(token, cookie.partition("=")[2][:LARGO_EQUIPO])
            self._releer_puerta()
            return [cookie]

    def _anotar(self, peticion: Peticion, nivel: str, texto: str) -> None:
        """A la bitácora, con quién ha sido, y al momento a las páginas abiertas."""
        detalle = {"ip": peticion.ip, "navegador": peticion.cabeceras.get("User-Agent", "")[:200]}
        if peticion.pais:
            detalle["pais"] = peticion.pais
        self.timon.estado.emitir("bitacora", self.timon.almacen.anotar(nivel, "seguridad", texto, detalle=detalle))

    # ------------------------------------------------------- quién eres
    def _pide_llave(self, peticion: Peticion) -> bool:
        """Desde internet, con una llave puesta, la contraseña sola no basta. En el propio equipo, sí."""
        return not peticion.es_local and self.llaves.hay(peticion.anfitrion)

    def _probar_clave(self, peticion: Peticion) -> str:
        """Comprueba la contraseña (y el código, si hace falta) y devuelve cómo se ha entrado."""
        if not self.cerradura.puesta:
            raise ErrorHTTP(409, "Todavía no hay contraseña. Créala con: python3 -m timon clave")
        datos = peticion.json()
        clave, codigo = str(datos.get("clave") or ""), datos.get("codigo")
        con_codigo = self._pide_llave(peticion)
        ip, equipo = self._intentar(peticion)
        de_quien = self.cerradura.abre(clave)
        if not de_quien or (con_codigo and not self.llaves.gastar_codigo(codigo)):
            # No se dice cuál de las dos falla: sería confirmar la contraseña a quien la está adivinando.
            self._anotar(peticion, "aviso", f"Intento de entrar con {'una contraseña o un código malos' if con_codigo else 'una contraseña mala'} desde {ip}")
            time.sleep(0.4)
            raise ErrorHTTP(401, "La contraseña o el código no son buenos." if con_codigo else "Esa no es la contraseña.")
        self.limitador.exito(ip, equipo)
        # A la de Centinela no le pone requisitos Timón, y desde aquí abre todas las apps: si es débil, se avisa.
        # Entrar con la propia no dice nada de la otra: el aviso se queda como estaba.
        if de_quien == "centinela" or not self.cerradura.valen_dos:
            self.timon.anotar_clave_debil(de_quien == "centinela" and bool(problemas_clave(clave, MINIMO_PANEL)))
        return "codigo" if con_codigo else "clave"

    def _probar_llave(self, peticion: Peticion, para: str) -> str:
        """Comprueba lo que ha firmado una llave de acceso y devuelve su nombre."""
        ip, equipo = self._intentar(peticion)
        try:
            nombre = self.llaves.comprobar(peticion.json(), peticion.anfitrion, peticion.origen, para)
        except ErrorLlave as error:
            self._anotar(peticion, "aviso", f"Llave de acceso rechazada desde {ip}: {error}")
            raise ErrorHTTP(401, "Timón no ha podido comprobar esa llave. Prueba otra vez.") from error
        self.limitador.exito(ip, equipo)
        return nombre

    def _intentar(self, peticion: Peticion) -> tuple[str, str | None]:
        ip, equipo = peticion.ip, self.equipos.reconocer(peticion.galleta(COOKIE_EQUIPO))
        espera = self.limitador.intentar(ip, equipo)
        if espera:
            raise ErrorHTTP(429, f"Demasiados intentos. Prueba otra vez dentro de {max(1, round(espera / 60))} min.")
        return ip, equipo

    def entrar(self, peticion: Peticion) -> Respuesta:
        return self._abrir_sesion(peticion, self._probar_clave(peticion))

    def reto_entrar(self, peticion: Peticion) -> Respuesta:
        return Respuesta(self.llaves.pedir_firma(peticion.anfitrion, "entrar"))

    def entrar_con_llave(self, peticion: Peticion) -> Respuesta:
        self._probar_llave(peticion, "entrar")
        return self._abrir_sesion(peticion, "llave")

    def _para(self, peticion: Peticion, que: str) -> str:
        """Un reto pedido con una sesión solo vale en esa sesión."""
        return f"{que}:{huella(peticion.galleta(COOKIE) or '')}"

    def reto_confirmar(self, peticion: Peticion) -> Respuesta:
        return Respuesta(self.llaves.pedir_firma(peticion.anfitrion, self._para(peticion, "confirmar")))

    def confirmar(self, peticion: Peticion) -> Respuesta:
        """Demostrar otra vez quién eres, con la llave o con la contraseña, sin abrir otra sesión."""
        try:
            if peticion.json().get("firma"):
                self._probar_llave(peticion, self._para(peticion, "confirmar"))
            else:
                self._probar_clave(peticion)
        except ErrorHTTP as error:
            # Un 401 querría decir que la sesión ya no vale, y sigue abierta.
            raise ErrorHTTP(403 if error.estado == 401 else error.estado, error.mensaje) from error
        self.sesiones.confirmar(peticion.galleta(COOKIE))
        return Respuesta({"ok": True})

    def _exigir_confirmada(self, peticion: Peticion) -> None:
        if not self.sesiones.confirmada(peticion.galleta(COOKIE)):
            raise ErrorHTTP(403, "Confirma antes que eres tú.", confirmar=True)

    def salir(self, peticion: Peticion) -> Respuesta:
        self.sesiones.cerrar(peticion.galleta(COOKIE))
        self._sesiones_cambiadas()
        # Lo que el navegador se haya guardado de Timón se va con la sesión.
        return Respuesta({"ok": True}, cabeceras={"Set-Cookie": self._galleta(peticion, "", 0), "Clear-Site-Data": '"cache"'})

    def _sesiones_cambiadas(self) -> None:
        """Despierta a las páginas abiertas: las que se hayan quedado sin sesión dejan de recibir datos en el acto."""
        self.timon.estado.emitir("sesiones", None)

    def lista_sesiones(self, peticion: Peticion) -> Respuesta:
        return Respuesta({"sesiones": self.sesiones.lista(peticion.galleta(COOKIE))})

    def cerrar_otras(self, peticion: Peticion) -> Respuesta:
        cerradas = self.sesiones.cerrar_todas(menos=peticion.galleta(COOKIE))
        self._sesiones_cambiadas()
        self._anotar(peticion, "info", f"Cerradas las demás sesiones de Timón desde {peticion.ip}")
        return Respuesta({"cerradas": cerradas})

    def clave(self, peticion: Peticion) -> Respuesta:
        if self.cerradura.es_de_centinela:
            raise ErrorHTTP(409, "La contraseña es la de Centinela. Se cambia en la terminal: python3 -m centinela clave")
        datos = peticion.json()
        nueva = str(datos.get("nueva") or "")
        if self.cerradura.puesta:
            if not self.sesion_valida(peticion):
                raise ErrorHTTP(401, "Entra primero.")
            ip, equipo = self._intentar(peticion)
            if not self.cerradura.abre(str(datos.get("actual") or "")):
                raise ErrorHTTP(403, "La contraseña actual no es correcta.")
            self.limitador.exito(ip, equipo)
        elif not peticion.es_local:
            raise ErrorHTTP(403, "La primera contraseña solo se puede crear desde el propio equipo.")
        problemas = problemas_clave(nueva, MINIMO_PANEL)
        if problemas:
            raise ErrorHTTP(400, f"La contraseña {problemas[0]}.")
        de_claude = leer_clave(rutas.fichero_clave_claude())
        if de_claude and comprobar_clave(nueva, de_claude):
            raise ErrorHTTP(400, "La contraseña del panel tiene que ser distinta de la de Claude.")
        guardar_clave(rutas.fichero_clave(), nueva)  # las sesiones abiertas con la anterior dejan de valer
        self._sesiones_cambiadas()
        self._anotar(peticion, "aviso", f"Contraseña del panel cambiada desde {peticion.ip}; sesiones cerradas")
        return self._abrir_sesion(peticion, "clave")

    # --------------------------------------------------- llaves de acceso
    def lista_llaves(self, peticion: Peticion) -> Respuesta:
        aqui = peticion.anfitrion
        return Respuesta({
            "llaves": [{**{k: f[k] for k in ("id", "nombre", "creada", "usada")}, "aqui": f["rp"] == aqui, "para": f["rp"]}
                       for f in self.llaves.lista()],
            "codigos": self.llaves.codigos_que_quedan(),
            "confirmada": self.sesiones.confirmada(peticion.galleta(COOKIE)),
        })

    def reto_llave(self, peticion: Peticion) -> Respuesta:
        self._exigir_confirmada(peticion)
        return Respuesta(self.llaves.pedir_nueva(peticion.anfitrion, self._para(peticion, "crear")))

    def crear_llave(self, peticion: Peticion) -> Respuesta:
        self._exigir_confirmada(peticion)
        datos, primera = peticion.json(), not self.llaves.hay()
        nombre = str(datos.get("nombre") or "")
        try:
            self.llaves.anadir(datos, nombre, peticion.anfitrion, peticion.origen, self._para(peticion, "crear"))
        except ErrorLlave as error:
            log.warning("no se ha podido añadir una llave: %s", error)
            raise ErrorHTTP(400, f"No se ha podido añadir la llave: {error}.") from error
        self._anotar(peticion, "aviso", f"Llave de acceso añadida desde {peticion.ip}")
        codigos = None
        if primera:
            # Las sesiones que se abrieron solo con la contraseña ya no cumplen lo que se pide para entrar.
            codigos = self.llaves.codigos_nuevos()
            self.sesiones.cerrar_todas(menos=peticion.galleta(COOKIE))
            self._sesiones_cambiadas()
        self.timon.recomponer()
        return Respuesta({"codigos": codigos}, 201)

    def codigos(self, peticion: Peticion) -> Respuesta:
        self._exigir_confirmada(peticion)
        if not self.llaves.hay():
            raise ErrorHTTP(409, "Los códigos acompañan a una llave de acceso. Añade antes una.")
        self._anotar(peticion, "aviso", f"Códigos de recuperación nuevos, pedidos desde {peticion.ip}")
        return Respuesta({"codigos": self.llaves.codigos_nuevos()})

    def quitar_llave(self, peticion: Peticion) -> Respuesta:
        self._exigir_confirmada(peticion)
        nombre = self.llaves.quitar(peticion.parametros["id"])
        if not nombre:
            raise ErrorHTTP(404, "Esa llave ya no está.")
        self._anotar(peticion, "aviso", f"Llave de acceso «{nombre}» quitada desde {peticion.ip}")
        self.timon.recomponer()
        return Respuesta({"ok": True})

    # ---------------------------------------------------------------- abrir
    def abrir(self, peticion: Peticion) -> Respuesta:
        """Lleva a la app; si sabe recibir un pase, ya con la sesión iniciada."""
        ident = peticion.parametros["app"]
        app = next((a for a in self.timon.apps if a["id"] == ident), None)
        destino = (app.get("url") or app.get("local")) if app else None
        if not app or not destino or not self.sesion_valida(peticion) or (app["solo_aqui"] and not peticion.es_local):
            # La web pide la contraseña y vuelve aquí, o explica por qué no se puede abrir.
            return self.estatico("index.html")
        # A quien no conoce, la puerta de las webs lo manda aquí: que salga ya conocido.
        cookies = self._presentar(peticion, peticion.galleta(COOKIE))
        secreto = pases.secreto(ident) if app.get("pase") else None
        if not secreto:
            return Respuesta(None, 303, cabeceras={"Location": destino, "Set-Cookie": cookies})
        log.info("pase para %s, pedido desde %s", ident, peticion.ip)
        pagina = PAGINA_ABRIR.format(nombre=html.escape(app["nombre"]), accion=html.escape(pases.origen(destino) + app["pase"]),
                                     pase=pases.firmar(secreto, destino))
        return Respuesta(pagina.encode(), tipo="text/html; charset=utf-8", cabeceras={
            "Set-Cookie": cookies,
            "Content-Security-Policy": CSP_ABRIR.format(origen=pases.origen(destino)),
            # Con no-referrer el navegador mandaría «Origin: null», y hay apps que rechazan eso sin mirar el pase.
            "Referrer-Policy": "strict-origin"})

    def icono(self, peticion: Peticion) -> Respuesta:
        icono = self.timon.icono(peticion.parametros["app"])
        if not icono:
            raise ErrorHTTP(404, "Esa app no tiene icono.")
        datos, tipo, version = icono
        fijo = peticion.consulta.get("v") == version
        return Respuesta(datos, tipo=tipo, cabeceras={
            "Content-Security-Policy": CSP_ICONO, "Cache-Control": "private, max-age=31536000, immutable" if fijo else "no-cache"})

    # -------------------------------------------------------------- estado
    def estado(self, peticion: Peticion) -> Respuesta:
        etiqueta = f'W/"{self.timon.estado.version}-{len(self.timon.estado.cuerpo)}"'
        if peticion.cabeceras.get("If-None-Match") == etiqueta:
            return Respuesta(None, 304, cabeceras={"ETag": etiqueta})
        return Respuesta(self.timon.estado.cuerpo, tipo="application/json; charset=utf-8",
                         cabeceras={"ETag": etiqueta, "Cache-Control": "no-cache"})

    @staticmethod
    def _periodo(peticion: Peticion) -> tuple[int, int]:
        """Horas pedidas y segundos por punto para que la gráfica no pase de unos cientos."""
        try:
            horas = min(max(int(peticion.consulta.get("horas", "24")), 1), 24 * 7)
        except ValueError:
            horas = 24
        return horas, 300 if horas <= 24 else 1800

    def consumo(self, peticion: Peticion) -> Respuesta:
        horas, paso = self._periodo(peticion)
        return Respuesta(self.timon.almacen.consumos(int(time.time()) - horas * 3600, paso))

    def metricas(self, peticion: Peticion) -> Respuesta:
        horas, paso = self._periodo(peticion)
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
        return Respuesta(self.timon.equipo.cambios(Path(repo["ruta"]), fichero, peticion.consulta.get("preparado") == "1"))

    def commit(self, peticion: Peticion) -> Respuesta:
        repo = self._repo(peticion.parametros["repo"])
        try:
            return Respuesta(self.timon.equipo.commit(Path(repo["ruta"]), peticion.parametros["sha"]))
        except ErrorEquipo as error:
            raise ErrorHTTP(404, str(error)) from error

    # ---------------------------------------------------- docker y systemd
    def _lineas(self, peticion: Peticion) -> int:
        try:
            return min(max(int(peticion.consulta.get("lineas", "300")), 10), 2000)
        except ValueError:
            return 300

    def registros_contenedor(self, peticion: Peticion) -> Respuesta:
        nombre = peticion.parametros["nombre"]
        if not nombre_valido(nombre) or not self.timon.contenedor(nombre):
            raise ErrorHTTP(404, f"No hay ningún contenedor «{nombre}».")
        return Respuesta({"lineas": self.timon.equipo.registros_contenedor(nombre, self._lineas(peticion))})

    def registros_unidad(self, peticion: Peticion) -> Respuesta:
        nombre = peticion.parametros["nombre"]
        usuario = peticion.consulta.get("usuario", "1") == "1"
        conocidas = {(u["nombre"], u["usuario"]) for u in self.timon.estado.publico.get("unidades", [])}
        if not unidad_valida(nombre) or (nombre, usuario) not in conocidas:
            raise ErrorHTTP(404, f"No vigilo ningún servicio «{nombre}».")
        return Respuesta({"lineas": self.timon.equipo.registros_unidad(nombre, usuario, self._lineas(peticion))})

    def accion_contenedor(self, peticion: Peticion) -> Respuesta:
        nombre, accion = peticion.parametros["nombre"], peticion.parametros["accion"]
        contenedor = self.timon.contenedor(nombre) if nombre_valido(nombre) else None
        if not contenedor:
            raise ErrorHTTP(404, f"No hay ningún contenedor «{nombre}».")
        if accion == "eliminar" and (contenedor["estado"] == "running" or contenedor["proyecto"]):
            raise ErrorHTTP(409, "Solo se pueden eliminar desde aquí contenedores parados que no son de ningún proyecto.")
        self.timon.equipo.accion_contenedor(nombre, accion)
        verbo = {"reiniciar": "reiniciado", "arrancar": "arrancado", "parar": "parado", "eliminar": "eliminado"}[accion]
        self.timon.almacen.anotar("info", "accion", f"Has {verbo} {nombre} desde Timón",
                                  next((a["id"] for a in self.timon.apps if nombre in a["contenedores"]), None))
        self.timon.planificador.forzar("docker")
        return Respuesta({"ok": True})

    def accion_unidad(self, peticion: Peticion) -> Respuesta:
        nombre, accion = peticion.parametros["nombre"], peticion.parametros["accion"]
        if not unidad_valida(nombre) or nombre not in self.timon.unidades_permitidas:
            raise ErrorHTTP(404, f"No puedo tocar «{nombre}»: solo los servicios de tu usuario que vigilo.")
        self.timon.equipo.accion_unidad(nombre, accion)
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

    # ------------------------------------------------- la puerta de las webs
    def seguridad(self, peticion: Peticion) -> Respuesta:
        """A quién ha parado y cómo está cada web. Va aparte de /api/estado porque cambia a cada momento."""
        self.timon.planificador.forzar("puerta", "copias")  # mientras alguien mire la página, que lo próximo que pida esté recién leído
        if not self.timon.con_puerta:
            return Respuesta({"activa": False, "simulacros": self.timon.simulacros()})
        fuente = self.timon.estado.instantanea().get("puerta") or {}
        return Respuesta({**(fuente.get("datos") or {}), "activa": True, "error": fuente.get("error"),
                          "este": self.sesiones.equipo(peticion.galleta(COOKIE)), "simulacros": self.timon.simulacros()})

    def mandar_puerta(self, peticion: Peticion) -> Respuesta:
        if not self.timon.con_puerta:
            raise ErrorHTTP(409, "Las webs no pasan por ninguna puerta: falta «rompeolas» en timon.toml.")
        orden, token = peticion.parametros["orden"], peticion.galleta(COOKIE)
        if orden in BAJAN_LA_GUARDIA:
            self._exigir_confirmada(peticion)
        args, que = self._orden_puerta(peticion, orden)
        if orden == "emergencia" or orden == "expulsar" and args == ["todas"]:
            # De las de Timón solo queda la que da la orden: quien la da tiene que poder seguir.
            self.sesiones.cerrar_todas(menos=token)
            self._sesiones_cambiadas()
            args += [f"--menos={w['id']}" for w in self.timon.puerta().get("webs", []) if w["mando"]][:1]
        try:
            falta = self.timon.equipo.mandar_puerta(orden, args)
        finally:
            self._releer_puerta()
        if orden == "olvidar":
            self.sesiones.cerrar_equipo(args[0])
            self._sesiones_cambiadas()
        nivel, texto = ORDENES[orden]
        self._anotar(peticion, nivel, f"{texto.format(que)}, desde {peticion.ip}")
        return Respuesta({"falta": falta or None})

    def _orden_puerta(self, peticion: Peticion, orden: str) -> tuple[list[str], str]:
        """Los argumentos de la orden, comprobados uno a uno, y cómo se llama aquello a lo que afecta."""
        datos, puerta = peticion.json(), self.timon.puerta()
        pedido = {k: v.strip() for k, v in datos.items() if isinstance(v, str)}
        if orden in ("vetar", "perdonar"):
            direccion = pedido.get("direccion", "")
            if not DIRECCION.fullmatch(direccion):
                raise ErrorHTTP(400, "Eso no es una dirección IP.")
            return [direccion] + ([f"--dias={self._entero(datos, 'dias', 30, 3650)}"] if orden == "vetar" else []), direccion
        if orden == "olvidar":
            equipo = next((e for e in puerta.get("equipos", []) if e["id"] == pedido.get("equipo")), None)
            if not equipo:
                raise ErrorHTTP(404, "Ese equipo ya no está.")
            if equipo["id"] == self.sesiones.equipo(peticion.galleta(COOKIE)):
                raise ErrorHTTP(409, "Es el equipo desde el que estás. Olvídalo desde otro.")
            return [equipo["id"]], equipo["nombre"] or "sin nombre"
        if orden in ("emergencia", "pruebas"):
            motivo = "".join(c for c in pedido.get("motivo", "") if c.isprintable())[:200]
            return [f"--motivo={motivo or 'a mano'}"], ""
        if orden == "fin":
            return [], ""
        if pedido.get("web") == "todas" and orden not in ("congelar", "descongelar"):
            args, que = ["todas"], "todas las webs"
        else:
            web = next((w for w in puerta.get("webs", []) if w["id"] == pedido.get("web") and not w["mando"]), None)
            if not web:
                raise ErrorHTTP(404, "No conozco esa web.")
            args, que = [web["id"]], web["nombre"]
        return args + ([f"--minutos={self._entero(datos, 'minutos', 60, 7 * 24 * 60)}"] if orden == "ataque" else []), que

    @staticmethod
    def _entero(datos: dict[str, Any], clave: str, defecto: int, maximo: int) -> int:
        valor = datos.get(clave, defecto)
        if not isinstance(valor, int) or not 1 <= valor <= maximo or isinstance(valor, bool):
            raise ErrorHTTP(400, f"«{clave}» tiene que ser un número entre 1 y {maximo}.")
        return valor

    def _releer_puerta(self) -> None:
        with contextlib.suppress(ErrorEquipo):  # si no se deja leer, lo dirá la fuente cuando le toque
            self.timon.releer_puerta()

    # -------------------------------------------------------- preferencias
    def preferencias(self, peticion: Peticion) -> Respuesta:
        return Respuesta(self.timon.almacen.recuerdo("preferencias") or {})

    def guardar_preferencias(self, peticion: Peticion) -> Respuesta:
        datos = peticion.json()
        actuales = self.timon.almacen.recuerdo("preferencias") or {}
        for clave in ("orden", "ocultas"):  # del índice de apps
            if clave in datos:
                lista = datos[clave]
                if not isinstance(lista, list) or not all(isinstance(x, str) and len(x) < 80 for x in lista):
                    raise ErrorHTTP(400, f"{clave} tiene que ser una lista de ids.")
                actuales[clave] = lista[:200]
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

    def _autorizar_claude(self, peticion: Peticion, cuerpo: dict[str, Any]) -> Respuesta | None:
        """None si puede encargar; si no, la respuesta de error (que puede cerrar la sesión)."""
        self._poder_encargar(peticion)
        token = peticion.galleta(COOKIE)
        clave = cuerpo.get("clave_claude")
        try:
            self.guardia.autorizar(token, clave if isinstance(clave, str) else None, peticion.ip,
                                   self.timon.config.claude_desbloqueo_minutos)
        except ErrorGuardia as error:
            if not error.cerrar_sesion:
                return Respuesta({"error": error.mensaje}, error.estado)
            self.sesiones.cerrar(token)
            self._sesiones_cambiadas()
            self._anotar(peticion, "critico", f"Clave de Claude incorrecta desde {peticion.ip}: sesión cerrada")
            return Respuesta({"error": error.mensaje}, error.estado, cabeceras={"Set-Cookie": self._galleta(peticion, "", 0)})
        return None

    def _origen(self, peticion: Peticion) -> dict[str, str]:
        return {"ip": peticion.ip, "navegador": peticion.cabeceras.get("User-Agent", "")[:200]}

    def claude(self, peticion: Peticion) -> Respuesta:
        resumen = self.timon.claude.resumen()
        resumen["aqui"] = self._red_de_confianza(peticion)
        resumen.update(self.guardia.estado(peticion.galleta(COOKIE)))
        return Respuesta({"resumen": resumen, "encargos": self.timon.claude.lista()})

    def bloquear_claude(self, peticion: Peticion) -> Respuesta:
        token = peticion.galleta(COOKIE)
        if token:
            self.timon.almacen.ejecutar("UPDATE sesiones SET claude_hasta = 0 WHERE huella = ?", (huella(token),))
        return Respuesta({"ok": True})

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
        cuerpo = peticion.json()
        denegado = self._autorizar_claude(peticion, cuerpo)
        if denegado:
            return denegado
        datos = {k: cuerpo.get(k) for k in ("texto", "modo", "aviso", "app", "repo") if cuerpo.get(k) is not None}
        for clave in ("aviso", "app", "repo", "modo"):
            if clave in datos and (not isinstance(datos[clave], str) or len(datos[clave]) > 300):
                raise ErrorHTTP(400, f"«{clave}» no es válido.")
        try:
            return Respuesta(self.timon.claude.encargar(datos, self._origen(peticion)), 201)
        except ErrorEncargo as error:
            raise ErrorHTTP(409 if "esperando" in str(error) else 400, str(error)) from error

    def seguir_encargo(self, peticion: Peticion) -> Respuesta:
        cuerpo = peticion.json()
        denegado = self._autorizar_claude(peticion, cuerpo)
        if denegado:
            return denegado
        try:
            return Respuesta(self.timon.claude.seguir(self._id_encargo(peticion),
                                                     {"texto": cuerpo.get("texto"), "modo": cuerpo.get("modo")},
                                                     self._origen(peticion)))
        except ErrorEncargo as error:
            raise ErrorHTTP(409, str(error)) from error

    def cancelar_encargo(self, peticion: Peticion) -> Respuesta:
        try:
            return Respuesta(self.timon.claude.cancelar(self._id_encargo(peticion)))
        except ErrorEncargo as error:
            raise ErrorHTTP(404, str(error)) from error

    # ------------------------------------------------------------------ web
    def web(self, peticion: Peticion) -> Respuesta:
        ruta = peticion.ruta
        if ruta in ("/sw.js", "/manifest.webmanifest", "/favicon.ico"):
            return self.estatico(ruta.lstrip("/").replace("favicon.ico", "iconos/icono.svg"))
        if ruta.startswith("/estaticos/"):
            return self.estatico(ruta.removeprefix("/estaticos/"))
        return self.estatico("index.html")  # es una sola página; el resto de rutas las resuelve el navegador

    @staticmethod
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
                if not self.sesion_valida(peticion):  # cerrada desde aquí o desde otro equipo
                    break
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
    timeout = TIEMPO_PETICION  # sin esto, una conexión que no manda nada ocupa un hilo para siempre
    cuerpo = b""
    api: Api

    def log_message(self, formato: str, *args: Any) -> None:
        log.debug("%s %s", self.address_string(), formato % args)

    def parse_request(self) -> bool:
        """Además de lo de siempre, lee el cuerpo entero antes de hacer nada. Lo que quedara sin leer se tomaría por otra petición, y por
        la misma conexión del túnel llegan las de todo el mundo: con eso, cualquiera colaría las suyas entre las de otro."""
        if not super().parse_request():
            return False
        largos = self.headers.get_all("Content-Length") or ["0"]
        if "Transfer-Encoding" in self.headers or len(largos) > 1 or not re.fullmatch(r"[0-9]{1,15}", largos[0]):
            return self._cortar(400, "No se sabe cuánto ocupa la petición.")
        if int(largos[0]) > MAX_CUERPO:
            return self._cortar(413, "La petición es demasiado grande.")
        cuerpo = self._leer_cuerpo(int(largos[0]))
        if cuerpo is None:  # se ha ido a medias o lo manda con cuentagotas
            self.close_connection = True
            return False
        self.cuerpo = cuerpo
        return True

    def _leer_cuerpo(self, largo: int) -> bytes | None:
        """El plazo es para el cuerpo entero: el de la conexión vuelve a empezar con cada byte que llega."""
        limite = time.monotonic() + TIEMPO_CUERPO
        cuerpo = b""
        try:
            while len(cuerpo) < largo:
                self.connection.settimeout(max(0.01, limite - time.monotonic()))
                trozo = self.rfile.read1(largo - len(cuerpo))
                if not trozo or time.monotonic() > limite:
                    return None
                cuerpo += trozo
        except TimeoutError:
            return None
        self.connection.settimeout(self.timeout)
        return cuerpo

    def _cortar(self, estado: int, mensaje: str) -> bool:
        self.responder(Respuesta({"error": mensaje}, estado, cabeceras={"Connection": "close"}))
        return False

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
        if self.headers.get("X-Forwarded-Proto") == "https" or '"https"' in (self.headers.get("CF-Visitor") or ""):
            self.send_header("Strict-Transport-Security", HSTS)
        # Las de la respuesta sustituyen a las generales: dos CSP a la vez se aplicarían las dos.
        for clave, valor in {**CABECERAS_SEGURIDAD, "Cache-Control": "no-store", **respuesta.cabeceras}.items():
            for uno in valor if isinstance(valor, list) else [valor]:
                self.send_header(clave, uno)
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
            if not self.api.host_permitido(peticion):
                raise ErrorHTTP(421, "Timón no responde a ese nombre. Si entras por un túnel, añádelo a dominios en [general].")
            if metodo != "GET":
                self._comprobar_origen(peticion)
            elif peticion.ruta.startswith("/api/") and peticion.cabeceras.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
                raise ErrorHTTP(403, "Origen no permitido.")
            if peticion.ruta == "/api/eventos" and metodo == "GET":
                if not self.api.sesion_valida(peticion):
                    raise ErrorHTTP(401, "Entra primero.")
                self.api.eventos(self, peticion)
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
            if permitidos or (metodo != "GET" and not peticion.ruta.startswith("/api/")):
                raise ErrorHTTP(405, "Método no permitido.")
            if peticion.ruta.startswith("/api/"):
                raise ErrorHTTP(404, "No existe.")
            self.responder(self.api.web(peticion), cabeza)
        except ErrorHTTP as error:
            self.responder(Respuesta({"error": error.mensaje, **error.datos}, error.estado), cabeza)
        except Saturado:
            self.responder(Respuesta({"error": "Hay demasiadas entradas a la vez. Prueba otra vez en un momento."}, 503), cabeza)
        except ErrorEquipo as error:
            self.responder(Respuesta({"error": str(error)}, 502), cabeza)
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
        if peticion.cabeceras.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
            raise ErrorHTTP(403, "Origen no permitido.")
        origen = peticion.cabeceras.get("Origin")
        if origen and origen != "null":
            host = urlsplit(origen).netloc
            if host and host != peticion.cabeceras.get("Host"):
                raise ErrorHTTP(403, "Origen no permitido.")


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._plazas = threading.BoundedSemaphore(MAX_CONEXIONES)

    def handle_error(self, request: Any, client_address: Any) -> None:
        # Un navegador que corta la conexión no es un fallo: sin esto, cada corte deja una traza en el registro.
        if not isinstance(sys.exception(), ConnectionError):
            super().handle_error(request, client_address)

    def process_request(self, request: Any, client_address: Any) -> None:
        # Un tope de conexiones a la vez: cada una es un hilo.
        if not self._plazas.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._plazas.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._plazas.release()


def crear(timon: Timon, host: str, puerto: int) -> Servidor:
    api = Api(timon)
    manejador = type("ManejadorTimon", (Manejador,), {"api": api})
    servidor = Servidor((host, puerto), manejador)
    api.permitir_hosts(host, servidor.server_address[1])
    return servidor

"""Servidor HTTP de Timón: API JSON (ver api/), eventos en directo (SSE) y la web.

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

import gzip
import json
import logging
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

from ..equipo import ErrorEquipo
from ..nucleo import Timon
from ..seguridad import Saturado
from .api import Api
from .ficheros import pagina
from .protocolo import CABECERAS_SEGURIDAD, ErrorHTTP, Peticion, Respuesta

log = logging.getLogger("timon.web")

MAX_CUERPO = 64 * 1024
MAX_SSE = 40
MAX_CONEXIONES = 120
TIEMPO_PETICION = 30
TIEMPO_CUERPO = 10.0
HSTS = "max-age=31536000"
COMPRIMIBLES = ("application/json", "text/", "application/javascript", "image/svg+xml", "application/manifest+json")


class Manejador(BaseHTTPRequestHandler):
    server_version = "Timon"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = TIEMPO_PETICION  # sin esto, una conexión que no manda nada ocupa un hilo para siempre
    cuerpo = b""
    api: Api
    server: "Servidor"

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
            if not self.server.responde_a(peticion.cabeceras.get("Host")):
                raise ErrorHTTP(421, "Timón no responde a ese nombre. Si entras por un túnel, añádelo a dominios en [general].")
            if metodo != "GET":
                self._comprobar_origen(peticion)
            elif peticion.ruta.startswith("/api/") and peticion.cabeceras.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
                raise ErrorHTTP(403, "Origen no permitido.")
            if peticion.ruta == "/api/eventos" and metodo == "GET":
                if not self.api.sesion_valida(peticion):
                    raise ErrorHTTP(401, "Entra primero.")
                self._eventos(peticion)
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
            self.responder(pagina(peticion.ruta), cabeza)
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

    def _eventos(self, peticion: Peticion) -> None:
        """Lo que va pasando, en directo (SSE), mientras la sesión siga abierta."""
        if not self.server.en_directo.acquire(blocking=False):
            self.responder(Respuesta({"error": "Demasiadas conexiones abiertas."}, 503))
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            for clave, valor in CABECERAS_SEGURIDAD.items():
                self.send_header(clave, valor)
            self.end_headers()
            self.close_connection = True
            ultimo = peticion.cabeceras.get("Last-Event-ID")
            desde = int(ultimo) if ultimo and re.fullmatch(r"[0-9]{1,18}", ultimo) else self.api.timon.estado.secuencia
            self.wfile.write(f"retry: 3000\nevent: hola\ndata: {json.dumps({'version': self.api.timon.estado.version})}\n\n".encode())
            self.wfile.flush()
            inicio = time.time()
            while time.time() - inicio < 3600:
                mensajes = self.api.timon.estado.esperar(desde, 20)
                if not self.api.sesion_valida(peticion):  # cerrada desde aquí o desde otro equipo
                    break
                if not mensajes:
                    self.wfile.write(b": latido\n\n")
                for secuencia, tipo, datos in mensajes:
                    desde = secuencia
                    cuerpo = json.dumps(datos, ensure_ascii=False, separators=(",", ":"), default=str)
                    self.wfile.write(f"id: {secuencia}\nevent: {tipo}\ndata: {cuerpo}\n\n".encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
            pass
        finally:
            self.server.en_directo.release()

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
        self.en_directo = threading.BoundedSemaphore(MAX_SSE)
        self.nombres: set[str] = set()

    def permitir(self, host: str, dominios: list[str]) -> None:
        puerto = self.server_address[1]
        nombres = {"127.0.0.1", "localhost", "[::1]", host if ":" not in host else f"[{host}]"}
        self.nombres = {f"{n}:{puerto}" for n in nombres} | {d.lower() for d in dominios}

    def responde_a(self, host: str | None) -> bool:
        return (host or "").strip().lower() in self.nombres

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
    manejador = type("ManejadorTimon", (Manejador,), {"api": Api(timon)})
    servidor = Servidor((host, puerto), manejador)
    servidor.permitir(host, timon.config.dominios)
    return servidor

"""Lo que entra y lo que sale por HTTP: la petición, la respuesta y los errores."""

from __future__ import annotations

import ipaddress
import json
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, unquote, urlsplit

if TYPE_CHECKING:
    from .servidor import Manejador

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


MAX_ENTERO = 2**63 - 1  # lo que admite SQLite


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

    def numero(self, nombre: str, de_serie: int, minimo: int = 0, maximo: int = MAX_ENTERO) -> int:
        """Un número de la dirección. Si falta o no lo es, el de serie; y nunca fuera de los límites."""
        texto = self.consulta.get(nombre, "")
        # int() también acepta otros alfabetos, signos y guiones bajos, y se niega con los larguísimos.
        return min(max(int(texto), minimo), maximo) if re.fullmatch(r"[0-9]{1,30}", texto) else de_serie

    @property
    def ident(self) -> int:
        """El {id} de la ruta cuando es un número. Uno que no cabe en la base de datos no puede existir."""
        texto = self.parametros["id"]
        if len(texto) > 18:
            raise ErrorHTTP(404, "Eso no existe.")
        return int(texto)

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

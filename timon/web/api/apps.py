"""Las apps: abrirlas con la sesión ya iniciada, sus iconos y notas, y cómo se ordena el índice."""

from __future__ import annotations

import html
import logging
import time

from ... import pases
from ..ficheros import estatico
from ..protocolo import ErrorHTTP, Peticion, Respuesta
from .base import COOKIE
from .sesion import Sesion

log = logging.getLogger("timon.web")

CSP_ICONO = "default-src 'none'; style-src 'unsafe-inline'; sandbox"  # un SVG abierto suelto no puede ejecutar nada
# La página que lleva el pase: se manda sola y no deja cargar nada más.
CSP_ABRIR = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; frame-ancestors 'none'; "
             "base-uri 'none'; form-action {origen}")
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


class Apps(Sesion):
    def abrir(self, peticion: Peticion) -> Respuesta:
        """Lleva a la app; si sabe recibir un pase, ya con la sesión iniciada."""
        ident = peticion.parametros["app"]
        app = next((a for a in self.timon.apps if a["id"] == ident), None)
        destino = (app.get("url") or app.get("local")) if app else None
        if not app or not destino or not self.sesion_valida(peticion) or (app["solo_aqui"] and not peticion.es_local):
            # La web pide la contraseña y vuelve aquí, o explica por qué no se puede abrir.
            return estatico("index.html")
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

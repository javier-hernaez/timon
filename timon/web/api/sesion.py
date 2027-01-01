"""Entrar, salir, la contraseña y las llaves de acceso."""

from __future__ import annotations

import logging
import time

from ... import __version__, rutas
from ...equipo import ErrorEquipo
from ...llaves import ErrorLlave
from ...seguridad import (
    DURACION_EQUIPO,
    DURACION_SESION,
    MINIMO_PANEL,
    comprobar_clave,
    guardar_clave,
    huella,
    leer_clave,
    problemas_clave,
)
from ...textos import navegador
from ..protocolo import ErrorHTTP, Peticion, Respuesta
from .base import COOKIE, Base

log = logging.getLogger("timon.web")

COOKIE_EQUIPO = "timon-equipo"
# La que enseña a la puerta de las webs un equipo que ya conoce. De ella solo se guarda el principio, que es como se le nombra.
COOKIE_PUERTA = "__Secure-puerta"
LARGO_EQUIPO = 8


class Sesion(Base):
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

    def salir(self, peticion: Peticion) -> Respuesta:
        self.sesiones.cerrar(peticion.galleta(COOKIE))
        self._sesiones_cambiadas()
        # Lo que el navegador se haya guardado de Timón se va con la sesión.
        return Respuesta({"ok": True}, cabeceras={"Set-Cookie": self._galleta(peticion, "", 0), "Clear-Site-Data": '"cache"'})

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

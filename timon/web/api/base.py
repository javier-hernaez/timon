"""Lo que comparten las partes de la API: el núcleo, la sesión y apuntar en la bitácora."""

from __future__ import annotations

import contextlib
import logging
import threading

from ... import rutas
from ...equipo import ErrorEquipo
from ...llaves import Llaves
from ...nucleo import Timon
from ...seguridad import Cerradura, Equipos, GuardiaClaude, Limitador, Sesiones
from ..protocolo import ErrorHTTP, Peticion

log = logging.getLogger("timon.web")

COOKIE = "timon"


class Base:
    def __init__(self, timon: Timon) -> None:
        self.timon = timon
        self.cerradura = Cerradura(rutas.fichero_clave(), timon.config.clave_centinela, timon.config.clave_propia)
        self.sesiones = Sesiones(timon.almacen, self.cerradura)
        self.limitador = Limitador(timon.almacen)
        self.equipos = Equipos(rutas.fichero_secreto())
        self.llaves = Llaves(timon.almacen, rutas.fichero_secreto())
        self.guardia = GuardiaClaude(timon.almacen, rutas.fichero_clave_claude())
        self._presentando = threading.Lock()

    def sesion_valida(self, peticion: Peticion) -> bool:
        return self.sesiones.valida(peticion.galleta(COOKIE), peticion.pais)

    def _exigir_confirmada(self, peticion: Peticion) -> None:
        if not self.sesiones.confirmada(peticion.galleta(COOKIE)):
            raise ErrorHTTP(403, "Confirma antes que eres tú.", confirmar=True)

    @staticmethod
    def _galleta(peticion: Peticion, valor: str, edad: int, nombre: str = COOKIE) -> str:
        partes = [f"{peticion.nombre_galleta(nombre)}={valor}", "Path=/", "HttpOnly", "SameSite=Strict", f"Max-Age={edad}"]
        if peticion.https:
            partes.append("Secure")
        return "; ".join(partes)

    def _sesiones_cambiadas(self) -> None:
        """Despierta a las páginas abiertas: las que se hayan quedado sin sesión dejan de recibir datos en el acto."""
        self.timon.estado.emitir("sesiones", None)

    def _anotar(self, peticion: Peticion, nivel: str, texto: str) -> None:
        """A la bitácora, con quién ha sido, y al momento a las páginas abiertas."""
        detalle = {"ip": peticion.ip, "navegador": peticion.cabeceras.get("User-Agent", "")[:200]}
        if peticion.pais:
            detalle["pais"] = peticion.pais
        self.timon.estado.emitir("bitacora", self.timon.almacen.anotar(nivel, "seguridad", texto, detalle=detalle))

    def _releer_puerta(self) -> None:
        with contextlib.suppress(ErrorEquipo):  # si no se deja leer, lo dirá la fuente cuando le toque
            self.timon.releer_puerta()

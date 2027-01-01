"""La API de Timón, por partes. Cada método recibe la petición y devuelve una respuesta."""

from __future__ import annotations

import re
from typing import Callable

from ...nucleo import Timon
from ..protocolo import Peticion, Respuesta
from .apps import Apps
from .avisos import Avisos
from .claude import Claude
from .equipo import Maquina
from .puerta import ORDENES, Puerta

Ruta = tuple[str, re.Pattern[str], Callable[["Api", Peticion], Respuesta], bool]


class Api(Apps, Maquina, Avisos, Puerta, Claude):
    """Todas las partes juntas y la dirección de cada operación."""

    def __init__(self, timon: Timon) -> None:
        super().__init__(timon)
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

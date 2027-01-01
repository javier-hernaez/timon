"""El servidor y el código: el estado, las medidas, los repos, los contenedores y los servicios."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from ... import __version__
from ...equipo import ErrorEquipo
from ...fuentes.docker import nombre_valido
from ...fuentes.systemd import unidad_valida
from ..protocolo import ErrorHTTP, Peticion, Respuesta
from .base import Base


class Maquina(Base):
    def salud(self, peticion: Peticion) -> Respuesta:
        """503 si el panel se ha quedado parado. No pide sesión, así que el motivo solo va al registro."""
        bien = not self.timon.problemas()
        return Respuesta({"ok": bien, "version": __version__}, 200 if bien else 503)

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

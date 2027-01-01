"""Lo pendiente, los avisos silenciados y la bitácora."""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta

from ...pendientes import ErrorValidacion, analizar
from ..protocolo import ErrorHTTP, Peticion, Respuesta
from .base import Base


class Avisos(Base):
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

    def bitacora(self, peticion: Peticion) -> Respuesta:
        c = peticion.consulta
        antes = int(c["antes"]) if c.get("antes", "").isdigit() else None
        nivel = c.get("nivel") if c.get("nivel") in ("ok", "info", "aviso", "critico") else None
        return Respuesta({"eventos": self.timon.almacen.bitacora(antes=antes, app=c.get("app") or None, nivel=nivel,
                                                                 limite=int(c.get("limite", "60") or 60))})

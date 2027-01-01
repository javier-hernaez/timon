"""La puerta de las webs: a quién ha parado y lo que se le puede mandar."""

from __future__ import annotations

import re
from typing import Any

from ..protocolo import ErrorHTTP, Peticion, Respuesta
from .base import COOKIE, Base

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


class Puerta(Base):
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

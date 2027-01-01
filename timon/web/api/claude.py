"""Los encargos a Claude, con su propia clave y solo desde redes de confianza."""

from __future__ import annotations

import ipaddress
from typing import Any

from ...claude import ErrorEncargo
from ...seguridad import ErrorGuardia, huella
from ..protocolo import ErrorHTTP, Peticion, Respuesta
from .base import COOKIE, Base

REDES_TAILSCALE = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))


class Claude(Base):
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

"""La puerta por la que pasan las webs, que es otro programa: Rompeolas. A quién ha parado y las órdenes que admite.

Se usa como se usaría en la terminal, así que si se quita o falla, a Timón solo le falta su página.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable

from ..util import OrdenFallida, ejecutar
from . import Fuente

A_MEDIAS = 3  # con lo que termina una orden que ha hecho casi todo
RAPIDAS = ("vetar", "perdonar", "ataque", "calma", "olvidar")


class Puerta:
    def __init__(self, carpeta: Path) -> None:
        self.carpeta = carpeta

    def _mandar(self, *args: str, espera: float = 20) -> str:
        return ejecutar([sys.executable, "-m", "rompeolas", "--desde", "timon", *args], cwd=self.carpeta, timeout=espera)

    def estado(self) -> dict[str, Any]:
        return json.loads(self._mandar("estado", "--json"))

    def orden(self, orden: str, args: list[str]) -> str:
        """Cumple una orden. Si ha quedado algo sin hacer, devuelve qué; las que no se han podido cumplir fallan."""
        try:
            self._mandar(orden, *args, espera=20 if orden in RAPIDAS else 300)
        except OrdenFallida as error:
            if error.codigo != A_MEDIAS:
                raise
            return error.salida.strip()
        return ""

    def equipo_nuevo(self, nombre: str) -> str:
        """Apunta un equipo como conocido. Devuelve la cookie que tiene que llevar, escrita como la quiere Set-Cookie."""
        return self._mandar("equipo-nuevo", f"--nombre={nombre}").strip()


class FuentePuerta(Fuente):
    nombre = "puerta"
    intervalo = 20.0

    def __init__(self, leer: Callable[[], dict[str, Any]]) -> None:
        self.leer = leer

    def recoger(self) -> dict[str, Any]:
        return self.leer()

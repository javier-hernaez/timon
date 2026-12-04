"""Fuentes de datos: cada una sabe recoger una parte del estado del equipo."""

from __future__ import annotations

from typing import Any


class Fuente:
    """Algo que se consulta cada cierto tiempo y devuelve un diccionario."""

    nombre: str = ""
    intervalo: float = 60.0
    # Segundos a esperar la primera vez (para las que dependen de lo que lean otras).
    retraso_inicial: float = 0.0

    def recoger(self) -> dict[str, Any]:  # pragma: no cover - lo implementa cada fuente
        raise NotImplementedError

"""Formato de textos en castellano: listas, fechas relativas y plurales."""

from __future__ import annotations

import time
from datetime import date, datetime

from .util import duracion

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def lista_y(elementos: list[str]) -> str:
    elementos = [e for e in elementos if e]
    if not elementos:
        return ""
    if len(elementos) == 1:
        return elementos[0]
    return ", ".join(elementos[:-1]) + " y " + elementos[-1]


def hace(ts: float | None, ahora: float | None = None) -> str:
    if not ts:
        return ""
    segundos = (ahora or time.time()) - ts
    if segundos < 45:
        return "ahora mismo"
    return f"hace {duracion(segundos)}"


def fecha_corta(ts: float, ahora: float | None = None) -> str:
    """«hoy a las 04:29», «ayer a las 20:47» o «30 de noviembre a las 20:47»."""
    momento = datetime.fromtimestamp(ts)
    hoy = datetime.fromtimestamp(ahora or time.time()).date()
    hora = momento.strftime("%H:%M")
    if momento.date() == hoy:
        return f"hoy a las {hora}"
    if (hoy - momento.date()).days == 1:
        return f"ayer a las {hora}"
    return f"el {momento.day} de {MESES[momento.month - 1]} a las {hora}"


def dia(fecha: date, hoy: date) -> str:
    diferencia = (fecha - hoy).days
    if diferencia == 0:
        return "hoy"
    if diferencia == 1:
        return "mañana"
    if diferencia == -1:
        return "ayer"
    if 1 < diferencia < 7:
        return f"el {DIAS[fecha.weekday()]}"
    return f"el {fecha.day} de {MESES[fecha.month - 1]}"


def n(cantidad: int, singular: str, plural: str | None = None) -> str:
    """«1 fichero», «3 ficheros»; con «un»/«una» para el 1 si se pide en singular."""
    return f"{cantidad} {singular if cantidad == 1 else (plural or singular + 's')}"

"""Pendientes: lista de tareas con app, prioridad y fecha, y la escritura rápida.

Escritura rápida: «Subir la tienda a GitHub #tienda !alta mañana» crea la tarea
«Subir la tienda a GitHub» en la app Tienda, prioridad alta, para mañana.
Fechas que entiende: hoy, mañana, pasado mañana, el lunes…domingo, 15/12,
15/12/2027, en 3 días, en 2 semanas, la semana que viene.
"""

from __future__ import annotations

import re
import time
from datetime import date, timedelta
from typing import Any

from .almacen import Almacen
from .util import sin_tildes

_DIAS = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
_PATRONES: list[tuple[str, Any]] = [
    (r"\bpasado manana\b", lambda h, m: h + timedelta(days=2)),
    (r"\bmanana\b", lambda h, m: h + timedelta(days=1)),
    (r"\bhoy\b", lambda h, m: h),
    (r"\b(?:la )?(?:semana que viene|proxima semana)\b", lambda h, m: h + timedelta(days=7 - h.weekday())),
    (r"\ben (\d{1,3}) dias?\b", lambda h, m: h + timedelta(days=int(m.group(1)))),
    (r"\ben (\d{1,2}) semanas?\b", lambda h, m: h + timedelta(weeks=int(m.group(1)))),
    (r"\b(?:el )?(lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b",
     lambda h, m: h + timedelta(days=(_DIAS.index(m.group(1)) - h.weekday() - 1) % 7 + 1)),
    (r"\b(?:el )?(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", None),
]


def _fecha_numerica(hoy: date, m: re.Match[str]) -> date | None:
    dia, mes = int(m.group(1)), int(m.group(2))
    anio = int(m.group(3)) if m.group(3) else hoy.year
    if anio < 100:
        anio += 2000
    try:
        fecha = date(anio, mes, dia)
    except ValueError:
        return None
    if not m.group(3) and fecha < hoy:
        try:
            fecha = date(anio + 1, mes, dia)
        except ValueError:
            return None
    return fecha


def _normalizar(texto: str) -> str:
    """Minúsculas sin tildes con la misma longitud que el original (para poder recortar)."""
    salida = []
    for caracter in texto:
        normal = sin_tildes(caracter)
        salida.append(normal if len(normal) == 1 else caracter.lower())
    return "".join(salida)


def analizar(texto: str, apps: list[dict[str, Any]], hoy: date | None = None) -> dict[str, Any]:
    hoy = hoy or date.today()
    resultado: dict[str, Any] = {"titulo": texto.strip(), "app": None, "prioridad": 0, "vence": None}
    trabajo = texto
    normal = _normalizar(trabajo)

    def quitar(inicio: int, fin: int) -> None:
        nonlocal trabajo, normal
        trabajo = trabajo[:inicio] + " " + trabajo[fin:]
        normal = normal[:inicio] + " " + normal[fin:]

    # Etiqueta de app: #tienda, #panel-casa…
    for m in list(re.finditer(r"(?<!\S)#([\w.-]+)", normal))[::-1]:
        etiqueta = m.group(1)
        app = next((a for a in apps if sin_tildes(a["id"]) == etiqueta
                    or re.sub(r"[\s_.-]", "", sin_tildes(a["nombre"])) == re.sub(r"[_.-]", "", etiqueta)), None)
        if not app:
            app = next((a for a in apps if sin_tildes(a["id"]).startswith(etiqueta)
                        or sin_tildes(a["nombre"]).startswith(etiqueta)), None)
        if app:
            resultado["app"] = app["id"]
            quitar(m.start(), m.end())
            break

    # Prioridad: !, !!, !alta, !urgente
    m = re.search(r"(?<!\S)(!{1,3}|!alta|!urgente|!importante)(?!\S)", normal)
    if m:
        resultado["prioridad"] = 1
        quitar(m.start(), m.end())

    # Fecha: la primera expresión que encaje.
    for patron, calculo in _PATRONES:
        m = re.search(patron, normal)
        if not m:
            continue
        fecha = _fecha_numerica(hoy, m) if calculo is None else calculo(hoy, m)
        if fecha:
            resultado["vence"] = fecha.isoformat()
            inicio = m.start()
            previo = normal[:inicio].rstrip()
            for preposicion in (" para", " antes del", " antes de", " el"):
                if previo.endswith(preposicion):
                    inicio = len(previo) - len(preposicion)
                    break
            quitar(inicio, m.end())
            break

    titulo = re.sub(r"\s+", " ", trabajo).strip(" ,.-")
    if titulo:
        resultado["titulo"] = titulo[0].upper() + titulo[1:]
    return resultado


class Pendientes:
    def __init__(self, almacen: Almacen) -> None:
        self.almacen = almacen

    def lista(self, incluir_hechos: bool = True) -> list[dict[str, Any]]:
        filas = self.almacen.consulta(
            "SELECT * FROM pendientes WHERE hecho IS NULL OR hecho >= ? "
            "ORDER BY hecho IS NOT NULL, vence IS NULL, vence, prioridad DESC, id DESC",
            (int(time.time()) - 30 * 86400 if incluir_hechos else 2**62,),
        )
        return filas

    def abiertos(self) -> list[dict[str, Any]]:
        return self.almacen.consulta("SELECT * FROM pendientes WHERE hecho IS NULL")

    def obtener(self, ident: int) -> dict[str, Any] | None:
        return self.almacen.uno("SELECT * FROM pendientes WHERE id = ?", (ident,))

    def crear(self, datos: dict[str, Any]) -> dict[str, Any]:
        limpio = validar(datos, parcial=False)
        ident = self.almacen.ejecutar(
            "INSERT INTO pendientes (titulo, notas, app, prioridad, vence, creado, origen) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (limpio["titulo"], limpio.get("notas", ""), limpio.get("app"), limpio.get("prioridad", 0),
             limpio.get("vence"), int(time.time()), limpio.get("origen")),
        )
        return self.obtener(ident)  # type: ignore[return-value]

    def cambiar(self, ident: int, datos: dict[str, Any]) -> dict[str, Any] | None:
        limpio = validar(datos, parcial=True)
        if "hecho" in datos:
            limpio["hecho"] = int(time.time()) if datos["hecho"] else None
        if limpio:
            columnas = ", ".join(f"{k} = ?" for k in limpio)
            self.almacen.ejecutar(f"UPDATE pendientes SET {columnas} WHERE id = ?", (*limpio.values(), ident))
        return self.obtener(ident)

    def borrar(self, ident: int) -> bool:
        return self.almacen.ejecutar("DELETE FROM pendientes WHERE id = ?", (ident,)) > 0


class ErrorValidacion(ValueError):
    pass


def validar(datos: dict[str, Any], parcial: bool) -> dict[str, Any]:
    limpio: dict[str, Any] = {}
    if "titulo" in datos or not parcial:
        titulo = str(datos.get("titulo") or "").strip()
        if not titulo:
            raise ErrorValidacion("Escribe qué hay que hacer.")
        if len(titulo) > 300:
            raise ErrorValidacion("El título es demasiado largo (300 caracteres como mucho).")
        limpio["titulo"] = titulo
    if "notas" in datos:
        notas = str(datos.get("notas") or "")
        if len(notas) > 10_000:
            raise ErrorValidacion("Las notas son demasiado largas.")
        limpio["notas"] = notas
    if "app" in datos:
        app = datos.get("app")
        if app is not None and (not isinstance(app, str) or not re.match(r"^[a-z0-9][a-z0-9._-]{0,63}$", app)):
            raise ErrorValidacion("App no válida.")
        limpio["app"] = app or None
    if "prioridad" in datos:
        limpio["prioridad"] = 1 if datos.get("prioridad") else 0
    if "vence" in datos:
        vence = datos.get("vence")
        if vence:
            try:
                vence = date.fromisoformat(str(vence)).isoformat()
            except ValueError as error:
                raise ErrorValidacion("La fecha tiene que ser AAAA-MM-DD.") from error
        limpio["vence"] = vence or None
    if "origen" in datos and datos.get("origen"):
        limpio["origen"] = str(datos["origen"])[:200]
    return limpio

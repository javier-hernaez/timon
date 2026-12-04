"""Lectura (solo lectura) de Centinela: comprobaciones, incidentes e historial por horas.

Centinela ya vigila cada 30 s las webs, contenedores y servicios con su lógica de
fallos seguidos y gracia de arranque; Timón no repite esas peticiones, lee su base
de datos. Si Centinela no está instalado, esta fuente simplemente no aparece.
"""

from __future__ import annotations

import sqlite3
import time
import tomllib
from pathlib import Path
from typing import Any

from . import Fuente


def leer_apps(carpeta: Path | None) -> dict[str, dict[str, Any]]:
    """Las apps de Centinela (un TOML por app) con sus comprobaciones."""
    apps: dict[str, dict[str, Any]] = {}
    if not carpeta or not carpeta.is_dir():
        return apps
    for fichero in sorted(carpeta.glob("*.toml")):
        try:
            datos = tomllib.loads(fichero.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        apps[fichero.stem] = {
            "id": fichero.stem,
            "nombre": datos.get("nombre") or fichero.stem,
            "grupo": datos.get("grupo"),
            "descripcion": datos.get("descripcion"),
            "comprobaciones": [c for c in datos.get("comprobacion") or [] if isinstance(c, dict)],
        }
    return apps


class FuenteCentinela(Fuente):
    nombre = "centinela"
    intervalo = 15.0

    def __init__(self, base: Path, carpeta_apps: Path | None) -> None:
        self.base = base
        self.carpeta_apps = carpeta_apps

    def _conectar(self) -> sqlite3.Connection:
        con = sqlite3.connect(f"file:{self.base}?mode=ro", uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        return con

    def recoger(self) -> dict[str, Any]:
        ahora = int(time.time())
        hora_actual = ahora // 3600 * 3600
        apps = leer_apps(self.carpeta_apps)
        con = self._conectar()
        try:
            ultimas = con.execute(
                "SELECT m.clave, m.ts, m.ok, m.ms, m.detalle FROM muestras m "
                "JOIN (SELECT clave, MAX(ts) AS ts FROM muestras WHERE ts >= ? GROUP BY clave) u "
                "ON u.clave = m.clave AND u.ts = m.ts",
                (ahora - 86400,),
            ).fetchall()
            abiertos = con.execute(
                "SELECT id, clave, inicio, detalle FROM incidentes WHERE fin IS NULL ORDER BY inicio"
            ).fetchall()
            recientes = con.execute(
                "SELECT id, clave, inicio, fin, detalle FROM incidentes WHERE inicio >= ? ORDER BY inicio DESC LIMIT 50",
                (ahora - 7 * 86400,),
            ).fetchall()
            horas = con.execute(
                "SELECT clave, hora, total, ok, ms_suma, ms_n FROM horas WHERE hora >= ?",
                (hora_actual - 23 * 3600,),
            ).fetchall()
            semana = con.execute(
                "SELECT clave, SUM(total) AS total, SUM(ok) AS ok FROM horas WHERE hora >= ? GROUP BY clave",
                (ahora - 7 * 86400,),
            ).fetchall()
        finally:
            con.close()

        comprobaciones: dict[str, dict[str, Any]] = {}
        for fila in ultimas:
            clave = fila["clave"]
            if "/" not in clave:
                continue
            app, _, nombre = clave.partition("/")
            comprobaciones[clave] = {
                "clave": clave, "app": app, "nombre": nombre, "ts": fila["ts"], "ok": bool(fila["ok"]),
                "ms": fila["ms"], "detalle": fila["detalle"], "incidente": None,
                "barras": [None] * 24,
            }
        for fila in abiertos:
            if fila["clave"] in comprobaciones:
                comprobaciones[fila["clave"]]["incidente"] = {"id": fila["id"], "inicio": fila["inicio"],
                                                              "detalle": fila["detalle"]}
        barras_app: dict[str, list[Any]] = {}
        for fila in horas:
            posicion = 23 - (hora_actual - fila["hora"]) // 3600
            if not 0 <= posicion < 24:
                continue
            valor = {"total": fila["total"], "ok": fila["ok"],
                     "ms": round(fila["ms_suma"] / fila["ms_n"]) if fila["ms_n"] else None}
            if fila["clave"] in comprobaciones:
                comprobaciones[fila["clave"]]["barras"][posicion] = valor
            elif "/" not in fila["clave"] and fila["clave"] != "*":
                barras_app.setdefault(fila["clave"], [None] * 24)[posicion] = valor
        disponibilidad = {
            f["clave"]: round(100 * f["ok"] / f["total"], 2) for f in semana if f["total"]
        }
        ultima_ronda = max((c["ts"] for c in comprobaciones.values()), default=None)
        return {
            "apps": apps,
            "comprobaciones": sorted(comprobaciones.values(), key=lambda c: c["clave"]),
            "barras_app": barras_app,
            "disponibilidad_7d": disponibilidad,
            "incidentes": [dict(f) for f in recientes],
            "ultima_ronda": ultima_ronda,
        }

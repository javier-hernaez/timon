"""Base de datos SQLite de Timón: pendientes, notas, bitácora, silencios, métricas y sesiones.

Una sola conexión compartida y protegida con un cerrojo: el volumen de escrituras
es pequeño y así no hay sorpresas con hilos.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

ESQUEMA = [
    # 1: estructura inicial
    """
    CREATE TABLE sesiones (
        huella  TEXT PRIMARY KEY,
        creada  INTEGER NOT NULL,
        caduca  INTEGER NOT NULL,
        agente  TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE intentos (
        ip  TEXT NOT NULL,
        ts  INTEGER NOT NULL
    );
    CREATE INDEX intentos_ip ON intentos (ip, ts);
    CREATE TABLE pendientes (
        id        INTEGER PRIMARY KEY,
        titulo    TEXT NOT NULL,
        notas     TEXT NOT NULL DEFAULT '',
        app       TEXT,
        prioridad INTEGER NOT NULL DEFAULT 0,
        vence     TEXT,
        creado    INTEGER NOT NULL,
        hecho     INTEGER,
        origen    TEXT
    );
    CREATE TABLE notas (
        app     TEXT PRIMARY KEY,
        texto   TEXT NOT NULL,
        editada INTEGER NOT NULL
    );
    CREATE TABLE bitacora (
        id      INTEGER PRIMARY KEY,
        ts      INTEGER NOT NULL,
        nivel   TEXT NOT NULL,
        tipo    TEXT NOT NULL,
        app     TEXT,
        texto   TEXT NOT NULL,
        detalle TEXT
    );
    CREATE INDEX bitacora_ts ON bitacora (ts);
    CREATE TABLE silencios (
        clave  TEXT PRIMARY KEY,
        hasta  INTEGER,
        huella TEXT,
        creado INTEGER NOT NULL
    );
    CREATE TABLE metricas (
        ts          INTEGER PRIMARY KEY,
        cpu         REAL,
        memoria     REAL,
        disco       REAL,
        temperatura REAL,
        carga       REAL,
        rx          REAL,
        tx          REAL
    );
    CREATE TABLE memoria (
        clave TEXT PRIMARY KEY,
        valor TEXT NOT NULL
    );
    """,
    # 2: encargos a Claude Code
    """
    CREATE TABLE encargos (
        id          INTEGER PRIMARY KEY,
        titulo      TEXT NOT NULL,
        app         TEXT,
        aviso       TEXT,
        modo        TEXT NOT NULL,
        estado      TEXT NOT NULL,
        sesion      TEXT,
        creado      INTEGER NOT NULL,
        actualizado INTEGER NOT NULL,
        empezado    INTEGER,
        resumen     TEXT,
        coste       REAL NOT NULL DEFAULT 0,
        duracion    INTEGER NOT NULL DEFAULT 0,
        pid         INTEGER,
        leido       INTEGER NOT NULL DEFAULT 0,
        cancelado   INTEGER NOT NULL DEFAULT 0,
        pendiente   TEXT
    );
    CREATE TABLE encargo_pasos (
        id      INTEGER PRIMARY KEY,
        encargo INTEGER NOT NULL REFERENCES encargos (id) ON DELETE CASCADE,
        ts      INTEGER NOT NULL,
        tipo    TEXT NOT NULL,
        texto   TEXT NOT NULL,
        detalle TEXT
    );
    CREATE INDEX encargo_pasos_encargo ON encargo_pasos (encargo, id);
    """,
    # 3: clave propia para los encargos a Claude y sesiones con más datos
    """
    ALTER TABLE sesiones ADD COLUMN ip TEXT NOT NULL DEFAULT '';
    ALTER TABLE sesiones ADD COLUMN usada INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE sesiones ADD COLUMN claude_hasta INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE intentos_claude (
        ip  TEXT NOT NULL,
        ts  INTEGER NOT NULL
    );
    """,
    # 4: consumo de cada contenedor
    """
    CREATE TABLE consumos (
        ts         INTEGER NOT NULL,
        contenedor TEXT NOT NULL,
        cpu        REAL NOT NULL,
        memoria    INTEGER NOT NULL,
        PRIMARY KEY (ts, contenedor)
    ) WITHOUT ROWID;
    """,
    # 5: con qué clave se abrió cada sesión, para que cambiarla las cierre. Y fuera lo que se anotó de los contenedores
    #    hasta la 1.3: era cada paso de cada uno, también de los de pruebas, y no dejaba ver lo demás.
    """
    ALTER TABLE sesiones ADD COLUMN clave TEXT NOT NULL DEFAULT '';
    DELETE FROM bitacora WHERE tipo = 'contenedor';
    """,
    # 6: llaves de acceso y códigos de recuperación; cómo y desde qué países se ha abierto cada sesión
    """
    CREATE TABLE llaves (
        id       TEXT PRIMARY KEY,
        rp       TEXT NOT NULL,
        publica  TEXT NOT NULL,
        contador INTEGER NOT NULL DEFAULT 0,
        nombre   TEXT NOT NULL,
        creada   INTEGER NOT NULL,
        usada    INTEGER
    );
    CREATE TABLE codigos (
        huella TEXT PRIMARY KEY,
        creado INTEGER NOT NULL
    );
    ALTER TABLE sesiones ADD COLUMN metodo TEXT NOT NULL DEFAULT 'clave';
    ALTER TABLE sesiones ADD COLUMN paises TEXT NOT NULL DEFAULT '';
    ALTER TABLE sesiones ADD COLUMN confirmada INTEGER NOT NULL DEFAULT 0;
    """,
    # 7: con qué nombre conoce la puerta de las webs el equipo de cada sesión
    """
    ALTER TABLE sesiones ADD COLUMN equipo TEXT NOT NULL DEFAULT '';
    """,
    # 8: cuándo arrancó el proceso de cada encargo. Tras un apagón, su número puede ser ya el de otro programa
    """
    ALTER TABLE encargos ADD COLUMN arranque TEXT;
    """,
]

DIAS_BITACORA = 120
DIAS_METRICAS = 8


class Almacen:
    def __init__(self, ruta: Path | str) -> None:
        self.ruta = str(ruta)
        self._cerrojo = threading.RLock()
        self._con = sqlite3.connect(self.ruta, check_same_thread=False, isolation_level=None)
        self._con.row_factory = sqlite3.Row
        self._con.execute("PRAGMA journal_mode=WAL")
        self._con.execute("PRAGMA synchronous=NORMAL")
        self._con.execute("PRAGMA foreign_keys=ON")
        self._migrar()
        if self.ruta != ":memory:":
            Path(self.ruta).chmod(0o600)

    # ------------------------------------------------------------------ básico
    def _migrar(self) -> None:
        with self._cerrojo:
            version = self._con.execute("PRAGMA user_version").fetchone()[0]
            for numero, sql in enumerate(ESQUEMA[version:], start=version + 1):
                self._con.executescript(f"BEGIN; {sql}; PRAGMA user_version = {numero}; COMMIT;")

    def consulta(self, sql: str, parametros: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._cerrojo:
            return [dict(fila) for fila in self._con.execute(sql, tuple(parametros))]

    def uno(self, sql: str, parametros: Iterable[Any] = ()) -> dict[str, Any] | None:
        filas = self.consulta(sql, parametros)
        return filas[0] if filas else None

    def ejecutar(self, sql: str, parametros: Iterable[Any] = ()) -> int:
        """Ejecuta una escritura y devuelve el id insertado (o filas tocadas)."""
        with self._cerrojo:
            cursor = self._con.execute(sql, tuple(parametros))
            return cursor.lastrowid if sql.lstrip().upper().startswith("INSERT") else cursor.rowcount

    def todo_seguido(self) -> threading.RLock:
        """Para leer y escribir sin que nadie se meta en medio: `with almacen.todo_seguido(): …`."""
        return self._cerrojo

    def cerrar(self) -> None:
        with self._cerrojo:
            self._con.close()

    # ---------------------------------------------------------------- memoria
    def recordar(self, clave: str, valor: Any) -> None:
        self.ejecutar(
            "INSERT INTO memoria (clave, valor) VALUES (?, ?) "
            "ON CONFLICT (clave) DO UPDATE SET valor = excluded.valor",
            (clave, json.dumps(valor, ensure_ascii=False, separators=(",", ":"))),
        )

    def recuerdo(self, clave: str) -> Any:
        fila = self.uno("SELECT valor FROM memoria WHERE clave = ?", (clave,))
        return json.loads(fila["valor"]) if fila else None

    # --------------------------------------------------------------- bitácora
    def anotar(
        self,
        nivel: str,
        tipo: str,
        texto: str,
        app: str | None = None,
        detalle: dict[str, Any] | None = None,
        ts: float | None = None,
    ) -> dict[str, Any]:
        momento = int(ts or time.time())
        ident = self.ejecutar(
            "INSERT INTO bitacora (ts, nivel, tipo, app, texto, detalle) VALUES (?, ?, ?, ?, ?, ?)",
            (momento, nivel, tipo, app, texto, json.dumps(detalle, ensure_ascii=False) if detalle else None),
        )
        return {"id": ident, "ts": momento, "nivel": nivel, "tipo": tipo, "app": app, "texto": texto, "detalle": detalle}

    def bitacora(
        self, *, antes: int | None = None, app: str | None = None, nivel: str | None = None, limite: int = 60
    ) -> list[dict[str, Any]]:
        condiciones, parametros = [], []
        if antes:
            condiciones.append("id < ?")
            parametros.append(antes)
        if app:
            condiciones.append("app = ?")
            parametros.append(app)
        if nivel:
            condiciones.append("nivel = ?")
            parametros.append(nivel)
        donde = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""
        filas = self.consulta(
            f"SELECT * FROM bitacora {donde} ORDER BY id DESC LIMIT ?", [*parametros, max(1, min(limite, 300))]
        )
        for fila in filas:
            fila["detalle"] = json.loads(fila["detalle"]) if fila["detalle"] else None
        return filas

    # --------------------------------------------------------------- métricas
    def guardar_metrica(self, ts: int, valores: dict[str, float | None]) -> None:
        self.ejecutar(
            "INSERT OR REPLACE INTO metricas (ts, cpu, memoria, disco, temperatura, carga, rx, tx) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ts,
                valores.get("cpu"),
                valores.get("memoria"),
                valores.get("disco"),
                valores.get("temperatura"),
                valores.get("carga"),
                valores.get("rx"),
                valores.get("tx"),
            ),
        )

    def metricas(self, desde: int, paso: int = 300) -> list[dict[str, Any]]:
        """Medias por intervalos de `paso` segundos desde `desde`."""
        return self.consulta(
            "SELECT (ts / ?) * ? AS ts, AVG(cpu) AS cpu, AVG(memoria) AS memoria, AVG(disco) AS disco, "
            "MAX(temperatura) AS temperatura, AVG(carga) AS carga, AVG(rx) AS rx, AVG(tx) AS tx "
            "FROM metricas WHERE ts >= ? GROUP BY ts / ? ORDER BY 1",
            (paso, paso, desde, paso),
        )

    def guardar_consumo(self, ts: int, valores: dict[str, tuple[float, int]]) -> None:
        with self._cerrojo:
            self._con.executemany("INSERT OR REPLACE INTO consumos (ts, contenedor, cpu, memoria) VALUES (?, ?, ?, ?)",
                                  [(ts, nombre, cpu, memoria) for nombre, (cpu, memoria) in valores.items()])

    def consumos(self, desde: int, paso: int) -> dict[str, Any]:
        """Por contenedor, CPU media y memoria máxima en cada intervalo desde `desde`. Los huecos quedan a None."""
        filas = self.consulta(
            "SELECT contenedor, ts / ? AS tramo, AVG(cpu) AS cpu, MAX(memoria) AS memoria FROM consumos "
            "WHERE ts >= ? GROUP BY contenedor, ts / ? ORDER BY tramo", (paso, desde, paso))
        if not filas:
            return {"desde": desde, "paso": paso, "contenedores": {}}
        primero, ultimo = filas[0]["tramo"], filas[-1]["tramo"]
        series: dict[str, dict[str, list[float | None]]] = {}
        for fila in filas:
            serie = series.setdefault(fila["contenedor"], {"cpu": [None] * (ultimo - primero + 1),
                                                           "memoria": [None] * (ultimo - primero + 1)})
            serie["cpu"][fila["tramo"] - primero] = round(fila["cpu"], 2)
            serie["memoria"][fila["tramo"] - primero] = fila["memoria"]
        return {"desde": primero * paso, "paso": paso, "contenedores": series}

    # ----------------------------------------------------------- mantenimiento
    def limpiar(self) -> None:
        ahora = int(time.time())
        self.ejecutar("DELETE FROM bitacora WHERE ts < ?", (ahora - DIAS_BITACORA * 86400,))
        self.ejecutar("DELETE FROM metricas WHERE ts < ?", (ahora - DIAS_METRICAS * 86400,))
        self.ejecutar("DELETE FROM consumos WHERE ts < ?", (ahora - DIAS_METRICAS * 86400,))
        self.ejecutar("DELETE FROM sesiones WHERE caduca < ?", (ahora,))
        self.ejecutar("DELETE FROM intentos WHERE ts < ?", (ahora - 86400,))
        self.ejecutar("DELETE FROM silencios WHERE hasta IS NOT NULL AND hasta < ?", (ahora,))

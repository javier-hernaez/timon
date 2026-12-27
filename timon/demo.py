"""Datos inventados para `python3 -m timon demo`: no toca Docker, git ni nada del equipo.

Sirve para enseñar Timón sin datos reales y para probar la web con cosas
caídas, CI en rojo, cambios sin commitear, etc.
"""

from __future__ import annotations

import json
import math
import random
import shlex
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from . import rutas
from .almacen import Almacen
from .demo_puerta import PuertaDemo, ejercicios, por_donde_va
from .equipo import Equipo
from .fuentes import Fuente
from .seguridad import escribir_privado

AHORA = time.time()
HORA = 3600
DIA = 86400


def _barras(fallo_en: int | None = None, parcial: int | None = None) -> list[dict[str, Any] | None]:
    barras = []
    for i in range(24):
        total = 120
        ok = 120
        if fallo_en is not None and i >= fallo_en:
            ok = 0 if i > fallo_en else 70
        elif parcial == i:
            ok = 108
        barras.append({"total": total, "ok": ok, "ms": random.randint(40, 180)})
    return barras


# ---------------------------------------------------- lo que se hace a petición
# Lo que han cambiado los botones de la demo, por nombre de contenedor, servicio o repo. None: eliminado.
_TOCADO: dict[str, dict[str, Any] | None] = {}
_PUERTA = PuertaDemo()


def _con_cambios(cosas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**c, **(_TOCADO.get(c["nombre"]) or {})} for c in cosas if _TOCADO.get(c["nombre"], {}) is not None]


_FRASES = {
    "app": ["GET /salud 200 en {n} ms"] * 6 + ["GET / 200 en {n} ms"] * 4 + ["POST /entrar 303 en {n} ms", "GET /favicon.ico 404 en 2 ms",
            "WARNING petición lenta: GET /buscar ha tardado 1{n} ms"],
    "worker": ["enviar_correo: terminada en {n} ms"] * 5 + ["generar_factura: terminada en {n} ms"] * 4
              + ["ERROR generar_miniaturas: sin memoria, se reintenta en 30 s"],
    "db": ["LOG:  checkpoint starting: time", "LOG:  checkpoint complete: wrote {n} buffers (0.3%)"],
    "copias": ["Copiando /srv: {n} ficheros nuevos", "Comprobando la copia de ayer"],
}

_CAMBIOS = {
    "app/carrito.py": """diff --git a/app/carrito.py b/app/carrito.py
index 3f1c2aa..8d04b17 100644
--- a/app/carrito.py
+++ b/app/carrito.py
@@ -41,8 +41,13 @@ class Carrito:
         return sum((linea.importe for linea in self.lineas), Decimal(0))
 
     def total(self) -> Decimal:
-        envio = Decimal("4.90")
-        return self.subtotal() + envio
+        return self.subtotal() + self.envio()
+
+    def envio(self) -> Decimal:
+        if self.subtotal() >= ENVIO_GRATIS_DESDE:
+            return Decimal(0)
+        return ZONAS[self.direccion.provincia]
 
     def vaciar(self) -> None:
         self.lineas.clear()
""",
    "app/plantillas/pago.html": """diff --git a/app/plantillas/pago.html b/app/plantillas/pago.html
index 91b0c4e..5a7d2f0 100644
--- a/app/plantillas/pago.html
+++ b/app/plantillas/pago.html
@@ -12,3 +12,4 @@
   <p>Total: {{ carrito.total|euros }}</p>
-  <p>Envío incluido</p>
+  <p>Envío: {{ carrito.envio|euros }}</p>
+  <p>Gratis a partir de 60 €</p>
 </section>
""",
    "notas-envio.md": """--- /dev/null
+++ b/notas-envio.md
@@ -0,0 +1,3 @@
+# Tarifas de envío
+
+Canarias, Baleares, Ceuta y Melilla van aparte.
""",
}


class EquipoDemo(Equipo):
    """Contesta con cosas inventadas: en la demo ningún botón llega a Docker, systemd, git ni la puerta de las webs."""

    def __init__(self) -> None:
        pass  # sin cliente de Docker: lo que no esté aquí debajo falla en vez de tocar el equipo

    def _registros(self, nombre: str, lineas: int) -> list[dict[str, Any]]:
        # Una línea cada 11 segundos, siempre la misma para el mismo momento: siguiéndolos en directo van apareciendo.
        frases = _FRASES[next((clase for clase in ("worker", "db", "copias") if clase in nombre), "app")]
        fin = int(time.time()) // 11 * 11
        resultado = []
        for ts in range(fin - 11 * (lineas - 1), fin + 1, 11):
            azar = random.Random(f"{nombre}{ts}")
            texto = azar.choice(frases).format(n=azar.randint(3, 240))
            resultado.append({"ts": ts, "flujo": "error" if texto.startswith(("ERROR", "WARNING")) else "salida", "texto": texto})
        return resultado

    def registros_contenedor(self, nombre: str, lineas: int) -> list[dict[str, Any]]:
        return self._registros(nombre, lineas)

    def registros_unidad(self, nombre: str, usuario: bool, lineas: int) -> list[dict[str, Any]]:
        return self._registros(nombre, lineas)

    def accion_contenedor(self, nombre: str, accion: str) -> None:
        ahora = time.time()
        _TOCADO[nombre] = {"eliminar": None, "parar": {"estado": "exited", "salud": None, "terminado": ahora}}.get(
            accion, {"estado": "running", "iniciado": ahora, "terminado": None})

    def accion_unidad(self, nombre: str, accion: str) -> None:
        _TOCADO[nombre] = {"desde": time.time(), "fin_ejecucion": time.time()}
        if nombre == "rompeolas-simulacro.service":
            _PUERTA.simulacro = time.time()

    def cambios(self, repo: Path, fichero: dict[str, Any], preparado: bool) -> dict[str, Any]:
        return {"tipo": "texto" if fichero["tipo"] == "nuevo" else "diff", "diff": _CAMBIOS.get(fichero["ruta"], "")}

    def commit(self, repo: Path, sha: str) -> dict[str, Any]:
        return {"sha": sha, "autor": "Ana", "ts": int(AHORA - 2 * HORA), "mensaje": "Gastos de envío por zona\n\nCanarias y Baleares tienen su propia tarifa.",
                "diff": _CAMBIOS["app/carrito.py"]}

    def traer(self, repo: Path) -> None:
        _TOCADO[repo.name] = {"ultimo_fetch": time.time()}

    def leer_puerta(self) -> dict[str, Any]:
        return _PUERTA.estado()

    def mandar_puerta(self, orden: str, args: list[str]) -> str:
        return _PUERTA.orden(orden, args)

    def equipo_nuevo(self, nombre: str) -> str:
        return _PUERTA.equipo_nuevo(nombre)


def claude_de_mentira(carpeta: Path) -> Path:
    """Una orden `claude` que solo escribe una conversación inventada (demo_claude.py)."""
    orden = carpeta / "claude"
    guion = Path(__file__).with_name("demo_claude.py")
    orden.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -I {shlex.quote(str(guion))} "$@"\n')
    orden.chmod(0o700)
    return orden


# -------------------------------------------------------------------- fuentes
class _Fija(Fuente):
    def __init__(self, nombre: str, intervalo: float, datos: Any) -> None:
        self.nombre = nombre
        self.intervalo = intervalo
        self._datos = datos

    def recoger(self) -> dict[str, Any]:
        return self._datos() if callable(self._datos) else self._datos


# Cada app: nombre, descripción, puerto local (None si no tiene web) y si se abre desde fuera.
_APPS = {
    "biblioteca": ("Biblioteca", "Los libros de casa y a quién se los has dejado", 8160, True),
    "boletin": ("Boletín", "Envío semanal de novedades", None, False),
    "cuentas": ("Cuentas", "Gastos del mes y presupuesto", 8150, True),
    "fotos": ("Fotos", "Álbumes compartidos de la familia", 8110, True),
    "huerto": ("Huerto", "Riego, humedad y qué toca plantar", 8170, False),
    "musica": ("Música", "Tu colección, en cualquier altavoz", 8140, True),
    "recetas": ("Recetas", "Lo que se cocina en casa, con la lista de la compra", 8130, True),
    "tienda": ("Tienda", "Catálogo, carrito y pedidos", 8100, True),
}
# Fondo y dibujo de cada icono, en un cuadrado de 64.
_ICONOS = {
    "biblioteca": ("#7a3b1e", '<g fill="#f6e3c5"><rect x="15" y="15" width="9" height="34" rx="2"/><rect x="27" y="21" width="8" height="28" rx="2"/>'
                   '<rect x="40.5" y="15.5" width="9" height="34" rx="2" transform="rotate(-11 45 32)"/></g>'),
    "boletin": ("#f3c13a", '<rect x="12" y="19" width="40" height="27" rx="4" fill="#3a2a06"/>'
                '<path d="m15 23 17 13 17-13" fill="none" stroke="#f3c13a" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>'),
    "cuentas": ("#0e6b52", '<g fill="none" stroke="#d9f4e7" stroke-width="4.2"><circle cx="26" cy="37" r="12"/><path d="M29.5 18a12 12 0 1 1 9 19"/></g>'),
    "docs": ("#eef1f4", '<path d="M19 12h18l9 9v31H19z" fill="#24507a"/><path d="M37 12v9h9" fill="#9dc0de"/>'
             '<path d="M25 30h15M25 37h15M25 44h9" stroke="#eef1f4" stroke-width="3" stroke-linecap="round"/>'),
    "fotos": ("#16324f", '<circle cx="42" cy="22" r="6" fill="#ffd166"/><path d="M9 50 25 27l11 15 6-8 13 16z" fill="#7fc8e8"/>'),
    "huerto": ("#dcefb4", '<path d="M32 53V31" stroke="#2c5a1e" stroke-width="4.4" stroke-linecap="round"/>'
               '<path d="M32 33C32 22 24 16 12 16c0 11 8 17 20 17zM32 27c0-9 7-14 18-14 0 10-7 14-18 14z" fill="#3f8a2b"/>'),
    "musica": ("#5b2a86", '<g stroke="#f4d8ff" stroke-width="5" stroke-linecap="round"><path d="M15 27v10M24 19v26M33 25v14M42 15v34M51 28v8"/></g>'),
    "recetas": ("#c8402f", '<path d="M14 30h36v9a13 13 0 0 1-13 13H27a13 13 0 0 1-13-13z" fill="#fff3e6"/>'
                '<path d="M9 30h46" stroke="#fff3e6" stroke-width="4.4" stroke-linecap="round"/>'
                '<path d="M25 23c-4-4 3-6 0-11M37 23c-4-4 3-6 0-11" fill="none" stroke="#ffc9a8" stroke-width="3.4" stroke-linecap="round"/>'),
    "tienda": ("#e8663c", '<path d="M16 25h32l3 27H13z" fill="#fff"/><path d="M24 30v-8a8 8 0 0 1 16 0v8" fill="none" stroke="#7a2a10" stroke-width="3.6" stroke-linecap="round"/>'),
}


def _sembrar_iconos() -> None:
    indice = {}
    for ident, (fondo, dibujo) in _ICONOS.items():
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="{fondo}"/>{dibujo}</svg>')
        escribir_privado(rutas.carpeta_iconos() / f"{ident}.svg", svg)
        indice[ident] = {"fichero": f"{ident}.svg", "forma": "ficha", "version": "demo", "ts": AHORA, "puesto": None}
    escribir_privado(rutas.carpeta_iconos() / "indice.json", json.dumps(indice))


def _centinela() -> dict[str, Any]:
    apps: dict[str, Any] = {}
    for ident, (nombre, descripcion, puerto, publica) in _APPS.items():
        pruebas: list[dict[str, Any]] = [{"nombre": "contenedores", "tipo": "docker", "proyecto": ident}]
        if puerto:
            pruebas.insert(0, {"nombre": "web", "tipo": "http", "url": f"http://127.0.0.1:{puerto}/salud"})
        if publica:
            pruebas.append({"nombre": "acceso público", "tipo": "http", "url": f"https://{ident}.ejemplo.com/salud"})
        apps[ident] = {"id": ident, "nombre": nombre, "grupo": "Aplicaciones", "descripcion": descripcion, "comprobaciones": pruebas}
    apps["docs"] = {"id": "docs", "nombre": "Manual", "grupo": "Webs", "descripcion": "Cómo está montado todo",
                    "comprobaciones": [{"nombre": "web", "tipo": "http", "url": "https://docs.ejemplo.com/"}]}
    apps["copias"] = {"id": "copias", "nombre": "Copias de seguridad", "grupo": "Infraestructura",
                      "comprobaciones": [{"nombre": "programación", "tipo": "systemd", "unidad": "copias.timer", "usuario": True}]}

    caida = {"id": 7, "inicio": time.time() - 9 * 60, "detalle": "HTTP 502"}
    comprobaciones = []
    for app in apps.values():
        for prueba in app["comprobaciones"]:
            clave, falla = f"{app['id']}/{prueba['nombre']}", app["id"] == "docs"
            en_marcha = _CONTENEDORES.get(app["id"], 1)
            detalle = {"http": "HTTP 502" if falla else "HTTP 200", "systemd": "activo",
                       "docker": f"{en_marcha} contenedor{'es' if en_marcha > 1 else ''} en marcha"}[prueba["tipo"]]
            comprobaciones.append({
                "clave": clave, "app": app["id"], "nombre": prueba["nombre"], "ts": time.time() - 8, "ok": not falla,
                "ms": random.randint(12, 170) if prueba["tipo"] == "http" else None, "detalle": detalle,
                "incidente": caida if falla else None,
                "barras": _barras(fallo_en=23 if falla else None, parcial=15 if app["id"] == "tienda" and prueba["tipo"] == "http" else None)})
    return {"apps": apps, "comprobaciones": sorted(comprobaciones, key=lambda c: c["clave"]),
            "barras_app": {k: _barras(fallo_en=23 if k == "docs" else None, parcial=15 if k == "tienda" else None) for k in apps},
            "disponibilidad_7d": {**{k: 100.0 for k in apps}, "tienda": 99.98, "musica": 99.94, "docs": 99.21},
            "incidentes": [{"id": 7, "clave": "docs/web", "inicio": caida["inicio"], "fin": None, "detalle": "HTTP 502"},
                           {"id": 6, "clave": "tienda/web", "inicio": AHORA - 8.6 * HORA, "fin": AHORA - 8.3 * HORA, "detalle": "HTTP 504"}],
            "ultima_ronda": time.time() - 8}


def _contenedor(nombre: str, proyecto: str | None, servicio: str | None, imagen: str, **extra: Any) -> dict[str, Any]:
    base = {
        "id": f"{abs(hash(nombre)) % 10**12:012x}", "nombre": nombre, "imagen": imagen, "imagen_id": "a1b2c3d4e5f6",
        "estado": "running", "salud": "healthy", "salud_detalle": None, "codigo_salida": 0, "oom": False, "error": None,
        "iniciado": AHORA - 3 * DIA, "terminado": None, "creado": AHORA - 3 * DIA, "reinicios": 0, "politica": "unless-stopped",
        "proyecto": proyecto, "servicio": servicio, "carpeta": f"/srv/{proyecto}" if proyecto else None,
        "ficheros_compose": [f"/srv/{proyecto}/docker-compose.yml"] if proyecto else [], "hash_compose": "abc",
        "imagen_digest": "sha256:" + "a1" * 32,
        "revision": None, "fuente": None, "titulo": None, "watchtower": bool(proyecto), "una_vez": False, "perdido": False, "puertos": [],
    }
    base.update(extra)
    return base


def _docker() -> dict[str, Any]:
    revision = "9f2c1ab0d4e5f60718293a4b5c6d7e8f90a1b2c3"
    contenedores = []
    for ident, (_, _, puerto, _) in _APPS.items():
        puertos = [{"ip": "127.0.0.1", "publico": puerto, "privado": 8000, "protocolo": "tcp"}] if puerto else []
        contenedores.append(_contenedor(f"{ident}-app-1", ident, "app", f"ghcr.io/ejemplo/{ident}:latest", puertos=puertos,
                                        revision=revision if ident == "tienda" else None, salud="healthy" if puerto else None))
    contenedores += [
        _contenedor("tienda-worker-1", "tienda", "worker", "ghcr.io/ejemplo/tienda:latest", revision=revision,
                    reinicios=2, iniciado=AHORA - 3 * HORA),
        _contenedor("tienda-db-1", "tienda", "db", "postgres:17-alpine", watchtower=False),
        _contenedor("fotos-db-1", "fotos", "db", "postgres:17-alpine", watchtower=False),
        _contenedor("quirky_turing", None, None, "python:3.13-slim", estado="exited", salud=None, codigo_salida=1,
                    terminado=AHORA - 12 * DIA, politica="no"),
    ]
    return {"contenedores": sorted(_con_cambios(contenedores), key=lambda c: c["nombre"])}


_CONTENEDORES = {"tienda": 3, "fotos": 2}
_CONSUMO = {  # % de CPU, MB y límite en MB
    "biblioteca-app-1": (0.2, 131, 256), "boletin-app-1": (0.1, 58, None), "cuentas-app-1": (0.3, 174, 512),
    "fotos-app-1": (1.2, 734, 1024), "fotos-db-1": (0.3, 96, None), "huerto-app-1": (0.4, 83, None),
    "musica-app-1": (2.1, 402, 1024), "recetas-app-1": (0.2, 146, 512), "tienda-app-1": (3.1, 312, 768),
    "tienda-db-1": (0.6, 148, None), "tienda-worker-1": (6.4, 471, 512),
}


def _consumo() -> dict[str, Any]:
    return {"contenedores": {
        nombre: {"cpu": round(cpu * random.uniform(0.7, 1.4), 2), "memoria": int(mb * random.uniform(0.99, 1.01) * 1024**2),
                 "limite": limite * 1024**2 if limite else None}
        for nombre, (cpu, mb, limite) in _CONSUMO.items()}}


def _imagenes() -> dict[str, Any]:
    al_dia = {"estado": "al_dia", "viejos": [], "desde": None, "detalle": None}
    return {"imagenes": [
        {"imagen": "ghcr.io/ejemplo/boletin:latest", **al_dia}, {"imagen": "ghcr.io/ejemplo/tienda:latest", **al_dia},
        {"imagen": "postgres:17-alpine", "estado": "nueva", "viejos": ["fotos-db-1", "tienda-db-1"],
         "desde": AHORA - 5 * DIA, "detalle": None},
        {"imagen": "ghcr.io/ejemplo/fotos:latest", "estado": "sin_acceso", "viejos": [], "desde": None,
         "detalle": "la imagen es privada"}]}


def _repo(nombre: str, rama: str, **extra: Any) -> dict[str, Any]:
    base = {
        "nombre": nombre, "ruta": f"/home/ejemplo/proyectos/{nombre}", "ts": time.time(), "rama": rama,
        "oid": "9f2c1ab0d4e5f60718293a4b5c6d7e8f90a1b2c3", "upstream": f"origin/{rama}", "stash": 0,
        "cambios": {"total": 0, "preparados": 0, "sin_preparar": 0, "nuevos": 0, "conflictos": 0, "desde": None, "ficheros": []},
        "operacion": None, "ultimo_fetch": time.time() - 600, "remoto": f"https://github.com/ejemplo/{nombre}.git",
        "github": f"ejemplo/{nombre}", "ramas": [{"nombre": rama, "upstream": f"origin/{rama}", "delante": 0, "detras": 0,
                                                  "desaparecida": False, "ts": int(AHORA - DIA), "corto": "9f2c1ab",
                                                  "asunto": "Ajustes del carrito", "actual": True}],
        "principal": "main", "remotas": {"origin/main": "9f2c1ab"}, "delante": 0, "detras": 0, "sin_subir": False,
        "sin_remoto": False, "commits_sin_subir": [], "commits_por_bajar": [], "sin_publicar": 0, "worktrees": [],
        "recientes": [{"sha": "9f2c1ab0d4e5f60718293a4b5c6d7e8f90a1b2c3", "corto": "9f2c1ab", "ts": int(AHORA - 5 * HORA),
                       "autor": "Ana", "asunto": "Ajustes del carrito"}],
    }
    base.update(extra)
    return base


def _git() -> dict[str, Any]:
    ficheros = [
        {"ruta": "app/carrito.py", "x": ".", "y": "M", "tipo": "modificado", "preparado": False, "sin_preparar": True},
        {"ruta": "app/plantillas/pago.html", "x": "M", "y": ".", "tipo": "modificado", "preparado": True, "sin_preparar": False},
        {"ruta": "notas-envio.md", "x": "?", "y": "?", "tipo": "nuevo", "preparado": False, "sin_preparar": True, "carpeta": False},
    ]
    return {"repos": _con_cambios([
        _repo("tienda", "develop", cambios={"total": 3, "preparados": 1, "sin_preparar": 1, "nuevos": 1, "conflictos": 0,
                                            "desde": AHORA - 3 * DIA, "ficheros": ficheros},
              delante=2, commits_sin_subir=[
                  {"sha": "1111111aaaa", "corto": "1111111", "ts": int(AHORA - 2 * HORA), "autor": "Ana", "asunto": "Gastos de envío por zona"},
                  {"sha": "2222222bbbb", "corto": "2222222", "ts": int(AHORA - 4 * HORA), "autor": "Ana", "asunto": "Cupones de descuento"}],
              sin_publicar=4, remotas={"origin/main": "9f2c1ab", "origin/develop": "abc1234"}),
        _repo("fotos", "main", stash=1),
        _repo("boletin", "main", detras=3, commits_por_bajar=[
            {"sha": "3333333cccc", "corto": "3333333", "ts": int(AHORA - DIA), "autor": "Luis", "asunto": "Plantilla de diciembre"}]),
        _repo("docs", "main"),
        _repo("scripts", "main", sin_remoto=True, github=None, remoto=None, upstream=None),
    ])}


def _github() -> dict[str, Any]:
    def ci(estado: str, fallos: list[str] | None = None) -> dict[str, Any]:
        return {"estado": estado, "sha": "9f2c1ab0d4e5", "fecha": None, "en_curso": 0,
                "fallos": [{"nombre": f, "url": "https://github.com/"} for f in (fallos or [])]}

    def pr(n: int, titulo: str, autor: str = "dependabot[bot]", estado_ci: str = "ok") -> dict[str, Any]:
        return {"numero": n, "titulo": titulo, "url": f"https://github.com/ejemplo/tienda/pull/{n}",
                "creado": "2026-11-28T10:00:00Z", "borrador": False, "rama": f"rama-{n}", "base": "develop", "autor": autor,
                "dependabot": autor.startswith("dependabot"), "revision": None, "conflictos": False, "ci": estado_ci}

    repo = lambda nombre, **extra: {"slug": f"ejemplo/{nombre}", "url": f"https://github.com/ejemplo/{nombre}", "privado": False,
                                    "archivado": False, "subido": None, "principal": "main", "ci_principal": ci("ok"),
                                    "ci_develop": None, "prs": [], "issues": 0, **extra}
    return {"usuario": "ejemplo", "notificaciones": [], "repos": [
        repo("tienda", prs=[pr(41, "Pago con Bizum", autor="luis", estado_ci="en_curso"), pr(39, "bump django from 5.2 to 5.3"),
                            pr(38, "bump actions/checkout from 4 to 5", estado_ci="fallo")],
             ci_develop=ci("ok")),
        repo("fotos", ci_principal=ci("fallo", ["Pruebas", "Imagen"])),
        repo("boletin"), repo("docs"),
    ]}


def _systemd() -> dict[str, Any]:
    def unidad(nombre: str, descripcion: str, **extra: Any) -> dict[str, Any]:
        base = {"nombre": nombre, "usuario": True, "descripcion": descripcion, "cargada": True, "activo": "active",
                "sub": "running", "resultado": "success", "habilitada": "enabled", "desde": AHORA - 3 * DIA,
                "inicio_ejecucion": None, "fin_ejecucion": None, "codigo": 0, "reinicios": 0, "pid": None,
                "memoria": 48 * 1024**2, "fichero": None, "tipo": "simple", "activa_a": None, "activada_por": None, "carpeta": None}
        base.update(extra)
        return base

    return {"unidades": _con_cambios([
        unidad("copias.service", "Copia nocturna", activo="inactive", sub="dead", tipo="oneshot", programada="copias.timer",
               fin_ejecucion=AHORA - 15 * HORA, memoria=None),
        unidad("copias.timer", "Copia nocturna a las 04:15", sub="waiting", siguiente=AHORA + 8 * HORA, ultima=AHORA - 15 * HORA,
               activa="copias.service", ultimo_resultado="success", memoria=None),
        unidad("copias-prueba.service", "Simulacro de restauración", activo="inactive", sub="dead", tipo="oneshot", programada="copias-prueba.timer",
               fin_ejecucion=AHORA - 9 * DIA, memoria=None),
        unidad("copias-prueba.timer", "Simulacro de restauración de cada mes", sub="waiting", siguiente=AHORA + 21 * DIA, ultima=AHORA - 9 * DIA,
               activa="copias-prueba.service", ultimo_resultado="success", memoria=None),
        unidad("rompeolas-simulacro.service", "Simulacro de ataque", activo="inactive", sub="dead", tipo="oneshot", programada="rompeolas-simulacro.timer",
               fin_ejecucion=AHORA - 4 * DIA, memoria=None),
        unidad("rompeolas-simulacro.timer", "Simulacro de ataque de cada semana", sub="waiting", siguiente=AHORA + 3 * DIA, ultima=AHORA - 4 * DIA,
               activa="rompeolas-simulacro.service", ultimo_resultado="success", memoria=None),
        unidad("rompeolas-revision.service", "Fallos conocidos en los contenedores", activo="inactive", sub="dead", tipo="oneshot", programada="rompeolas-revision.timer",
               fin_ejecucion=AHORA - 4 * DIA + 2 * HORA, memoria=None),
        unidad("rompeolas-revision.timer", "Fallos conocidos en los contenedores, cada semana", sub="waiting", siguiente=AHORA + 3 * DIA + 2 * HORA,
               ultima=AHORA - 4 * DIA + 2 * HORA, activa="rompeolas-revision.service", ultimo_resultado="success", memoria=None),
        unidad("docker.service", "Docker", usuario=False, memoria=410 * 1024**2),
    ]), "del_escritorio": []}


_RESTAURACION = (  # el simulacro de restaurar la copia: qué se prueba, cómo acaba y cuánto tarda
    ("Entrar en la copia de la nube", "la última es de hoy a las 04:15", 3.1),
    ("Recuperar un fichero borrado", "~/proyectos/tienda/README.md ha vuelto igual que estaba", 1.4),
    ("Bajar la copia entera", "1,4 GB en 8210 ficheros, todos iguales que cuando se subieron", 96.0),
    ("Arrancar Tienda", "contesta a los 3 s con 18 tablas y 41.207 filas", 24.0),
    ("Arrancar Fotos", "contesta a los 2 s con 12 tablas y 9.310 filas", 19.0),
    ("Un corte de luz", "parando todo de golpe, las 2 vuelven solas y sin perder nada", 31.0),
)


def _copias() -> dict[str, Any]:
    lanzado = (_TOCADO.get("copias-prueba.service") or {}).get("desde")
    hechos = por_donde_va(lanzado, len(_RESTAURACION)) if lanzado else len(_RESTAURACION)
    acabado = hechos == len(_RESTAURACION)
    return {
        "ultima": {"resultado": "ok", "ts": AHORA - 15 * HORA, "detalles": {"Copiado": "1,4 GB en 8210 ficheros", "Nuevo esta vez": "61 MB", "Duración": "4 min"}},
        "prueba": {"resultado": "ok", "ts": lanzado if lanzado and acabado else AHORA - 9 * DIA, "dura": 174, "detalles": {}, "ejercicios": ejercicios(_RESTAURACION)},
        "en_marcha": None if acabado else {"hechos": hechos, "total": len(_RESTAURACION), "ahora": _RESTAURACION[hechos][0]}}


def _cpu(ts: float) -> float:
    """Un día corriente: tranquilo de madrugada, la copia de las 04:15, y más movimiento por la mañana y al caer la tarde."""
    hora = datetime.fromtimestamp(ts).hour + datetime.fromtimestamp(ts).minute / 60
    loma = lambda centro, ancho, alto: alto * math.exp(-((hora - centro) / ancho) ** 2)
    return (7 + loma(4.5, 0.35, 48) + loma(10.6, 1.8, 13) + loma(13.4, 0.5, 34) + loma(20.7, 2, 24) + loma(22.2, 0.3, 17)
            + 1.6 * math.sin(ts / 700))


def _sistema() -> dict[str, Any]:
    return {
        "nombre_equipo": "servidor-casa", "nucleos": 4, "cpu": round(_cpu(time.time()) + random.random() * 2, 1),
        "carga": [0.42, 0.51, 0.48], "memoria": {"total": 16 * 1024**3, "disponible": 11 * 1024**3, "swap_total": 4 * 1024**3,
                                                 "swap_libre": 4 * 1024**3, "uso": 31.2},
        "discos": [{"punto": "/", "total": 500 * 1024**3, "libre": 362 * 1024**3, "uso": 27.6}],
        "temperatura": 46 + random.random() * 2, "arranque": AHORA - 2 * DIA - 3 * HORA,
        "red": {"interfaz": "eth0", "estado": "up", "velocidad": 1000, "rx": 0, "tx": 0, "inalambrica": False,
                "bajada": 42_000 + random.random() * 9000, "subida": 18_000 + random.random() * 4000, "caidas_hoy": 0},
        "encendidos": [
            {"id": "a1", "inicio": AHORA - 40 * DIA, "fin": AHORA - 12 * DIA},
            {"id": "a2", "inicio": AHORA - 12 * DIA + 400, "fin": AHORA - 2 * DIA - 6 * HORA, "apagado": 400, "corte": False},
            {"id": "a3", "inicio": AHORA - 2 * DIA - 3 * HORA, "fin": AHORA, "apagado": 3 * HORA, "corte": True, "actual": True},
        ],
    }


def _sembrar(almacen: Almacen) -> None:
    if almacen.uno("SELECT 1 AS x FROM metricas LIMIT 1"):
        return
    for i in range(24 * 12):
        ts = int(AHORA - (24 * 12 - i) * 300)
        dia = math.sin(i / 288 * 2 * math.pi - 1.2)
        almacen.guardar_metrica(ts, {"cpu": _cpu(ts) + random.random() * 2, "memoria": 29 + 3 * dia,
                                     "disco": 27.4 + i * 0.0007, "temperatura": 44 + 5 * max(0, dia) + random.random(),
                                     "carga": 0.4 + max(0, dia), "rx": 30_000 + 60_000 * max(0, dia) * random.random(),
                                     "tx": 12_000 + 20_000 * random.random()})
        almacen.guardar_consumo(ts, {
            nombre: (cpu * (0.6 + max(0, dia)) * random.uniform(0.8, 1.3), int(mb * (0.86 + i / 2000) * 1024**2))
            for nombre, (cpu, mb, _) in _CONSUMO.items()})
    hoy = date.today()
    for titulo, app, vence, prioridad in (
        ("Renovar el certificado del proveedor de pagos", "tienda", hoy - timedelta(days=1), 1),
        ("Revisar las actualizaciones de Dependabot", "tienda", hoy, 0),
        ("Probar a restaurar la copia en otra máquina", "copias", hoy + timedelta(days=3), 0),
        ("Escribir la guía de despliegue", "docs", None, 0),
    ):
        almacen.ejecutar("INSERT INTO pendientes (titulo, app, vence, prioridad, creado) VALUES (?, ?, ?, ?, ?)",
                         (titulo, app, vence.isoformat() if vence else None, prioridad, int(AHORA - DIA)))
    for hace, nivel, tipo, app, texto in (
        (26 * HORA, "ok", "copia", "copias", "Copia de seguridad hecha: 61 MB nuevos y 4 min"),
        (20 * HORA, "info", "codigo", "tienda", "tienda: 3 commits nuevos en develop"),
        (6 * HORA, "ok", "despliegue", "tienda", "tienda-app-1 se ha actualizado a una imagen nueva (9f2c1ab)"),
        (3 * HORA, "aviso", "contenedor", "tienda", "tienda-worker-1 se ha reiniciado"),
        (2 * HORA, "critico", "ci", "fotos", "fotos: el CI de main ha fallado"),
        (9 * 60, "critico", "caida", "docs", "Manual: falla «web»"),
    ):
        almacen.anotar(nivel, tipo, texto, app, ts=AHORA - hace)


def fuentes_demo(almacen: Almacen) -> list[Fuente]:
    random.seed(7)
    _sembrar(almacen)
    _sembrar_iconos()
    return [
        _Fija("centinela", 15, _centinela),
        _Fija("docker", 20, _docker),
        _Fija("consumo", 30, _consumo),
        _Fija("imagenes", 21600, _imagenes()),
        _Fija("compose", 600, {"proyectos": {"tienda": {"carpeta": "/srv/tienda", "desfasados": [], "error": None},
                                             "fotos": {"carpeta": "/srv/fotos", "desfasados": ["fotos-app-1"], "error": None},
                                             "boletin": {"carpeta": "/srv/boletin", "desfasados": [], "error": None}}}),
        _Fija("docker_disco", 1800, {"imagenes": {"total": 34, "bytes": 18 * 1024**3, "sin_usar": 21, "recuperable": 7 * 1024**3, "colgadas": 4},
                                     "contenedores": {"total": 7, "bytes": 90 * 1024**2, "recuperable": 12 * 1024**2},
                                     "volumenes": {"total": 9, "bytes": 6 * 1024**3, "sin_usar": 2, "recuperable": 300 * 1024**2},
                                     "cache": {"bytes": 2 * 1024**3, "recuperable": 2 * 1024**3}}),
        _Fija("systemd", 30, _systemd),
        _Fija("puerta", 20, _PUERTA.estado),
        _Fija("git", 45, _git),
        _Fija("github", 600, _github),
        _Fija("sistema", 10, _sistema),
        _Fija("copias", 15, _copias),
        _Fija("publicos", 300, {"sondeos": {
            "tienda": {"url": "https://tienda.ejemplo.com/salud", "ts": AHORA - 60,
                       "ipv4": {"estado": "bloqueado", "ip": "203.0.113.10", "detalle": "el operador está interceptando la conexión"},
                       "ipv6": {"estado": "ok", "codigo": 200, "ms": 152, "ip": "2001:db8::10", "detalle": "HTTP 200"}},
            "fotos": {"url": "https://fotos.ejemplo.com/healthz", "ts": AHORA - 60,
                      "ipv4": {"estado": "ok", "codigo": 200, "ms": 171, "ip": "203.0.113.11", "detalle": "HTTP 200"},
                      "ipv6": {"estado": "ok", "codigo": 200, "ms": 149, "ip": "2001:db8::11", "detalle": "HTTP 200"}}}}),
        _Fija("puertos", 60, {"puertos": [
            {"ip": "0.0.0.0", "puerto": 22, "ambito": "todas"},
            {"ip": "127.0.0.1", "puerto": 8040, "ambito": "local"},
            {"ip": "127.0.0.1", "puerto": 8100, "ambito": "local"},
            {"ip": "127.0.0.1", "puerto": 8110, "ambito": "local"}]}),
    ]

"""Datos inventados para `python3 -m timon demo`: no toca Docker, git ni nada del equipo.

Sirve para enseñar Timón sin datos reales y para probar la web con cosas
caídas, CI en rojo, cambios sin commitear, etc.
"""

from __future__ import annotations

import math
import random
import time
from datetime import date, timedelta
from typing import Any

from .almacen import Almacen
from .fuentes import Fuente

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


class _Fija(Fuente):
    def __init__(self, nombre: str, intervalo: float, datos: Any) -> None:
        self.nombre = nombre
        self.intervalo = intervalo
        self._datos = datos

    def recoger(self) -> dict[str, Any]:
        return self._datos() if callable(self._datos) else self._datos


def _centinela() -> dict[str, Any]:
    apps = {
        "tienda": {"id": "tienda", "nombre": "Tienda", "grupo": "Aplicaciones", "descripcion": "Catálogo, carrito y pedidos",
                   "comprobaciones": [{"nombre": "web", "tipo": "http", "url": "http://127.0.0.1:8100/salud"},
                                      {"nombre": "contenedores", "tipo": "docker", "proyecto": "tienda"},
                                      {"nombre": "acceso público", "tipo": "http", "url": "https://tienda.ejemplo.com/salud"}]},
        "fotos": {"id": "fotos", "nombre": "Fotos", "grupo": "Aplicaciones", "descripcion": "Álbumes compartidos de la familia",
                  "comprobaciones": [{"nombre": "web", "tipo": "http", "url": "http://127.0.0.1:8110/healthz"},
                                     {"nombre": "contenedores", "tipo": "docker", "proyecto": "fotos"},
                                     {"nombre": "acceso público", "tipo": "http", "url": "https://fotos.ejemplo.com/healthz"}]},
        "boletin": {"id": "boletin", "nombre": "Boletín", "grupo": "Aplicaciones", "descripcion": "Envío semanal de novedades",
                    "comprobaciones": [{"nombre": "contenedores", "tipo": "docker", "proyecto": "boletin"}]},
        "docs": {"id": "docs", "nombre": "Documentación", "grupo": "Webs", "descripcion": "Manual de uso",
                 "comprobaciones": [{"nombre": "web", "tipo": "http", "url": "https://docs.ejemplo.com/"}]},
        "copias": {"id": "copias", "nombre": "Copias de seguridad", "grupo": "Infraestructura",
                   "comprobaciones": [{"nombre": "programación", "tipo": "systemd", "unidad": "copias.timer", "usuario": True}]},
    }

    def comprobacion(clave: str, ok: bool, detalle: str, ms: int | None, barras: list[Any], incidente: Any = None) -> dict[str, Any]:
        app, _, nombre = clave.partition("/")
        return {"clave": clave, "app": app, "nombre": nombre, "ts": time.time() - 8, "ok": ok, "ms": ms,
                "detalle": detalle, "incidente": incidente, "barras": barras}

    caida = {"id": 7, "inicio": time.time() - 9 * 60, "detalle": "HTTP 502"}
    comprobaciones = [
        comprobacion("tienda/web", True, "HTTP 200", 34, _barras(parcial=15)),
        comprobacion("tienda/contenedores", True, "3 contenedores en marcha", None, _barras()),
        comprobacion("tienda/acceso público", True, "HTTP 200", 141, _barras(parcial=15)),
        comprobacion("fotos/web", True, "HTTP 200", 12, _barras()),
        comprobacion("fotos/contenedores", True, "2 contenedores en marcha", None, _barras()),
        comprobacion("fotos/acceso público", True, "HTTP 200", 166, _barras()),
        comprobacion("boletin/contenedores", True, "1 contenedor en marcha", None, _barras()),
        comprobacion("docs/web", False, "HTTP 502", 210, _barras(fallo_en=23), caida),
        comprobacion("copias/programación", True, "activo", None, _barras()),
    ]
    return {"apps": apps, "comprobaciones": comprobaciones, "barras_app": {k: _barras() for k in apps},
            "disponibilidad_7d": {"tienda": 99.98, "fotos": 100.0, "boletin": 100.0, "docs": 99.21, "copias": 100.0},
            "incidentes": [], "ultima_ronda": time.time() - 8}


def _contenedor(nombre: str, proyecto: str | None, servicio: str | None, imagen: str, **extra: Any) -> dict[str, Any]:
    base = {
        "id": f"{abs(hash(nombre)) % 10**12:012x}", "nombre": nombre, "imagen": imagen, "imagen_id": "a1b2c3d4e5f6",
        "estado": "running", "salud": "healthy", "salud_detalle": None, "codigo_salida": 0, "oom": False, "error": None,
        "iniciado": AHORA - 3 * DIA, "terminado": None, "creado": AHORA - 3 * DIA, "reinicios": 0, "politica": "unless-stopped",
        "proyecto": proyecto, "servicio": servicio, "carpeta": f"/srv/{proyecto}" if proyecto else None,
        "ficheros_compose": [f"/srv/{proyecto}/docker-compose.yml"] if proyecto else [], "hash_compose": "abc",
        "imagen_digest": "sha256:" + "a1" * 32,
        "revision": None, "fuente": None, "titulo": None, "watchtower": bool(proyecto), "una_vez": False, "puertos": [],
    }
    base.update(extra)
    return base


def _docker() -> dict[str, Any]:
    return {"contenedores": [
        _contenedor("tienda-app-1", "tienda", "app", "ghcr.io/ejemplo/tienda:latest", revision="9f2c1ab0d4e5f60718293a4b5c6d7e8f90a1b2c3",
                    puertos=[{"ip": "127.0.0.1", "publico": 8100, "privado": 8000, "protocolo": "tcp"}]),
        _contenedor("tienda-worker-1", "tienda", "worker", "ghcr.io/ejemplo/tienda:latest", revision="9f2c1ab0d4e5f60718293a4b5c6d7e8f90a1b2c3",
                    reinicios=2, iniciado=AHORA - 3 * HORA),
        _contenedor("tienda-db-1", "tienda", "db", "postgres:17-alpine", watchtower=False),
        _contenedor("fotos-app-1", "fotos", "app", "ghcr.io/ejemplo/fotos:latest",
                    puertos=[{"ip": "127.0.0.1", "publico": 8110, "privado": 8000, "protocolo": "tcp"}]),
        _contenedor("fotos-db-1", "fotos", "db", "postgres:17-alpine", watchtower=False),
        _contenedor("boletin-1", "boletin", "envios", "ghcr.io/ejemplo/boletin:latest", salud=None),
        _contenedor("quirky_turing", None, None, "python:3.13-slim", estado="exited", salud=None, codigo_salida=1,
                    terminado=AHORA - 12 * DIA, politica="no"),
    ]}


_CONSUMO = {  # % de CPU, MB y límite en MB
    "tienda-app-1": (3.1, 212, 512), "tienda-worker-1": (6.4, 471, 512), "tienda-db-1": (0.6, 148, None),
    "fotos-app-1": (1.2, 334, 1024), "fotos-db-1": (0.3, 96, None), "boletin-1": (0.1, 58, None),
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
        {"imagen": "postgres:17-alpine", "estado": "nueva", "viejos": ["tienda-db-1", "fotos-db-1"],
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
    return {"repos": [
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
    ]}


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

    return {"unidades": [
        unidad("copias.service", "Copia nocturna", activo="inactive", sub="dead", tipo="oneshot", programada="copias.timer",
               fin_ejecucion=AHORA - 15 * HORA, memoria=None),
        unidad("copias.timer", "Copia nocturna a las 04:15", sub="waiting", siguiente=AHORA + 8 * HORA, ultima=AHORA - 15 * HORA,
               activa="copias.service", ultimo_resultado="success", memoria=None),
        unidad("docker.service", "Docker", usuario=False, memoria=410 * 1024**2),
    ], "fallidas_usuario": [], "fallidas_sistema": []}


def _sistema() -> dict[str, Any]:
    t = time.time()
    return {
        "nombre_equipo": "servidor-casa", "nucleos": 4, "cpu": round(14 + 8 * math.sin(t / 50) + random.random() * 3, 1),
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
        almacen.guardar_metrica(ts, {"cpu": 12 + 9 * max(0, dia) + random.random() * 6, "memoria": 29 + 3 * dia,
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
        (9 * 60, "critico", "caida", "docs", "Documentación: falla «web»"),
    ):
        almacen.anotar(nivel, tipo, texto, app, ts=AHORA - hace)


def fuentes_demo(almacen: Almacen) -> list[Fuente]:
    random.seed(7)
    _sembrar(almacen)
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
        _Fija("git", 45, _git),
        _Fija("github", 600, _github),
        _Fija("sistema", 10, _sistema),
        _Fija("copias", 60, {"ultima": {"resultado": "ok", "ts": AHORA - 15 * HORA,
                                        "detalles": {"Copiado": "1,4 GB en 8 210 ficheros", "Nuevo esta vez": "61 MB", "Duración": "4 min"}},
                             "prueba": {"resultado": "ok", "ts": AHORA - 9 * DIA, "detalles": {}}}),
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

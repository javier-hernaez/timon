"""Catálogo de apps: junta lo descubierto (Centinela, Docker, repos, systemd) con timon.toml.

Una «app» es todo lo que pertenece a un mismo proyecto: su web pública, su
dirección local, sus contenedores, sus servicios de systemd, su repo y sus
comprobaciones de Centinela.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .config import Config
from .util import sin_tildes

# Colores para el monograma de cada app: tonos de carta náutica, legibles con texto blanco.
PALETA = ["#2f5d8a", "#1f7a6d", "#7a4fa0", "#a4512c", "#3d6b2f", "#8a3b5c", "#5a5f99", "#87631a", "#2b6f8f", "#6b4e3d"]
Apps = dict[str, dict[str, Any]]
_LOCALES = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}


def _base(url: str) -> str:
    partes = urlsplit(url)
    return f"{partes.scheme}://{partes.netloc}"


def es_de_este_equipo(url: str | None) -> bool:
    """¿Es una dirección que solo existe dentro del propio equipo?"""
    return bool(url) and urlsplit(url).hostname in _LOCALES


def es_el_panel(app: dict[str, Any], config: Config) -> bool:
    """¿Es Timón? Se vigila como las demás, pero no hace falta abrirlo desde sí mismo."""
    try:
        local, publica = urlsplit(app.get("local") or ""), urlsplit(app.get("url") or "")
        return (local.hostname in _LOCALES and local.port == config.puerto) or (publica.hostname or "") in config.dominios
    except ValueError:  # una dirección mal escrita en Centinela
        return False


def _id(texto: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", sin_tildes(texto)).strip("-")[:64] or "app"


def _color(ident: str) -> str:
    return PALETA[int(hashlib.sha256(ident.encode()).hexdigest(), 16) % len(PALETA)]


def _nueva(ident: str, nombre: str, grupo: str) -> dict[str, Any]:
    return {
        "id": ident, "nombre": nombre, "descripcion": None, "grupo": grupo,
        "url": None, "local": None, "comprobacion_publica": None,
        "repo": None, "docker": None, "contenedores": [], "unidades": [],
        "centinela": None, "color": None, "favorita": None, "icono_config": None, "pase": None, "enlaces": [], "origen": [],
    }


def construir(
    config: Config,
    centinela_apps: dict[str, dict[str, Any]],
    contenedores: list[dict[str, Any]],
    repos: list[dict[str, Any]],
    unidades: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    apps: Apps = {}
    _de_centinela(apps, centinela_apps)
    _de_docker(apps, contenedores)
    _de_repos(apps, repos, contenedores)
    _de_systemd(apps, unidades, repos)
    _de_config(apps, config, contenedores)  # lo que dice timon.toml manda
    return _presentables(apps)


def _de_centinela(apps: Apps, centinela_apps: dict[str, dict[str, Any]]) -> None:
    """Nombre, grupo y direcciones de sus comprobaciones."""
    for ident, datos in centinela_apps.items():
        app = apps[ident] = _nueva(ident, datos["nombre"], datos.get("grupo") or "Aplicaciones")
        app["descripcion"] = datos.get("descripcion")
        app["centinela"] = ident
        app["origen"].append("centinela")
        for comprobacion in datos["comprobaciones"]:
            tipo = comprobacion.get("tipo")
            if tipo == "http" and comprobacion.get("url"):
                url = comprobacion["url"]
                host = urlsplit(url).hostname or ""
                if host in _LOCALES:
                    app["local"] = app["local"] or _base(url)
                elif not app["url"] or "públic" in (comprobacion.get("nombre") or ""):
                    app["url"] = _base(url)
                    app["comprobacion_publica"] = url
            elif tipo == "docker":
                if comprobacion.get("proyecto"):
                    app["docker"] = comprobacion["proyecto"]
                if comprobacion.get("contenedor"):
                    app["contenedores"].append(comprobacion["contenedor"])
            elif tipo == "systemd" and comprobacion.get("unidad"):
                app["unidades"].append(comprobacion["unidad"])


def _de_docker(apps: Apps, contenedores: list[dict[str, Any]]) -> None:
    """Cada proyecto de Compose es de una app: la que lo reclama o una nueva."""
    proyectos: dict[str, list[dict[str, Any]]] = {}
    for contenedor in contenedores:
        if contenedor.get("proyecto") and not contenedor.get("una_vez"):
            proyectos.setdefault(contenedor["proyecto"], []).append(contenedor)
    por_contenedor = {c["nombre"]: c for c in contenedores}
    for app in apps.values():
        for nombre in app["contenedores"]:
            contenedor = por_contenedor.get(nombre)
            if contenedor and contenedor.get("proyecto") and not app["docker"]:
                app["docker"] = contenedor["proyecto"]
    reclamados = {app["docker"] for app in apps.values() if app["docker"]}
    for proyecto, lista in sorted(proyectos.items()):
        if proyecto in reclamados:
            continue
        ident = _id(proyecto)
        app = apps.get(ident) or apps.setdefault(ident, _nueva(ident, proyecto, "Aplicaciones"))
        app["docker"] = proyecto
        app["origen"].append("docker")
    for app in apps.values():
        if app["docker"] in proyectos:
            nombres = [c["nombre"] for c in proyectos[app["docker"]]]
            app["contenedores"] = sorted(set(app["contenedores"]) | set(nombres))
            if not app["local"]:
                for contenedor in proyectos[app["docker"]]:
                    publicado = next((p for p in contenedor["puertos"] if p["ip"] in ("127.0.0.1", "0.0.0.0")), None)
                    if publicado:
                        app["local"] = f"http://127.0.0.1:{publicado['publico']}"
                        break


def _de_repos(apps: Apps, repos: list[dict[str, Any]], contenedores: list[dict[str, Any]]) -> None:
    """Por la carpeta desde la que se lanzó Compose o por el nombre."""
    por_ruta = {Path(r["ruta"]).resolve(): r for r in repos}
    usados: set[str] = set()
    for app in apps.values():
        carpeta = next(
            (c.get("carpeta") for c in contenedores if c.get("proyecto") == app["docker"] and c.get("carpeta")), None
        )
        if carpeta:
            destino = Path(carpeta).resolve()
            for ruta, repo in por_ruta.items():
                if destino == ruta or destino.is_relative_to(ruta):
                    app["repo"] = repo["nombre"]
                    usados.add(repo["nombre"])
                    break
    for repo in repos:
        if repo["nombre"] in usados:
            continue
        clave = sin_tildes(repo["nombre"])
        candidata = next(
            (a for a in apps.values() if not a["repo"] and (a["id"] == _id(repo["nombre"]) or sin_tildes(a["nombre"]) == clave)),
            None,
        )
        if not candidata:
            ident = _id(repo["nombre"])
            candidata = apps.setdefault(ident, _nueva(ident, repo["nombre"], "Proyectos"))
            candidata["origen"].append("repo")
        candidata["repo"] = repo["nombre"]
        usados.add(repo["nombre"])


def _de_systemd(apps: Apps, unidades: list[dict[str, Any]], repos: list[dict[str, Any]]) -> None:
    """Servicios del usuario que se ejecutan dentro de un repo."""
    rutas_repo = {Path(r["ruta"]).resolve(): r["nombre"] for r in repos}
    for unidad in unidades:
        if not unidad.get("usuario") or not unidad.get("carpeta"):
            continue
        destino = Path(unidad["carpeta"]).resolve()
        for ruta, nombre_repo in rutas_repo.items():
            if destino == ruta or destino.is_relative_to(ruta):
                app = next((a for a in apps.values() if a["repo"] == nombre_repo), None)
                if app and unidad["nombre"] not in app["unidades"]:
                    app["unidades"].append(unidad["nombre"])
                    if app["grupo"] == "Proyectos":
                        app["grupo"] = "Aplicaciones"


def _de_config(apps: Apps, config: Config, contenedores: list[dict[str, Any]]) -> None:
    for ajuste in config.apps:
        app = apps.get(ajuste.id)
        if not app:
            app = apps[ajuste.id] = _nueva(ajuste.id, ajuste.nombre or ajuste.id, ajuste.grupo or "Aplicaciones")
            app["origen"].append("config")
        for campo in ("nombre", "descripcion", "grupo", "url", "local", "repo", "color", "favorita"):
            valor = getattr(ajuste, campo)
            if valor is not None:
                app[campo] = valor
        if ajuste.docker:
            app["docker"] = ajuste.docker
            nombres = [c["nombre"] for c in contenedores if c.get("proyecto") == ajuste.docker or c["nombre"] == ajuste.docker]
            app["contenedores"] = sorted(set(app["contenedores"]) | set(nombres))
        if ajuste.unidades:
            app["unidades"] = sorted(set(app["unidades"]) | set(ajuste.unidades))
        if ajuste.centinela:
            app["centinela"] = ajuste.centinela
        if ajuste.enlaces:
            app["enlaces"] = ajuste.enlaces
        app["icono_config"] = ajuste.icono
        app["pase"] = ajuste.pase
        app["oculta"] = ajuste.oculta


def _presentables(apps: Apps) -> list[dict[str, Any]]:
    """Sin las ocultas, con color y monograma, y en el orden en el que se enseñan."""
    resultado = []
    for app in apps.values():
        if app.get("oculta"):
            continue
        app["color"] = app["color"] or _color(app["id"])
        app["monograma"] = _monograma(app["nombre"])
        app["unidades"] = sorted(set(app["unidades"]))
        resultado.append(app)
    orden_grupos = {"Aplicaciones": 0, "Webs": 1, "Proyectos": 2, "Infraestructura": 3}
    resultado.sort(key=lambda a: (orden_grupos.get(a["grupo"], 1.5), sin_tildes(a["nombre"])))
    return resultado


def _monograma(nombre: str) -> str:
    palabras = [p for p in re.split(r"[\s_.-]+", nombre) if p]
    if not palabras:
        return "?"
    if len(palabras) == 1:
        return palabras[0][:2].capitalize()
    return (palabras[0][0] + palabras[1][0]).upper()

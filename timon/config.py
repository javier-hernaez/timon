"""Lectura de ~/.config/timon/timon.toml.

Todo es opcional: sin fichero, Timón descubre las apps a partir de Docker, de
los repos de la carpeta de proyectos y, si existe, de la configuración de
Centinela. El fichero sirve para completar (dirección pública, color,
favoritas) o para añadir lo que no se puede descubrir.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import rutas
from .pases import RUTA_VALIDA

PLANTILLA = """\
# Configuración de Timón. Todo es opcional: lo que no pongas se descubre solo
# (contenedores de Docker, repos de la carpeta de proyectos, apps de Centinela).

[general]
escuchar = "127.0.0.1:8040"
proyectos = "~/work"          # carpeta con un repo por subcarpeta
fetch_minutos = 30            # git fetch automático en segundo plano; 0 = nunca
github = true                 # PR y CI con la orden gh (necesita gh auth login)
# Nombres por los que se entra si Timón está detrás de un túnel o un proxy. Las
# peticiones con otro nombre en Host se rechazan (protege del DNS rebinding).
# dominios = ["timon.ejemplo.com"]
# imagenes = false             # no preguntar a Docker Hub, GHCR… si hay imágenes nuevas
# comprobar_publicos = false   # no probar las webs públicas por IPv4 y por IPv6
# repos = ["~/otro-repo"]      # repos que no están en la carpeta de proyectos
# centinela = "~/.local/share/centinela/centinela.db"
# centinela_apps = "~/.config/centinela/apps"
# centinela_url = "https://centinela.ejemplo.com"
# clave_de_centinela = true    # se entra con la contraseña de Centinela en vez de con una propia
# clave_propia = true          # con la anterior: vale también la de Timón (python3 -m timon clave)
# copias = "~/.local/share/copias"    # carpeta con estado.json de la última copia
# unidades = ["copias.timer"]          # servicios de tu usuario que no se descubren solos
# unidades_sistema = ["docker.service"]
# discos = ["/"]
# interfaz_red = "eth0"        # por defecto, la que sale a internet
# docker = "/var/run/docker.sock"
# rompeolas = "~/rompeolas"    # carpeta de la puerta de tus webs: enseña a quién ha parado y la maneja

[avisos]
disco = 85                    # % de disco ocupado para avisar
temperatura = 85              # °C
cambios_horas = 24            # avisar de cambios sin commitear más antiguos que esto

# Una app por bloque. El id coincide con el de Centinela o con el proyecto de
# Docker Compose para completar lo descubierto; si no, crea una app nueva.
#
# [[app]]
# id = "tienda"
# nombre = "Tienda"
# descripcion = "La tienda y su panel"
# url = "https://tienda.ejemplo.com"
# local = "http://127.0.0.1:8000"
# repo = "tienda"              # subcarpeta dentro de proyectos
# docker = "tienda"            # proyecto de Compose o nombre del contenedor
# unidades = ["tienda-worker.service"]
# centinela = "tienda"         # si en Centinela tiene otro id
# grupo = "Webs"               # apartado en la página Apps
# color = "#2f6f8f"            # el de sus iniciales, si no tiene icono
# favorita = false             # no sale en el inicio (también se puede quitar desde la web)
# oculta = false               # true: no sale en ningún sitio
# icono = "https://tienda.ejemplo.com/logo.png"   # o un fichero; por defecto, el que declare su web
# pase = "/api/entrar/timon"   # entra en la app sin volver a escribir su contraseña (docs/pases.md)
# enlaces = [{ nombre = "Admin", url = "https://tienda.ejemplo.com/admin" }]
#
# Encargos a Claude Code (botón «Pedir a Claude»). Usa la orden claude de este equipo.
# [claude]
# activo = true
# carpeta = "~/work"            # donde trabaja; por defecto, la carpeta de proyectos
# modelo = ""                   # vacío: el que tenga Claude Code por defecto
# esfuerzo = ""                 # low, medium, high, xhigh o max
# minutos = 60                  # tiempo máximo por encargo
# orden = "/opt/claude/claude"  # si no está en el PATH ni en ~/.local/bin
# aparte = true                 # con systemd, fuera de timon.service: sobrevive a sus reinicios
# desde_internet = false        # pedir encargos entrando por Cloudflare u otro túnel público
# desbloqueo_minutos = 5        # tras escribir la clave de Claude, cuánto vale sin volver a pedirla (0 = siempre)
#
# Los encargos necesitan además su propia clave, que solo se crea en la terminal
# de este equipo: python3 -m timon clave-claude
#
# Aviso al reiniciar un servicio delicado desde el panel:
# [unidad."sesiones-remotas.service"]
# aviso = "Corta las sesiones remotas abiertas."
"""

_DOMINIO_VALIDO = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*(:\d{1,5})?$")
_ID_VALIDO = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


class ErrorConfig(ValueError):
    pass


@dataclass
class AppConfig:
    id: str
    nombre: str | None = None
    descripcion: str | None = None
    grupo: str | None = None
    url: str | None = None
    local: str | None = None
    repo: str | None = None
    docker: str | None = None
    unidades: list[str] = field(default_factory=list)
    centinela: str | None = None
    color: str | None = None
    favorita: bool | None = None
    oculta: bool = False
    icono: str | None = None
    pase: str | None = None
    enlaces: list[dict[str, str]] = field(default_factory=list)


@dataclass
class Avisos:
    disco: float = 85
    temperatura: float = 85
    cambios_horas: float = 24


@dataclass
class Config:
    host: str = "127.0.0.1"
    puerto: int = 8040
    proyectos: Path | None = None
    repos_extra: list[Path] = field(default_factory=list)
    fetch_minutos: int = 30
    github: bool = True
    centinela_db: Path | None = None
    centinela_apps: Path | None = None
    centinela_url: str | None = None
    clave_centinela: Path | None = None
    clave_propia: bool = False
    copias: Path | None = None
    docker: str = "/var/run/docker.sock"
    rompeolas: Path | None = None
    unidades_sistema: list[str] = field(default_factory=list)
    unidades_usuario: list[str] = field(default_factory=list)
    avisos_unidades: dict[str, str] = field(default_factory=dict)
    interfaz_red: str | None = None
    discos: list[str] = field(default_factory=lambda: ["/"])
    publicos: bool = True
    imagenes: bool = True
    avisos: Avisos = field(default_factory=Avisos)
    claude_activo: bool = True
    claude_orden: str | None = None
    claude_carpeta: Path | None = None
    claude_modelo: str | None = None
    claude_esfuerzo: str | None = None
    claude_minutos: int = 60
    claude_aparte: bool = True
    claude_desde_internet: bool = False
    claude_desbloqueo_minutos: int = 5
    dominios: list[str] = field(default_factory=list)
    apps: list[AppConfig] = field(default_factory=list)
    origen: Path | None = None


def _texto(valor: Any, campo: str) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ErrorConfig(f"«{campo}» tiene que ser texto")
    return valor.strip() or None


def _lista(valor: Any, campo: str) -> list[str]:
    if valor is None:
        return []
    if isinstance(valor, str):
        return [valor]
    if not isinstance(valor, list) or not all(isinstance(v, str) for v in valor):
        raise ErrorConfig(f"«{campo}» tiene que ser una lista de textos")
    return list(valor)


def _url(valor: Any, campo: str) -> str | None:
    texto = _texto(valor, campo)
    if texto and not re.match(r"^https?://[^\s/]+", texto):
        raise ErrorConfig(f"«{campo}» tiene que empezar por http:// o https://")
    return texto.rstrip("/") if texto else None


def _app(datos: dict[str, Any], posicion: int) -> AppConfig:
    ident = _texto(datos.get("id"), "id")
    if not ident or not _ID_VALIDO.match(ident):
        raise ErrorConfig(
            f"la app número {posicion} necesita un id en minúsculas (letras, números, - _ .)"
        )
    color = _texto(datos.get("color"), "color")
    if color and not re.match(r"^#[0-9a-fA-F]{6}$", color):
        raise ErrorConfig(f"{ident}: «color» tiene que ser como #2f6f8f")
    enlaces = []
    for enlace in datos.get("enlaces") or []:
        if not isinstance(enlace, dict):
            raise ErrorConfig(f"{ident}: cada enlace es {{ nombre = …, url = … }}")
        nombre = _texto(enlace.get("nombre"), "enlaces.nombre")
        url = _url(enlace.get("url"), "enlaces.url")
        if nombre and url:
            enlaces.append({"nombre": nombre, "url": url})
    pase = _texto(datos.get("pase"), "pase")
    if pase and not RUTA_VALIDA.fullmatch(pase):
        raise ErrorConfig(f"{ident}: «pase» es la ruta de la app que lo acepta, como /api/entrar/timon")
    favorita = datos.get("favorita")
    return AppConfig(
        id=ident,
        nombre=_texto(datos.get("nombre"), "nombre"),
        descripcion=_texto(datos.get("descripcion"), "descripcion"),
        grupo=_texto(datos.get("grupo"), "grupo"),
        url=_url(datos.get("url"), "url"),
        local=_url(datos.get("local"), "local"),
        repo=_texto(datos.get("repo"), "repo"),
        docker=_texto(datos.get("docker"), "docker"),
        unidades=_lista(datos.get("unidades"), "unidades"),
        centinela=_texto(datos.get("centinela"), "centinela"),
        color=color,
        favorita=bool(favorita) if favorita is not None else None,
        oculta=bool(datos.get("oculta", False)),
        icono=_texto(datos.get("icono"), "icono"),
        pase=pase,
        enlaces=enlaces,
    )


def desde_dict(datos: dict[str, Any], origen: Path | None = None) -> Config:
    general = datos.get("general") or {}
    config = Config(origen=origen)

    escuchar = _texto(general.get("escuchar"), "escuchar") or "127.0.0.1:8040"
    host, _, puerto = escuchar.rpartition(":")
    if not host or not puerto.isdigit():
        raise ErrorConfig("«escuchar» tiene que ser host:puerto, por ejemplo 127.0.0.1:8040")
    config.host, config.puerto = host.strip("[]"), int(puerto)

    config.proyectos = rutas.expandir(general.get("proyectos", "~/work"))
    config.repos_extra = [rutas.expandir(r) for r in _lista(general.get("repos"), "repos")]  # type: ignore[misc]
    config.fetch_minutos = int(general.get("fetch_minutos", 30))
    config.github = bool(general.get("github", True))
    config.centinela_db = rutas.expandir(
        general.get("centinela", "~/.local/share/centinela/centinela.db")
    )
    config.centinela_apps = rutas.expandir(
        general.get("centinela_apps", "~/.config/centinela/apps")
    )
    config.centinela_url = _url(general.get("centinela_url"), "centinela_url")
    if general.get("clave_de_centinela") and config.centinela_db:
        config.clave_centinela = config.centinela_db.parent / "clave"
        config.clave_propia = bool(general.get("clave_propia"))
    config.copias = rutas.expandir(general.get("copias", "~/.local/share/copias"))
    config.docker = _texto(general.get("docker"), "docker") or "/var/run/docker.sock"
    config.rompeolas = rutas.expandir(_texto(general.get("rompeolas"), "rompeolas"))
    config.unidades_sistema = _lista(general.get("unidades_sistema"), "unidades_sistema")
    config.unidades_usuario = _lista(general.get("unidades"), "unidades")
    config.interfaz_red = _texto(general.get("interfaz_red"), "interfaz_red")
    config.dominios = [d.strip().lower() for d in _lista(general.get("dominios"), "dominios")]
    for dominio in config.dominios:
        if not _DOMINIO_VALIDO.match(dominio):
            raise ErrorConfig(f"«{dominio}» no es un nombre válido en dominios (solo el nombre, sin https:// ni ruta)")
    config.discos = _lista(general.get("discos"), "discos") or ["/"]
    config.imagenes = bool(general.get("imagenes", True))
    config.publicos = bool(general.get("comprobar_publicos", True))

    avisos = datos.get("avisos") or {}
    config.avisos = Avisos(
        disco=float(avisos.get("disco", 85)),
        temperatura=float(avisos.get("temperatura", 85)),
        cambios_horas=float(avisos.get("cambios_horas", 24)),
    )

    claude = datos.get("claude") or {}
    if not isinstance(claude, dict):
        raise ErrorConfig("[claude] tiene que ser una tabla")
    config.claude_activo = bool(claude.get("activo", True))
    config.claude_orden = _texto(claude.get("orden"), "claude.orden")
    config.claude_carpeta = rutas.expandir(claude.get("carpeta")) or config.proyectos
    config.claude_modelo = _texto(claude.get("modelo"), "claude.modelo")
    esfuerzo = _texto(claude.get("esfuerzo"), "claude.esfuerzo")
    if esfuerzo and esfuerzo not in ("low", "medium", "high", "xhigh", "max"):
        raise ErrorConfig("claude.esfuerzo tiene que ser low, medium, high, xhigh o max")
    config.claude_esfuerzo = esfuerzo
    config.claude_minutos = max(5, int(claude.get("minutos", 60)))
    config.claude_aparte = bool(claude.get("aparte", True))
    config.claude_desde_internet = bool(claude.get("desde_internet", False))
    config.claude_desbloqueo_minutos = min(max(int(claude.get("desbloqueo_minutos", 5)), 0), 30)

    for nombre, ajustes in (datos.get("unidad") or {}).items():
        if isinstance(ajustes, dict) and ajustes.get("aviso"):
            config.avisos_unidades[nombre] = str(ajustes["aviso"])

    vistos: set[str] = set()
    for posicion, bloque in enumerate(datos.get("app") or [], start=1):
        if not isinstance(bloque, dict):
            raise ErrorConfig("cada [[app]] tiene que ser una tabla")
        app = _app(bloque, posicion)
        if app.id in vistos:
            raise ErrorConfig(f"el id «{app.id}» está repetido")
        vistos.add(app.id)
        config.apps.append(app)
    return config


def cargar(ruta: Path | None = None) -> Config:
    ruta = ruta or rutas.fichero_config()
    if not ruta.exists():
        return desde_dict({}, None)
    try:
        datos = tomllib.loads(ruta.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ErrorConfig(f"{ruta}: {error}") from error
    return desde_dict(datos, ruta)


def crear_plantilla() -> Path:
    ruta = rutas.fichero_config()
    if not ruta.exists():
        rutas.preparar()
        ruta.write_text(PLANTILLA, encoding="utf-8")
        ruta.chmod(0o600)
    return ruta

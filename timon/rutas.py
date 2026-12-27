"""Dónde vive cada cosa: configuración en ~/.config/timon y datos en ~/.local/share/timon.

Respeta XDG_CONFIG_HOME y XDG_DATA_HOME, y TIMON_CONFIG / TIMON_DATOS para
apuntar a otra carpeta (lo usan las pruebas y la demo).
"""

from __future__ import annotations

import os
from pathlib import Path


def _xdg(variable: str, por_defecto: str) -> Path:
    valor = os.environ.get(variable)
    return Path(valor) if valor else Path.home() / por_defecto


def carpeta_config() -> Path:
    if os.environ.get("TIMON_CONFIG"):
        return Path(os.environ["TIMON_CONFIG"])
    return _xdg("XDG_CONFIG_HOME", ".config") / "timon"


def carpeta_datos() -> Path:
    if os.environ.get("TIMON_DATOS"):
        return Path(os.environ["TIMON_DATOS"])
    return _xdg("XDG_DATA_HOME", ".local/share") / "timon"


def fichero_config() -> Path:
    return carpeta_config() / "timon.toml"


def base_de_datos() -> Path:
    return carpeta_datos() / "timon.db"


def fichero_clave() -> Path:
    return carpeta_datos() / "clave"


def fichero_clave_claude() -> Path:
    return carpeta_datos() / "clave-claude"


def fichero_secreto() -> Path:
    return carpeta_datos() / "secreto"


def carpeta_iconos() -> Path:
    return carpeta_datos() / "iconos"


def carpeta_pases() -> Path:
    return carpeta_config() / "pases"


def preparar() -> None:
    """Crea las carpetas con permisos solo para el usuario."""
    for carpeta in (carpeta_config(), carpeta_datos()):
        carpeta.mkdir(parents=True, exist_ok=True)
        carpeta.chmod(0o700)


def expandir(ruta: str | os.PathLike[str] | None) -> Path | None:
    if not ruta:
        return None
    return Path(os.path.expandvars(os.path.expanduser(str(ruta))))

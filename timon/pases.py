"""Pases: abrir otra app desde Timón sin volver a escribir una contraseña.

Timón firma un pase que vale para una sola app, una sola vez y durante un minuto.
El navegador se lo entrega a la app en un formulario (nunca en la dirección, que
queda en historiales y registros) y la app, si es bueno, abre su propia sesión.
Cada app comparte con Timón un secreto distinto: quien se haga con el de una no
puede entrar en las demás.

El pase es un JWT firmado con HS256, así que se puede comprobar con cualquier
biblioteca; en docs/pases.md está cómo hacerlo sin ninguna.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import rutas
from .seguridad import escribir_privado, leer_clave

DURACION = 60
EMISOR = "timon"
RUTA_VALIDA = re.compile(r"/(?!/)[A-Za-z0-9/_.-]{0,200}")


def _b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


CABECERA = _b64(b'{"alg":"HS256","typ":"JWT"}')


def origen(url: str) -> str:
    """El origen de una dirección (https://app.ejemplo.com), sin ruta."""
    partes = urlsplit(url)
    return f"{partes.scheme}://{partes.netloc}".lower()


def firmar(secreto: str, destino: str, ahora: float | None = None) -> str:
    """Un pase para la app que está en `destino`."""
    emitido = int(ahora if ahora is not None else time.time())
    datos = {"iss": EMISOR, "aud": origen(destino), "iat": emitido, "exp": emitido + DURACION, "jti": secrets.token_urlsafe(16)}
    cuerpo = f"{CABECERA}.{_b64(json.dumps(datos, separators=(',', ':')).encode())}"
    return f"{cuerpo}.{_b64(hmac.new(secreto.encode(), cuerpo.encode(), hashlib.sha256).digest())}"


# ---------------------------------------------------------------- secretos
def fichero(app: str) -> Path:
    return rutas.carpeta_pases() / app


def secreto(app: str) -> str | None:
    return leer_clave(fichero(app))


def crear_secreto(app: str) -> str:
    nuevo = secrets.token_urlsafe(32)
    escribir_privado(fichero(app), nuevo + "\n")
    rutas.carpeta_pases().chmod(0o700)
    return nuevo


def poner_en_env(ruta: Path, variable: str, valor: str) -> None:
    """Escribe VARIABLE=valor en un .env, cambiando la línea si ya estaba y sin tocar lo demás."""
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,80}", variable):
        raise ValueError("el nombre de la variable tiene que ir en mayúsculas, como APP_TIMON_SECRETO")
    ruta = ruta.resolve()  # si es un enlace, se cambia el fichero al que apunta
    lineas = ruta.read_text(encoding="utf-8").splitlines() if ruta.exists() else []
    nueva = f"{variable}={valor}"
    for i, linea in enumerate(lineas):
        if re.match(rf"\s*(export\s+)?{variable}\s*=", linea):
            lineas[i] = nueva
            break
    else:
        lineas.append(nueva)
    escribir_privado(ruta, "\n".join(lineas) + "\n")

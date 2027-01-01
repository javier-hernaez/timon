"""Claves, sesiones y freno a los intentos.

- Las claves se guardan con scrypt en ficheros legibles solo por el usuario; si
  el fichero es de otro usuario no se usa, y si tiene permisos abiertos se cierran.
- La clave del panel puede ser la de Centinela (clave_de_centinela en la
  configuración): se comprueba contra su fichero, sin copiarla. Con clave_propia
  vale además la de Timón.
- Las sesiones son un token aleatorio en una cookie HttpOnly; en la base de datos
  solo queda su SHA-256, así que copiar la base no da acceso. Caducan tras 7 días
  sin usarse, a los 30 en cualquier caso, y al cambiar la clave con la que se abrieron.
  Si una aparece en un país desde el que nunca ha entrado, hay que volver a entrar:
  es lo que se ve cuando a alguien le roban la cookie.
- Tras 5 fallos desde una misma red en 15 minutos no se aceptan más intentos de
  entrada durante ese rato, y hay un tope para todas juntas por si cambian de IP.
  Cada intento se apunta antes de comprobarlo, para que muchos a la vez no se cuelen.
  Un equipo en el que ya se ha entrado lleva su propia cuenta: así, quien prueba
  claves desde fuera no puede dejarte sin entrar.
- Con una llave de acceso puesta (llaves.py), desde internet la clave sola no basta.
- Los encargos a Claude piden además otra clave, que solo se crea en la terminal
  (python3 -m timon clave-claude). Cada fallo cierra la sesión que lo intentó;
  3 fallos en una hora bloquean los encargos una hora y 5 en un día los bloquean
  hasta que se vuelva a poner la clave en la terminal.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import logging
import math
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from .almacen import Almacen
from .textos import navegador

log = logging.getLogger("timon.seguridad")

DURACION_SESION = 30 * 86400
INACTIVIDAD_SESION = 7 * 86400
VENTANA_INTENTOS = 15 * 60
MAX_INTENTOS_IP = 5
MAX_INTENTOS_EQUIPO = 10
MAX_INTENTOS_GLOBAL = 30
MAX_INTENTOS_DIA = 150
DURACION_EQUIPO = 390 * 86400
CONFIRMACION = 5 * 60  # tras confirmar quién eres, lo que dura para cambiar llaves y otras cosas delicadas
FALLOS_CLAUDE_HORA = 3
FALLOS_CLAUDE_DIA = 5
_N, _R, _P = 2**16, 8, 1

MINIMO_PANEL = {"largo": 16, "distintos": 8, "bits": 70}
MINIMO_CLAUDE = {"largo": 20, "distintos": 12, "bits": 100}
_PROHIBIDAS = ("password", "contraseña", "contrasena", "qwerty", "asdfgh", "123456", "timon", "timón", "claude", "admin")
_SIN_AMBIGUOS = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


# ------------------------------------------------------------------ claves
class Saturado(Exception):
    """Ya se están comprobando demasiadas claves a la vez."""


# Cada comprobación ocupa 64 MB y un núcleo durante una décima: sin un tope, probar muchas a la vez tumbaría el equipo.
_PLAZAS = threading.BoundedSemaphore(2)


def _scrypt(clave: str, sal: bytes, n: int = _N, r: int = _R, p: int = _P) -> bytes:
    if not _PLAZAS.acquire(timeout=4):
        raise Saturado
    try:
        return hashlib.scrypt(clave.encode("utf-8"), salt=sal, n=n, r=r, p=p, maxmem=128 * 1024 * 1024, dklen=32)
    finally:
        _PLAZAS.release()


def cifrar_clave(clave: str) -> str:
    sal = secrets.token_bytes(16)
    resumen = _scrypt(clave, sal)
    return "scrypt${}${}${}${}${}".format(
        _N, _R, _P, base64.b64encode(sal).decode(), base64.b64encode(resumen).decode()
    )


def _octetos(sal: str, resumen: str) -> tuple[bytes, bytes]:
    """Sal y resumen de una clave guardada: Timón los escribe en base64 y Centinela en hexadecimal."""
    if re.fullmatch(r"[0-9a-f]{32}", sal) and re.fullmatch(r"[0-9a-f]{64}", resumen):
        return bytes.fromhex(sal), bytes.fromhex(resumen)
    return base64.b64decode(sal, validate=True), base64.b64decode(resumen, validate=True)


def comprobar_clave(clave: str, guardada: str) -> bool:
    try:
        tipo, n, r, p, sal, resumen = guardada.strip().split("$")
        if tipo != "scrypt" or int(n) > 2**20 or int(r) > 32 or int(p) > 16:
            return False
        sal_, resumen_ = _octetos(sal, resumen)
        return hmac.compare_digest(_scrypt(clave, sal_, int(n), int(r), int(p)), resumen_)
    except (ValueError, TypeError):
        return False


def guardar_clave(ruta: Path, clave: str) -> None:
    escribir_privado(ruta, cifrar_clave(clave) + "\n")


def leer_clave(ruta: Path) -> str | None:
    """La clave guardada, o None si no hay o el fichero no es de fiar (de otro usuario)."""
    try:
        estado = ruta.stat()
    except FileNotFoundError:
        return None
    if estado.st_uid != os.getuid():
        log.error("%s no es de este usuario: no lo uso", ruta)
        return None
    if estado.st_mode & 0o077:
        log.warning("%s tenía permisos abiertos (%o): los cierro", ruta, estado.st_mode & 0o777)
        ruta.chmod(0o600)
    return ruta.read_text(encoding="utf-8").strip() or None


def escribir_privado(ruta: Path, contenido: str | bytes) -> None:
    """Escribe un fichero que solo puede leer el usuario, sin que llegue a existir con otros permisos."""
    ruta.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporal = ruta.with_name(f".{ruta.name}.tmp")
    descriptor = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as fichero:
        fichero.write(contenido.encode() if isinstance(contenido, str) else contenido)
    temporal.chmod(0o600)
    temporal.replace(ruta)


def leer_o_crear_secreto(ruta: Path) -> str:
    """Un secreto aleatorio guardado en un fichero; si no está, lo crea."""
    guardado = leer_clave(ruta)
    if not guardado:
        guardado = secrets.token_urlsafe(32)
        escribir_privado(ruta, guardado + "\n")
    return guardado


def bits_estimados(clave: str) -> float:
    """Estimación prudente de la entropía: tamaño del alfabeto usado por la longitud efectiva."""
    alfabeto = 0
    if re.search(r"[a-z]", clave):
        alfabeto += 26
    if re.search(r"[A-Z]", clave):
        alfabeto += 26
    if re.search(r"[0-9]", clave):
        alfabeto += 10
    if re.search(r"[ -/:-@\[-`{-~]", clave):
        alfabeto += 33
    if re.search(r"[^\x00-\x7f]", clave):
        alfabeto += 20
    # Las repeticiones (aaaa) y las secuencias (abcd, 4321) apenas suman.
    efectiva = re.sub(r"(.)\1{2,}", r"\1\1", clave)
    efectiva = len(efectiva) - _largo_secuencias(efectiva)
    return max(efectiva, 0) * math.log2(max(alfabeto, 1))


def _largo_secuencias(texto: str) -> int:
    sobrantes = 0
    racha = 1
    for anterior, actual in zip(texto, texto[1:]):
        if abs(ord(actual) - ord(anterior)) == 1:
            racha += 1
            if racha > 2:
                sobrantes += 1
        else:
            racha = 1
    return sobrantes


def problemas_clave(clave: str, minimo: dict[str, int]) -> list[str]:
    """Por qué una clave no vale (lista vacía si vale)."""
    problemas = []
    if len(clave) < minimo["largo"]:
        problemas.append(f"tiene que tener al menos {minimo['largo']} caracteres")
    if len(set(clave)) < minimo["distintos"]:
        problemas.append(f"necesita al menos {minimo['distintos']} caracteres distintos")
    if clave != clave.strip():
        problemas.append("no puede empezar ni terminar con espacios")
    minusculas = clave.lower()
    prohibida = next((p for p in _PROHIBIDAS if p in minusculas), None)
    if prohibida:
        problemas.append(f"no puede contener «{prohibida}»")
    if not problemas and bits_estimados(clave) < minimo["bits"]:
        problemas.append("es demasiado predecible: alárgala o mezcla mayúsculas, números y símbolos")
    return problemas


def generar_clave(grupos: int = 6) -> str:
    """Clave aleatoria fácil de copiar: grupos de 5 caracteres sin letras ambiguas (unos 170 bits)."""
    while True:
        clave = "-".join("".join(secrets.choice(_SIN_AMBIGUOS) for _ in range(5)) for _ in range(grupos))
        if not problemas_clave(clave, MINIMO_CLAUDE):
            return clave


class Cerradura:
    """Las claves con las que se entra en el panel: la de Centinela, la propia o, si así se ha configurado, cualquiera de las dos."""

    def __init__(self, propia: Path, de_centinela: Path | None = None, ambas: bool = False) -> None:
        self.propia = propia
        self.de_centinela = de_centinela
        self.ambas = ambas

    def _vigentes(self) -> list[tuple[str, str]]:
        """De quién es cada clave que vale ahora y cómo está guardada."""
        # Si a Centinela le falta la clave, sigue valiendo la propia: mejor eso que no poder entrar.
        ficheros = (("centinela", self.de_centinela), ("propia", self.propia))
        puestas = [(de, guardada) for de, fichero in ficheros if fichero and (guardada := leer_clave(fichero))]
        return puestas if self.ambas else puestas[:1]

    @property
    def puesta(self) -> bool:
        return bool(self._vigentes())

    @property
    def es_de_centinela(self) -> bool:
        """Si solo se entra con la de Centinela."""
        return [de for de, _ in self._vigentes()] == ["centinela"] and not self.ambas

    @property
    def valen_dos(self) -> bool:
        return len(self._vigentes()) == 2

    def abre(self, clave: str) -> str:
        """De quién es la clave («centinela» o «propia») o nada, si no es buena."""
        if not clave or len(clave) > 1024:
            return ""
        return next((de for de, guardada in self._vigentes() if comprobar_clave(clave, guardada)), "")

    def huella(self) -> str:
        """Cambia cuando cambia alguna clave: las sesiones abiertas con las anteriores dejan de valer."""
        vigentes = self._vigentes()
        return huella("\n".join(guardada for _, guardada in vigentes))[:32] if vigentes else ""


# ---------------------------------------------------------------- sesiones
def huella(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Sesiones:
    def __init__(self, almacen: Almacen, cerradura: Cerradura | None = None) -> None:
        self.almacen = almacen
        self.cerradura = cerradura

    def _clave(self) -> str:
        return self.cerradura.huella() if self.cerradura else ""

    def crear(self, agente: str = "", ip: str = "", metodo: str = "clave", paises: set[str] | None = None) -> str:
        token = secrets.token_urlsafe(32)
        ahora = int(time.time())
        self.almacen.ejecutar(
            "INSERT INTO sesiones (huella, creada, caduca, agente, ip, usada, clave, metodo, paises, confirmada) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (huella(token), ahora, ahora + INACTIVIDAD_SESION, agente[:200], ip[:64], ahora, self._clave(), metodo,
             ",".join(sorted(paises or ())), ahora))
        self.almacen.ejecutar("DELETE FROM sesiones WHERE caduca < ?", (ahora,))
        return token

    def _fila(self, token: str | None) -> dict[str, Any] | None:
        """La sesión de ese token, si sigue viva."""
        if not token or len(token) > 100:
            return None
        ahora = int(time.time())
        fila = self.almacen.uno("SELECT * FROM sesiones WHERE huella = ?", (huella(token),))
        if not fila or fila["caduca"] < ahora or fila["creada"] + DURACION_SESION < ahora:
            return None
        return None if self.cerradura and fila["clave"] != self._clave() else fila

    def paises(self, token: str | None) -> set[str]:
        """Los países desde los que ya se ha entrado con esa sesión."""
        fila = self._fila(token)
        return set(fila["paises"].split(",")) - {""} if fila else set()

    def situacion(self, token: str | None, pais: str = "") -> str:
        """«abierta», «cerrada» o, si aparece en un país nuevo, «otro_pais»."""
        fila = self._fila(token)
        if not fila or not token:
            return "cerrada"
        if pais and fila["paises"] and pais not in fila["paises"].split(","):
            return "otro_pais"
        # Caduca tras INACTIVIDAD_SESION sin usarse y nunca pasa de DURACION_SESION; se renueva como mucho cada hora.
        ahora = int(time.time())
        objetivo = min(fila["creada"] + DURACION_SESION, ahora + INACTIVIDAD_SESION)
        if abs(objetivo - fila["caduca"]) > 3600:
            self.almacen.ejecutar("UPDATE sesiones SET caduca = ?, usada = ? WHERE huella = ?", (objetivo, ahora, huella(token)))
        return "abierta"

    def valida(self, token: str | None, pais: str = "") -> bool:
        return self.situacion(token, pais) == "abierta"

    def confirmar(self, token: str | None) -> None:
        if token:
            self.almacen.ejecutar("UPDATE sesiones SET confirmada = ? WHERE huella = ?", (int(time.time()), huella(token)))

    def confirmada(self, token: str | None) -> bool:
        """Si hace poco que esa sesión ha demostrado quién es: hace falta para lo que cambia la propia seguridad."""
        fila = self._fila(token)
        return bool(fila and fila["confirmada"] + CONFIRMACION >= time.time())

    def equipo(self, token: str | None) -> str:
        """Con qué nombre conoce la puerta de las webs el equipo de esa sesión; vacío si no lo conoce."""
        fila = self._fila(token)
        return fila["equipo"] if fila else ""

    def poner_equipo(self, token: str, equipo: str) -> None:
        self.almacen.ejecutar("UPDATE sesiones SET equipo = ? WHERE huella = ?", (equipo, huella(token)))

    def cerrar_equipo(self, equipo: str) -> int:
        """Cierra las que haya abiertas en ese equipo."""
        return self.almacen.ejecutar("DELETE FROM sesiones WHERE equipo = ? AND equipo <> ''", (equipo,))

    def cerrar(self, token: str | None) -> None:
        if token:
            self.almacen.ejecutar("DELETE FROM sesiones WHERE huella = ?", (huella(token),))

    def cerrar_todas(self, menos: str | None = None) -> int:
        """Cierra todas las sesiones, o todas menos la del token que se diga."""
        return self.almacen.ejecutar("DELETE FROM sesiones WHERE huella <> ?", (huella(menos) if menos else "",))

    def lista(self, actual: str | None = None) -> list[dict[str, object]]:
        filas = self.almacen.consulta(
            "SELECT huella, creada, caduca, usada, agente, ip, metodo, clave FROM sesiones WHERE caduca >= ? ORDER BY usada DESC",
            (int(time.time()),))
        esta = huella(actual) if actual else None
        vigente = self._clave()
        return [{**{k: f[k] for k in ("creada", "caduca", "usada", "agente", "ip", "metodo")}, "navegador": navegador(f["agente"]),
                 "actual": f["huella"] == esta}
                for f in filas if not self.cerradura or f["clave"] == vigente]


def _red(ip: str) -> str:
    """La red desde la que se intenta: en IPv6 cualquiera tiene un /64 entero de direcciones para él."""
    try:
        direccion = ipaddress.ip_address(ip)
    except ValueError:
        return ip[:64]
    if direccion.version == 4:
        return str(direccion)
    if direccion.ipv4_mapped:
        return str(direccion.ipv4_mapped)
    return str(ipaddress.ip_network(f"{direccion}/64", strict=False))


class Equipos:
    """Reconoce los equipos en los que ya se ha entrado, con una cookie firmada que no da acceso a nada."""

    def __init__(self, fichero: Path) -> None:
        self.fichero = fichero

    def _secreto(self) -> bytes:
        return leer_o_crear_secreto(self.fichero).encode()

    def _firma(self, ident: str) -> str:
        return hmac.new(self._secreto(), f"equipo:{ident}".encode(), hashlib.sha256).hexdigest()[:40]

    def nuevo(self) -> str:
        ident = secrets.token_hex(8)
        return f"{ident}.{self._firma(ident)}"

    def reconocer(self, valor: str | None) -> str | None:
        ident, _, firma = (valor or "")[:100].partition(".")
        if not ident or not firma or not hmac.compare_digest(self._firma(ident), firma):
            return None
        return ident


class Limitador:
    def __init__(self, almacen: Almacen) -> None:
        self.almacen = almacen

    @staticmethod
    def _quien(ip: str, equipo: str | None) -> str:
        return f"equipo:{equipo}" if equipo else _red(ip)

    def intentar(self, ip: str, equipo: str | None = None) -> int:
        """Apunta un intento. Si ya no quedan, no lo apunta y dice cuántos segundos hay que esperar."""
        with self.almacen.todo_seguido():
            espera = self._espera(ip, equipo)
            if not espera:
                ahora = int(time.time())
                self.almacen.ejecutar("INSERT INTO intentos (ip, ts) VALUES (?, ?)", (self._quien(ip, equipo), ahora))
                self.almacen.ejecutar("DELETE FROM intentos WHERE ts < ?", (ahora - 86400,))
        return espera

    def _espera(self, ip: str, equipo: str | None) -> int:
        ahora = int(time.time())
        desde = ahora - VENTANA_INTENTOS
        tope = MAX_INTENTOS_EQUIPO if equipo else MAX_INTENTOS_IP
        propios = self.almacen.consulta(
            "SELECT ts FROM intentos WHERE ip = ? AND ts >= ? ORDER BY ts", (self._quien(ip, equipo), desde))
        if len(propios) >= tope:
            return max(1, propios[-tope]["ts"] + VENTANA_INTENTOS - ahora)
        if equipo:
            return 0
        ajenos = self.almacen.uno(
            "SELECT COUNT(*) AS dia, COALESCE(SUM(ts >= ?), 0) AS rato FROM intentos WHERE ts >= ? AND ip NOT LIKE 'equipo:%'",
            (desde, ahora - 86400))
        if ajenos and (ajenos["rato"] >= MAX_INTENTOS_GLOBAL or ajenos["dia"] >= MAX_INTENTOS_DIA):
            return 600
        return 0

    def exito(self, ip: str, equipo: str | None = None) -> None:
        self.almacen.ejecutar("DELETE FROM intentos WHERE ip IN (?, ?)", (self._quien(ip, equipo), _red(ip)))


# ------------------------------------------------------- guarda de Claude
class ErrorGuardia(Exception):
    def __init__(self, estado: int, mensaje: str, cerrar_sesion: bool = False) -> None:
        super().__init__(mensaje)
        self.estado = estado
        self.mensaje = mensaje
        self.cerrar_sesion = cerrar_sesion


class GuardiaClaude:
    """La clave aparte que hace falta para encargar trabajo a Claude."""

    def __init__(self, almacen: Almacen, fichero: Path) -> None:
        self.almacen = almacen
        self.fichero = fichero

    def configurada(self) -> bool:
        return leer_clave(self.fichero) is not None

    def bloqueo(self) -> tuple[bool, int]:
        """(bloqueado hasta poner otra clave, segundos de bloqueo temporal)."""
        ahora = int(time.time())
        del_dia = self.almacen.consulta("SELECT ts FROM intentos_claude WHERE ts >= ? ORDER BY ts", (ahora - 86400,))
        if len(del_dia) >= FALLOS_CLAUDE_DIA:
            return True, 0
        de_la_hora = [f["ts"] for f in del_dia if f["ts"] >= ahora - 3600]
        if len(de_la_hora) >= FALLOS_CLAUDE_HORA:
            return False, max(1, de_la_hora[-FALLOS_CLAUDE_HORA] + 3600 - ahora)
        return False, 0

    def restante(self, token: str | None) -> int:
        """Segundos que le quedan a la sesión con los encargos desbloqueados."""
        if not token or len(token) > 100:
            return 0
        fila = self.almacen.uno("SELECT claude_hasta FROM sesiones WHERE huella = ?", (huella(token),))
        return max(0, (fila["claude_hasta"] if fila else 0) - int(time.time()))

    def estado(self, token: str | None) -> dict[str, object]:
        permanente, segundos = self.bloqueo()
        return {"clave": self.configurada(), "desbloqueo": self.restante(token),
                "bloqueado": "permanente" if permanente else segundos or None}

    def autorizar(self, token: str | None, clave: str | None, ip: str, minutos: int) -> None:
        """Deja pasar si la sesión está desbloqueada o la clave es buena; si no, lanza ErrorGuardia."""
        guardada = leer_clave(self.fichero)
        if not guardada:
            raise ErrorGuardia(403, "Los encargos a Claude necesitan su propia clave. Créala en la terminal del equipo: "
                                    "python3 -m timon clave-claude")
        with self.almacen.todo_seguido():
            permanente, segundos = self.bloqueo()
            if permanente:
                raise ErrorGuardia(423, "Los encargos a Claude están bloqueados por demasiados intentos con una clave mala. "
                                        "Para volver a usarlos, pon otra clave en la terminal: python3 -m timon clave-claude")
            if segundos:
                raise ErrorGuardia(423, f"Demasiados intentos con la clave de Claude. Prueba dentro de {max(1, round(segundos / 60))} min.")
            if not clave:
                if self.restante(token):
                    return
                raise ErrorGuardia(403, "Escribe la clave de Claude.")
            intento = self.almacen.ejecutar("INSERT INTO intentos_claude (ip, ts) VALUES (?, ?)", (ip[:64], int(time.time())))
        if len(clave) > 1024 or not comprobar_clave(clave, guardada):
            time.sleep(0.5)
            raise ErrorGuardia(401, "Esa no es la clave de Claude. Por seguridad se ha cerrado la sesión.", cerrar_sesion=True)
        self.almacen.ejecutar("DELETE FROM intentos_claude WHERE rowid = ?", (intento,))
        if token:
            hasta = int(time.time()) + minutos * 60
            self.almacen.ejecutar("UPDATE sesiones SET claude_hasta = ? WHERE huella = ?", (hasta, huella(token)))

    def bloquear_sesiones(self) -> None:
        self.almacen.ejecutar("UPDATE sesiones SET claude_hasta = 0")

    def reiniciar(self) -> None:
        """Tras poner una clave nueva: fuera los fallos acumulados y los desbloqueos."""
        self.almacen.ejecutar("DELETE FROM intentos_claude")
        self.bloquear_sesiones()

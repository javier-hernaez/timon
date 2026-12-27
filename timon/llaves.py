"""Llaves de acceso (WebAuthn) y códigos de recuperación.

Una llave de acceso vive en el móvil, en el ordenador o en una llave física y se
abre con la cara, la huella o un PIN. Aquí solo se guarda su parte pública. En
cuanto hay una, la contraseña sola deja de valer desde internet: se entra con la
llave, o con la contraseña y un código de recuperación. En el propio equipo la
contraseña sigue bastando, para no quedarse fuera.

- Una llave solo firma para la dirección en la que se creó, así que una página
  que imite a Timón no consigue nada con ella.
- Cada reto es de un solo uso, vale tres minutos y solo para lo que se pidió. Va
  firmado en vez de guardado: pedir muchos no gasta memoria.
- Se admiten ES256 y RS256, lo que usan los móviles, los ordenadores y las llaves
  físicas. Comprobar una firma es aritmética con números públicos: no hay ningún
  secreto que se pueda filtrar por lo que tarda.

Sigue los apartados 7.1 y 7.2 de https://www.w3.org/TR/webauthn-3/, sin atestación.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .almacen import Almacen
from .seguridad import leer_o_crear_secreto

DURACION_RETO = 180
MAX_LLAVES = 20
CODIGOS = 10
ES256, RS256 = -7, -257
_PRESENTE, _VERIFICADO, _COPIABLE, _COPIADA, _CON_LLAVE, _CON_EXTENSIONES = 0x01, 0x04, 0x08, 0x10, 0x40, 0x80
_LETRAS_CODIGO = "abcdefghjkmnpqrstuvwxyz23456789"  # sin las que se confunden al copiarlas a mano


class ErrorLlave(Exception):
    """El motivo va al registro; a quien intenta entrar solo se le dice que no ha podido ser."""


def b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def desde_b64(texto: Any, maximo: int = 8192) -> bytes:
    if not isinstance(texto, str) or len(texto) > maximo or not re.fullmatch(r"[A-Za-z0-9_-]*", texto):
        raise ErrorLlave("no es base64url")
    try:
        return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))
    except (ValueError, binascii.Error) as error:
        raise ErrorLlave("no es base64url") from error


# -------------------------------------------------------------------- CBOR
def _cbor(datos: bytes, i: int, fondo: int = 0) -> tuple[Any, int]:
    """Un valor CBOR y dónde acaba. Solo lo que usa WebAuthn: enteros, bytes, texto, listas, mapas y booleanos."""
    if fondo > 6 or i >= len(datos):
        raise ErrorLlave("CBOR cortado o demasiado profundo")
    mayor, menor = datos[i] >> 5, datos[i] & 31
    i += 1
    if menor > 27:
        raise ErrorLlave("CBOR de longitud indefinida")
    n = menor
    if menor >= 24:
        largo = 1 << (menor - 24)
        n = int.from_bytes(_trozo(datos, i, largo), "big")
        i += largo
    if mayor == 0:
        return n, i
    if mayor == 1:
        return -1 - n, i
    if mayor == 2:
        return _trozo(datos, i, n), i + n
    if mayor == 3:
        return _trozo(datos, i, n).decode("utf-8"), i + n
    if mayor == 4:
        lista = []
        for _ in range(n):
            valor, i = _cbor(datos, i, fondo + 1)
            lista.append(valor)
        return lista, i
    if mayor == 5:
        mapa: dict[Any, Any] = {}
        for _ in range(n):
            clave, i = _cbor(datos, i, fondo + 1)
            if not isinstance(clave, (int, str)) or clave in mapa:
                raise ErrorLlave("clave de CBOR rara o repetida")
            mapa[clave], i = _cbor(datos, i, fondo + 1)
        return mapa, i
    if mayor == 7 and menor in (20, 21, 22):
        return {20: False, 21: True, 22: None}[menor], i
    raise ErrorLlave("CBOR que WebAuthn no usa")


def _trozo(datos: bytes, i: int, largo: int) -> bytes:
    trozo = datos[i:i + largo]
    if len(trozo) != largo:
        raise ErrorLlave("CBOR cortado")
    return trozo


# ------------------------------------------------------------------ firmas
# Curva P-256 (FIPS 186-5), en coordenadas jacobianas: (x/z², y/z³), con z = 0 para el punto del infinito.
_P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
_N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
_B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
_G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
      0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5, 1)
_Punto = tuple[int, int, int]
_INFINITO: _Punto = (1, 1, 0)


def _doblar(p: _Punto) -> _Punto:
    x, y, z = p
    if not y or not z:
        return _INFINITO
    delta, gamma = z * z % _P, y * y % _P
    beta = x * gamma % _P
    alfa = 3 * (x - delta) * (x + delta) % _P
    x3 = (alfa * alfa - 8 * beta) % _P
    return x3, (alfa * (4 * beta - x3) - 8 * gamma * gamma) % _P, 2 * y * z % _P


def _sumar(p: _Punto, q: _Punto) -> _Punto:
    (x1, y1, z1), (x2, y2, z2) = p, q
    if not z1:
        return q
    if not z2:
        return p
    z1z1, z2z2 = z1 * z1 % _P, z2 * z2 % _P
    u1, s1 = x1 * z2z2 % _P, y1 * z2 * z2z2 % _P
    h, r = (x2 * z1z1 - u1) % _P, (y2 * z1 * z1z1 - s1) % _P
    if not h:
        return _INFINITO if r else _doblar(p)
    hh = h * h % _P
    hhh, v = h * hh % _P, u1 * hh % _P
    x3 = (r * r - hhh - 2 * v) % _P
    return x3, (r * (v - x3) - s1 * hhh) % _P, h * z1 * z2 % _P


def _en_la_curva(x: int, y: int) -> bool:
    return 0 <= x < _P and 0 <= y < _P and (y * y - (x * x * x - 3 * x + _B)) % _P == 0


def _leer_der(firma: bytes) -> tuple[int, int]:
    """Los dos números de una firma ECDSA. Solo admite la forma DER única: ni bytes de más ni ceros de relleno."""
    def entero(i: int) -> tuple[int, int]:
        if len(firma) < i + 3 or firma[i] != 2 or not 0 < firma[i + 1] <= 33:
            raise ErrorLlave("firma mal formada")
        crudo = _trozo(firma, i + 2, firma[i + 1])
        if crudo[0] & 0x80 or (len(crudo) > 1 and not crudo[0] and not crudo[1] & 0x80):
            raise ErrorLlave("firma mal formada")
        return int.from_bytes(crudo, "big"), i + 2 + len(crudo)

    if len(firma) < 8 or firma[0] != 0x30 or firma[1] != len(firma) - 2:
        raise ErrorLlave("firma mal formada")
    r, i = entero(2)
    s, i = entero(i)
    if i != len(firma):
        raise ErrorLlave("firma mal formada")
    return r, s


def firma_es256(x: int, y: int, mensaje: bytes, firma: bytes) -> bool:
    r, s = _leer_der(firma)
    if not (0 < r < _N and 0 < s < _N and _en_la_curva(x, y)):
        return False
    inverso = pow(s, -1, _N)
    u1 = int.from_bytes(hashlib.sha256(mensaje).digest(), "big") * inverso % _N
    u2 = r * inverso % _N
    publica = (x, y, 1)
    sumandos = (_INFINITO, _G, publica, _sumar(_G, publica))
    punto = _INFINITO
    for bit in range(255, -1, -1):  # u1·G + u2·Q en una sola pasada
        punto = _doblar(punto)
        cual = (u1 >> bit & 1) | (u2 >> bit & 1) << 1
        if cual:
            punto = _sumar(punto, sumandos[cual])
    if not punto[2]:
        return False
    return punto[0] * pow(punto[2], -2, _P) % _P % _N == r


_SHA256_DER = bytes.fromhex("3031300d060960864801650304020105000420")


def firma_rs256(n: int, e: int, mensaje: bytes, firma: bytes) -> bool:
    largo = (n.bit_length() + 7) // 8
    valor = int.from_bytes(firma, "big")
    if len(firma) != largo or valor >= n:
        return False
    # Se construye el bloque entero que tendría que salir y se compara: interpretarlo es lo que ha salido mal otras veces.
    fin = _SHA256_DER + hashlib.sha256(mensaje).digest()
    esperado = b"\x00\x01" + b"\xff" * (largo - len(fin) - 3) + b"\x00" + fin
    return hmac.compare_digest(pow(valor, e, n).to_bytes(largo, "big"), esperado)


def _publica(cose: Any) -> dict[str, Any]:
    """La clave pública de una llave nueva, comprobada y lista para guardarse como JSON."""
    if not isinstance(cose, dict):
        raise ErrorLlave("la llave no trae clave pública")
    tipo, algoritmo = cose.get(1), cose.get(3)
    if tipo == 2 and algoritmo == ES256 and cose.get(-1) == 1:
        x, y = cose.get(-2), cose.get(-3)
        if isinstance(x, bytes) and isinstance(y, bytes) and len(x) == len(y) == 32 \
                and _en_la_curva(int.from_bytes(x, "big"), int.from_bytes(y, "big")):
            return {"alg": ES256, "x": x.hex(), "y": y.hex()}
    if tipo == 3 and algoritmo == RS256:
        n, e = cose.get(-1), cose.get(-2)
        if isinstance(n, bytes) and isinstance(e, bytes) and 256 <= len(n) <= 512 and n[0] and n[-1] & 1 \
                and 2 < int.from_bytes(e, "big") < 2**32 and e[-1] & 1:
            return {"alg": RS256, "n": n.hex(), "e": e.hex()}
    raise ErrorLlave("clave pública que no se admite")


def comprobar_firma(publica: dict[str, Any], mensaje: bytes, firma: bytes) -> bool:
    if publica["alg"] == ES256:
        return firma_es256(int(publica["x"], 16), int(publica["y"], 16), mensaje, firma)
    if publica["alg"] == RS256:
        return firma_rs256(int(publica["n"], 16), int(publica["e"], 16), mensaje, firma)
    return False


# ------------------------------------------------- lo que manda el navegador
@dataclass(frozen=True)
class _Autenticador:
    contador: int
    ident: bytes | None = None
    cose: Any = None


def _leer_autenticador(datos: bytes, rp: str, con_llave: bool) -> _Autenticador:
    """Lo que dice el dispositivo: para qué web firma, si ha comprobado quién eres y, al crearla, la llave."""
    if len(datos) < 37:
        raise ErrorLlave("datos del dispositivo cortados")
    marcas, contador = datos[32], int.from_bytes(datos[33:37], "big")
    if not hmac.compare_digest(datos[:32], hashlib.sha256(rp.encode()).digest()):
        raise ErrorLlave("la llave es de otra web")
    if not marcas & _PRESENTE or not marcas & _VERIFICADO:
        raise ErrorLlave("el dispositivo no ha comprobado quién eres (cara, huella o PIN)")
    if marcas & _COPIADA and not marcas & _COPIABLE:
        raise ErrorLlave("marcas del dispositivo que no cuadran")
    ident = cose = None
    i = 37
    if bool(marcas & _CON_LLAVE) != con_llave:
        raise ErrorLlave("trae una llave cuando no toca, o no la trae")
    if con_llave:
        largo = int.from_bytes(_trozo(datos, 53, 2), "big")
        if not 16 <= largo <= 1023:
            raise ErrorLlave("identificador de llave de un tamaño raro")
        ident = _trozo(datos, 55, largo)
        cose, i = _cbor(datos, 55 + largo)
    if marcas & _CON_EXTENSIONES:
        _, i = _cbor(datos, i)
    if i != len(datos):
        raise ErrorLlave("sobran datos del dispositivo")
    return _Autenticador(contador, ident, cose)


class Llaves:
    def __init__(self, almacen: Almacen, secreto: Path) -> None:
        self.almacen = almacen
        self._fichero_secreto = secreto
        self._gastados: dict[str, float] = {}
        self._cerrojo = threading.Lock()

    # ---------------------------------------------------------------- retos
    def _firma_reto(self, para: str, cuerpo: bytes) -> bytes:
        secreto = leer_o_crear_secreto(self._fichero_secreto).encode()
        return hmac.new(secreto, f"reto:{para}:".encode() + cuerpo, hashlib.sha256).digest()[:16]

    def reto(self, para: str) -> str:
        cuerpo = int(time.time()).to_bytes(8, "big") + secrets.token_bytes(16)
        return b64(cuerpo + self._firma_reto(para, cuerpo))

    def _gastar_reto(self, reto: Any, para: str) -> None:
        crudo = desde_b64(reto, 100)
        ahora = time.time()
        if len(crudo) != 40 or not hmac.compare_digest(self._firma_reto(para, crudo[:24]), crudo[24:]):
            raise ErrorLlave("el reto no es de Timón")
        if not ahora - DURACION_RETO <= int.from_bytes(crudo[:8], "big") <= ahora + 5:
            raise ErrorLlave("el reto ha caducado")
        with self._cerrojo:
            self._gastados = {r: t for r, t in self._gastados.items() if t > ahora}
            if reto in self._gastados:
                raise ErrorLlave("el reto ya se ha usado")
            self._gastados[reto] = ahora + DURACION_RETO + 10

    def _comprobar_cliente(self, crudo: bytes, tipo: str, para: str, origen: str) -> None:
        datos = json.loads(crudo.decode("utf-8"))
        if not isinstance(datos, dict) or datos.get("type") != tipo:
            raise ErrorLlave("no es lo que se había pedido")
        if datos.get("origin") != origen or datos.get("crossOrigin"):
            raise ErrorLlave(f"viene de otra página: {str(datos.get('origin'))[:100]}")
        self._gastar_reto(datos.get("challenge"), para)

    # --------------------------------------------------------------- llaves
    def hay(self, rp: str | None = None) -> bool:
        """Si hay alguna llave para esa dirección (o para cualquiera)."""
        return bool(self.almacen.uno("SELECT 1 AS si FROM llaves WHERE rp = COALESCE(?, rp) LIMIT 1", (rp,)))

    def lista(self) -> list[dict[str, Any]]:
        return self.almacen.consulta("SELECT id, rp, nombre, creada, usada FROM llaves ORDER BY creada")

    def pedir_nueva(self, rp: str, para: str) -> dict[str, Any]:
        """Lo que necesita el navegador para crear una llave."""
        dueno = hashlib.sha256(b"timon:" + leer_o_crear_secreto(self._fichero_secreto).encode()).digest()[:16]
        return {
            "challenge": self.reto(para), "rp": {"id": rp, "name": "Timón"},
            "user": {"id": b64(dueno), "name": "timon", "displayName": "Timón"},
            "pubKeyCredParams": [{"type": "public-key", "alg": ES256}, {"type": "public-key", "alg": RS256}],
            "authenticatorSelection": {"residentKey": "required", "requireResidentKey": True, "userVerification": "required"},
            "excludeCredentials": [{"type": "public-key", "id": fila["id"]} for fila in self.lista() if fila["rp"] == rp],
            "attestation": "none", "timeout": DURACION_RETO * 1000,
        }

    def anadir(self, respuesta: dict[str, Any], nombre: str, rp: str, origen: str, para: str) -> None:
        try:
            self._comprobar_cliente(desde_b64(respuesta.get("cliente")), "webauthn.create", para, origen)
            atestacion, fin = _cbor(crudo := desde_b64(respuesta.get("atestacion"), 32768), 0)
            if fin != len(crudo) or not isinstance(atestacion, dict) or not isinstance(atestacion.get("authData"), bytes):
                raise ErrorLlave("respuesta del dispositivo mal formada")
            datos = _leer_autenticador(atestacion["authData"], rp, con_llave=True)
            publica = _publica(datos.cose)
        except (ValueError, TypeError, RecursionError) as error:
            raise ErrorLlave("respuesta del dispositivo mal formada") from error
        if len(self.lista()) >= MAX_LLAVES:
            raise ErrorLlave("ya hay demasiadas llaves")
        ident = b64(datos.ident or b"")
        if self.almacen.uno("SELECT 1 AS si FROM llaves WHERE id = ?", (ident,)):
            raise ErrorLlave("esa llave ya estaba")
        self.almacen.ejecutar(
            "INSERT INTO llaves (id, rp, publica, contador, nombre, creada) VALUES (?, ?, ?, ?, ?, ?)",
            (ident, rp, json.dumps(publica), datos.contador, nombre.strip()[:60] or "Llave de acceso", int(time.time())))

    def quitar(self, ident: str) -> str | None:
        """Quita una llave y devuelve su nombre. Sin ninguna, los códigos de recuperación ya no hacen falta."""
        fila = self.almacen.uno("SELECT nombre FROM llaves WHERE id = ?", (ident,))
        if not fila:
            return None
        self.almacen.ejecutar("DELETE FROM llaves WHERE id = ?", (ident,))
        if not self.hay():
            self.almacen.ejecutar("DELETE FROM codigos")
        return str(fila["nombre"])

    def quitar_todas(self) -> int:
        self.almacen.ejecutar("DELETE FROM codigos")
        return self.almacen.ejecutar("DELETE FROM llaves")

    # --------------------------------------------------------------- entrar
    def pedir_firma(self, rp: str, para: str) -> dict[str, Any]:
        """Lo que necesita el navegador para usar una llave. No dice cuáles hay: las busca él entre las suyas."""
        return {"challenge": self.reto(para), "rpId": rp, "userVerification": "required", "allowCredentials": [],
                "timeout": DURACION_RETO * 1000}

    def comprobar(self, respuesta: dict[str, Any], rp: str, origen: str, para: str) -> str:
        """El nombre de la llave si la firma es buena; si no, lanza ErrorLlave."""
        try:
            ident = b64(desde_b64(respuesta.get("id"), 1400))
            fila = self.almacen.uno("SELECT rp, publica, contador, nombre FROM llaves WHERE id = ?", (ident,))
            if not fila or fila["rp"] != rp:
                raise ErrorLlave("esa llave no está apuntada")
            cliente = desde_b64(respuesta.get("cliente"))
            crudo = desde_b64(respuesta.get("dispositivo"))
            self._comprobar_cliente(cliente, "webauthn.get", para, origen)
            datos = _leer_autenticador(crudo, rp, con_llave=False)
            firmado = crudo + hashlib.sha256(cliente).digest()
            if not comprobar_firma(json.loads(fila["publica"]), firmado, desde_b64(respuesta.get("firma"))):
                raise ErrorLlave("la firma no es buena")
        except (ValueError, TypeError, RecursionError) as error:
            raise ErrorLlave("respuesta del dispositivo mal formada") from error
        # Las llaves físicas cuentan sus usos; las que se copian entre equipos mandan siempre cero.
        usadas = self.almacen.ejecutar(
            "UPDATE llaves SET contador = ?, usada = ? WHERE id = ? AND (contador < ? OR (contador = 0 AND ? = 0))",
            (datos.contador, int(time.time()), ident, datos.contador, datos.contador))
        if not usadas:
            raise ErrorLlave("el contador de la llave va hacia atrás: puede haber una copia")
        return str(fila["nombre"])

    # -------------------------------------------------------------- códigos
    def _huella_codigo(self, codigo: str) -> str:
        limpio = re.sub(r"[^a-z0-9]", "", codigo.lower())
        secreto = leer_o_crear_secreto(self._fichero_secreto).encode()
        return hmac.new(secreto, f"codigo:{limpio}".encode(), hashlib.sha256).hexdigest()

    def codigos_nuevos(self) -> list[str]:
        """Diez códigos de un solo uso (unos 59 bits cada uno). Los de antes dejan de valer; solo se enseñan esta vez."""
        nuevos = ["-".join("".join(secrets.choice(_LETRAS_CODIGO) for _ in range(4)) for _ in range(3)) for _ in range(CODIGOS)]
        ahora = int(time.time())
        self.almacen.ejecutar("DELETE FROM codigos")
        for codigo in nuevos:
            self.almacen.ejecutar("INSERT INTO codigos (huella, creado) VALUES (?, ?)", (self._huella_codigo(codigo), ahora))
        return nuevos

    def codigos_que_quedan(self) -> int:
        fila = self.almacen.uno("SELECT COUNT(*) AS n FROM codigos")
        return int(fila["n"]) if fila else 0

    def gastar_codigo(self, codigo: Any) -> bool:
        if not isinstance(codigo, str) or not 0 < len(codigo) <= 40:
            return False
        return self.almacen.ejecutar("DELETE FROM codigos WHERE huella = ?", (self._huella_codigo(codigo),)) == 1

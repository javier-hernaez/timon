"""Datos de mentira que usan varias pruebas."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from typing import Any

from timon import llaves


def contenedor(nombre: str, proyecto: str | None, **extra: object) -> dict:
    base = {"id": "c1", "nombre": nombre, "proyecto": proyecto, "servicio": "app", "una_vez": False, "perdido": False,
            "estado": "running", "salud": None, "codigo_salida": 0, "oom": False, "terminado": None,
            "iniciado": time.time() - 9999, "reinicios": 0, "politica": "unless-stopped",
            "carpeta": f"/proyectos/{proyecto}/deploy" if proyecto else None, "ficheros_compose": [],
            "puertos": [{"ip": "127.0.0.1", "publico": 8010, "privado": 8000, "protocolo": "tcp"}], "revision": None,
            "imagen_id": "aaa", "imagen": "img", "watchtower": False}
    base.update(extra)
    return base


def unidad(nombre: str, **extra: object) -> dict:
    base = {"nombre": nombre, "usuario": True, "descripcion": "", "cargada": True, "activo": "active", "resultado": "success",
            "habilitada": "enabled", "tipo": "simple", "desde": time.time() - 9999, "codigo": 0, "fichero": None,
            "carpeta": None, "programada": None}
    base.update(extra)
    return base


# ------------------------------------------------------ un móvil de mentira
def _cbor(valor: Any) -> bytes:
    def cabeza(mayor: int, n: int) -> bytes:
        if n < 24:
            return bytes([mayor << 5 | n])
        largo = next(x for x in (1, 2, 4, 8) if n < 1 << 8 * x)
        return bytes([mayor << 5 | 24 + (1, 2, 4, 8).index(largo)]) + n.to_bytes(largo, "big")

    if isinstance(valor, bool):
        return bytes([0xf5 if valor else 0xf4])
    if isinstance(valor, int):
        return cabeza(0, valor) if valor >= 0 else cabeza(1, -1 - valor)
    if isinstance(valor, bytes):
        return cabeza(2, len(valor)) + valor
    if isinstance(valor, str):
        return cabeza(3, len(valor.encode())) + valor.encode()
    return cabeza(5, len(valor)) + b"".join(_cbor(k) + _cbor(v) for k, v in valor.items())


def _por(numero: int, punto: tuple[int, int, int]) -> tuple[int, int]:
    """Número por punto en P-256, con las mismas sumas que usa Timón para comprobar."""
    total = llaves._INFINITO
    for bit in bin(numero)[2:]:
        total = llaves._doblar(total)
        if bit == "1":
            total = llaves._sumar(total, punto)
    x, y, z = total
    return x * pow(z, -2, llaves._P) % llaves._P, y * pow(z, -3, llaves._P) % llaves._P


def _primo(bits: int) -> int:
    while True:
        n = secrets.randbits(bits) | 3 << bits - 2 | 1
        if n % 65537 != 1 and all(n % p for p in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)) \
                and all(pow(a, n - 1, n) == 1 for a in (2, 3, 5)):
            return n


def _der(r: int, s: int) -> bytes:
    def entero(n: int) -> bytes:
        crudo = n.to_bytes(n.bit_length() // 8 + 1, "big")
        return bytes([2, len(crudo)]) + crudo

    cuerpo = entero(r) + entero(s)
    return bytes([0x30, len(cuerpo)]) + cuerpo


class Dispositivo:
    """Crea una llave de acceso y firma con ella como lo haría un móvil, y también como lo intentaría un atacante."""

    def __init__(self, rp: str, origen: str, rsa: bool = False) -> None:
        self.rp, self.origen, self.usos = rp, origen, 0
        self.ident = secrets.token_bytes(20)
        self.rsa = rsa
        if rsa:
            p, q = _primo(1024), _primo(1024)
            self.n, self.d = p * q, pow(65537, -1, (p - 1) * (q - 1))
            self.cose = {1: 3, 3: -257, -1: self.n.to_bytes(256, "big"), -2: b"\x01\x00\x01"}
        else:
            self.d = secrets.randbelow(llaves._N - 1) + 1
            x, y = _por(self.d, llaves._G)
            self.cose = {1: 2, 3: -7, -1: 1, -2: x.to_bytes(32, "big"), -3: y.to_bytes(32, "big")}

    def _cliente(self, tipo: str, reto: str, **cambios: Any) -> bytes:
        return json.dumps({"type": tipo, "challenge": reto, "origin": self.origen, "crossOrigin": False, **cambios}).encode()

    def _datos(self, marcas: int, contador: int, rp: str | None = None) -> bytes:
        return hashlib.sha256((rp or self.rp).encode()).digest() + bytes([marcas]) + contador.to_bytes(4, "big")

    def crear(self, reto: str, *, marcas: int = 0x45, rp: str | None = None, cose: dict | None = None, **cliente: Any) -> dict[str, str]:
        llave = bytes(16) + len(self.ident).to_bytes(2, "big") + self.ident + _cbor(cose or self.cose)
        atestacion = _cbor({"fmt": "none", "attStmt": {}, "authData": self._datos(marcas, 0, rp) + llave})
        return {"cliente": llaves.b64(self._cliente("webauthn.create", reto, **cliente)), "atestacion": llaves.b64(atestacion)}

    def firmar(self, reto: str, *, marcas: int = 0x05, rp: str | None = None, contador: int | None = None, **cliente: Any) -> dict[str, str]:
        self.usos += 1
        datos = self._datos(marcas, self.usos if contador is None else contador, rp)
        crudo = self._cliente("webauthn.get", reto, **cliente)
        firma = self._firma(datos + hashlib.sha256(crudo).digest())
        return {"id": llaves.b64(self.ident), "cliente": llaves.b64(crudo), "dispositivo": llaves.b64(datos), "firma": llaves.b64(firma)}

    def _firma(self, mensaje: bytes) -> bytes:
        resumen = hashlib.sha256(mensaje).digest()
        if self.rsa:
            bloque = b"\x00\x01" + b"\xff" * 202 + b"\x00" + llaves._SHA256_DER + resumen
            return pow(int.from_bytes(bloque, "big"), self.d, self.n).to_bytes(256, "big")
        k = secrets.randbelow(llaves._N - 1) + 1
        r = _por(k, llaves._G)[0] % llaves._N
        return _der(r, pow(k, -1, llaves._N) * (int.from_bytes(resumen, "big") + r * self.d) % llaves._N)


def octetos(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))

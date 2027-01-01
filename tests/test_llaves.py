"""Pruebas de las llaves de acceso: las firmas, lo que no se debe aceptar y cómo cambia la entrada al poner una."""

from __future__ import annotations

import hashlib
import json
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests import test_web
from tests.apoyo import Dispositivo, octetos
from timon import llaves
from timon.almacen import Almacen
from timon.llaves import ErrorLlave, Llaves
from timon.web.api.sesion import COOKIE_PUERTA

RP, ORIGEN = "timon.ejemplo.com", "https://timon.ejemplo.com"

# De los vectores de Wycheproof (ecdsa_secp256r1_sha256): una buena y las trampas clásicas con r y s.
_X = int("04aaec73635726f213fb8a9e64da3b8632e41495a944d0045b522eba7240fad5", 16)
_Y = int("87d9315798aaa3a5ba01775787ced05eaaf7b4e09fc81d6d1aa546e8365d525d", 16)


class Firmas(unittest.TestCase):
    def test_es256(self) -> None:
        movil = Dispositivo(RP, ORIGEN)
        x, y = (int.from_bytes(movil.cose[c], "big") for c in (-2, -3))
        firma = movil._firma(b"hola")
        self.assertTrue(llaves.firma_es256(x, y, b"hola", firma))
        self.assertFalse(llaves.firma_es256(x, y, b"hola.", firma))
        self.assertFalse(llaves.firma_es256(_X, _Y, b"hola", firma))
        self.assertFalse(llaves.firma_es256(x, (y + 1) % llaves._P, b"hola", firma))  # fuera de la curva

    def test_es256_no_acepta_firmas_en_blanco(self) -> None:
        n = llaves._N
        from tests.apoyo import _der

        for r, s in ((0, 0), (0, 1), (1, 0), (n, 1), (1, n), (n, n), (1, 1), (n + 1, 1), (llaves._P, 1)):
            self.assertFalse(llaves.firma_es256(_X, _Y, b"lo que sea", _der(r, s)), (r, s))

    def test_la_firma_tiene_una_sola_forma(self) -> None:
        movil = Dispositivo(RP, ORIGEN)
        buena = movil._firma(b"hola")
        llaves._leer_der(buena)
        for mala in (b"", buena[:-1], buena + b"\0", b"\x31" + buena[1:], bytes([0x30, 6, 2, 1, 0x80, 2, 1, 1]),
                     bytes([0x30, 7, 2, 2, 0, 1, 2, 1, 1]), bytes([0x30, 5, 2, 0, 2, 1, 1]), b"\x30\x80" + buena[2:]):
            with self.assertRaises(ErrorLlave, msg=mala.hex()):
                llaves._leer_der(mala)

    def test_rs256(self) -> None:
        equipo = Dispositivo(RP, ORIGEN, rsa=True)
        firma = equipo._firma(b"hola")
        self.assertTrue(llaves.firma_rs256(equipo.n, 65537, b"hola", firma))
        self.assertFalse(llaves.firma_rs256(equipo.n, 65537, b"otra cosa", firma))
        self.assertFalse(llaves.firma_rs256(equipo.n, 65537, b"hola", firma[1:]))
        # Relleno corto y basura detrás: con exponente 3 bastaba para falsificar firmas en quien «interpretaba» el bloque.
        bloque = b"\x00\x01\xff\xff\xff\xff\xff\xff\xff\xff\x00" + llaves._SHA256_DER + hashlib.sha256(b"hola").digest()
        trampa = pow(int.from_bytes(bloque.ljust(256, b"\0"), "big"), equipo.d, equipo.n).to_bytes(256, "big")
        self.assertFalse(llaves.firma_rs256(equipo.n, 65537, b"hola", trampa))

    def test_cbor_raro_no_rompe_nada(self) -> None:
        for malo in (b"", b"\x18", b"\x5f\x41\x00\xff", b"\x9b" + b"\xff" * 8, b"\x81" * 40 + b"\x00", b"\xa2\x01\x01\x01\x02", b"\xa1\x80\x01",
                     b"\xfb" + b"\0" * 8, b"\x5a\xff\xff\xff\xff\x00", b"\x62\xc3\x28"):
            with self.assertRaises((ErrorLlave, UnicodeDecodeError), msg=malo.hex()):
                llaves._cbor(malo, 0)


class Ceremonias(unittest.TestCase):
    def setUp(self) -> None:
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.almacen = Almacen(":memory:")
        self.addCleanup(self.almacen.cerrar)
        self.llaves = Llaves(self.almacen, Path(carpeta.name) / "secreto")

    def alta(self, movil: Dispositivo, **cambios: object) -> None:
        self.llaves.anadir(movil.crear(self.llaves.reto("crear"), **cambios), "Móvil", RP, ORIGEN, "crear")

    def entrar(self, movil: Dispositivo, para: str = "entrar", **cambios: object) -> str:
        return self.llaves.comprobar(movil.firmar(self.llaves.reto("entrar"), **cambios), RP, ORIGEN, para)

    def test_ida_y_vuelta(self) -> None:
        for rsa in (False, True):
            movil = Dispositivo(RP, ORIGEN, rsa=rsa)
            self.alta(movil)
            self.assertEqual(self.entrar(movil), "Móvil")
        self.assertTrue(self.llaves.hay(RP) and self.llaves.hay())
        self.assertFalse(self.llaves.hay("otra.ejemplo.com"))

    def test_al_crear_no_vale_cualquier_cosa(self) -> None:
        casos = {
            "otra página": {"origin": "https://timon.ejemplo.com.malo.example"},
            "dentro de otra": {"crossOrigin": True},
            "otra operación": {"type": "webauthn.get"},
            "otra web": {"rp": "malo.example"},
            "sin comprobar quién eres": {"marcas": 0x41},
            "sin tocar": {"marcas": 0x44},
            "copiada pero no copiable": {"marcas": 0x55},
            "clave rara": {"cose": {1: 1, 3: -8, -1: 6, -2: b"\x01" * 32}},
            "punto fuera de la curva": {"cose": {1: 2, 3: -7, -1: 1, -2: b"\x01" * 32, -3: b"\x02" * 32}},
            "RSA corta": {"cose": {1: 3, 3: -257, -1: b"\xff" * 128, -2: b"\x01\x00\x01"}},
            "RSA con exponente 1": {"cose": {1: 3, 3: -257, -1: b"\xff" * 256, -2: b"\x01"}},
        }
        for nombre, cambios in casos.items():
            with self.subTest(nombre), self.assertRaises(ErrorLlave):
                self.alta(Dispositivo(RP, ORIGEN), **cambios)
        self.assertFalse(self.llaves.hay())

    def test_al_entrar_no_vale_cualquier_cosa(self) -> None:
        movil = Dispositivo(RP, ORIGEN)
        self.alta(movil)
        for nombre, cambios in {
            "otra página": {"origin": "https://bajamar.ejemplo.com"},
            "con http": {"origin": "http://timon.ejemplo.com"},
            "dentro de otra": {"crossOrigin": True},
            "otra operación": {"type": "webauthn.create"},
            "otra web": {"rp": "ejemplo.com"},
            "sin comprobar quién eres": {"marcas": 0x01},
        }.items():
            with self.subTest(nombre), self.assertRaises(ErrorLlave):
                self.entrar(movil, **cambios)
        with self.assertRaises(ErrorLlave):
            self.entrar(movil, para="confirmar:x")  # un reto para entrar no sirve para otra cosa
        with self.assertRaises(ErrorLlave):
            self.entrar(Dispositivo(RP, ORIGEN))  # una llave que nadie ha apuntado
        ajena = Dispositivo(RP, ORIGEN)
        ajena.ident = movil.ident
        with self.assertRaises(ErrorLlave):
            self.entrar(ajena)  # dice ser la buena, pero firma con otra

    def test_un_reto_vale_una_vez_y_tres_minutos(self) -> None:
        movil = Dispositivo(RP, ORIGEN)
        self.alta(movil)
        reto = self.llaves.reto("entrar")
        self.llaves.comprobar(movil.firmar(reto), RP, ORIGEN, "entrar")
        with self.assertRaisesRegex(ErrorLlave, "ya se ha usado"):
            self.llaves.comprobar(movil.firmar(reto), RP, ORIGEN, "entrar")
        viejo = self.llaves.reto("entrar")
        with mock.patch("timon.llaves.time.time", return_value=time.time() + 200), self.assertRaisesRegex(ErrorLlave, "caducado"):
            self.llaves.comprobar(movil.firmar(viejo), RP, ORIGEN, "entrar")
        inventado = llaves.b64(int(time.time()).to_bytes(8, "big") + b"\0" * 32)
        with self.assertRaisesRegex(ErrorLlave, "no es de Timón"):
            self.llaves.comprobar(movil.firmar(inventado), RP, ORIGEN, "entrar")

    def test_una_llave_copiada_se_nota_en_el_contador(self) -> None:
        movil = Dispositivo(RP, ORIGEN)
        self.alta(movil)
        self.entrar(movil, contador=7)
        for repetido in (7, 3, 0):
            with self.assertRaisesRegex(ErrorLlave, "contador"):
                self.entrar(movil, contador=repetido)
        self.entrar(movil, contador=8)
        sincronizada = Dispositivo(RP, ORIGEN)  # las que se copian entre equipos mandan siempre cero
        self.alta(sincronizada)
        for _ in range(2):
            self.entrar(sincronizada, contador=0)

    def test_respuestas_mal_formadas(self) -> None:
        movil = Dispositivo(RP, ORIGEN)
        self.alta(movil)
        buena = movil.firmar(self.llaves.reto("entrar"))
        for campo, valor in (("id", None), ("id", "¡"), ("cliente", "e30"), ("cliente", llaves.b64(b"\xff\xfe")), ("dispositivo", "AAAA"),
                             ("firma", ""), ("firma", 7), ("cliente", "A" * 9000), ("dispositivo", llaves.b64(octetos(buena["dispositivo"]) + b"x"))):
            with self.subTest(campo=campo, valor=str(valor)[:20]), self.assertRaises(ErrorLlave):
                self.llaves.comprobar({**buena, campo: valor}, RP, ORIGEN, "entrar")
        for atestacion in ("", llaves.b64(b"\xa0"), llaves.b64(b"\x81" * 200), llaves.b64(b"\xa1\x68authData\x41\x00")):
            with self.assertRaises(ErrorLlave):
                self.llaves.anadir({**movil.crear(self.llaves.reto("crear")), "atestacion": atestacion}, "x", RP, ORIGEN, "crear")

    def test_codigos_de_un_solo_uso(self) -> None:
        self.alta(Dispositivo(RP, ORIGEN))
        codigos = self.llaves.codigos_nuevos()
        self.assertEqual((len(set(codigos)), self.llaves.codigos_que_quedan()), (10, 10))
        self.assertTrue(self.llaves.gastar_codigo(f" {codigos[0].upper().replace('-', ' ')} "))  # copiado a mano también vale
        for malo in (codigos[0], "", None, 5, "aaaa-aaaa-aaaa", "x" * 500):
            self.assertFalse(self.llaves.gastar_codigo(malo))
        self.assertNotIn(codigos[1], json.dumps(self.almacen.consulta("SELECT * FROM codigos")))
        self.llaves.codigos_nuevos()
        self.assertFalse(self.llaves.gastar_codigo(codigos[1]))
        self.llaves.quitar(self.llaves.lista()[0]["id"])
        self.assertEqual(self.llaves.codigos_que_quedan(), 0)


class Entrada(test_web.Web):
    """La API con una llave puesta. Se pide como llega por el túnel: con https y con la IP de quien entra."""

    FUERA = {"Host": RP, "X-Forwarded-Proto": "https", "CF-Connecting-IP": "198.51.100.7", "CF-IPCountry": "ES", "Origin": ORIGEN}

    def setUp(self) -> None:
        api = self.http.RequestHandlerClass.api
        self.http.nombres.add(RP)
        self.api = api
        for tabla in ("intentos", "llaves", "codigos", "sesiones"):
            self.timon.almacen.ejecutar(f"DELETE FROM {tabla}")

    def fuera(self, metodo: str, ruta: str, cuerpo: object = None, cookie: str | None = None, **cabeceras: str) -> tuple[int, dict, dict]:
        estado, recibidas, datos = self.pedir(metodo, ruta, cuerpo, cookie, {**self.FUERA, **{k.replace("_", "-"): v for k, v in cabeceras.items()}})
        return estado, recibidas, json.loads(datos or b"{}")

    @staticmethod
    def galleta(cabeceras: dict[str, str], nombre: str = "__Host-timon") -> str:
        return next(c.split(";")[0] for c in cabeceras["set-cookie"].split("\n") if c.startswith(f"{nombre}="))

    def con_llave(self) -> tuple[Dispositivo, str, list[str]]:
        estado, cabeceras, _ = self.fuera("POST", "/api/entrar", {"clave": "clave-de-prueba"})
        self.assertEqual(estado, 200)
        cookie = self.galleta(cabeceras)
        movil = Dispositivo(RP, ORIGEN)
        estado, _, reto = self.fuera("POST", "/api/llaves/reto", cookie=cookie)
        self.assertEqual((estado, reto["rp"]["id"], reto["authenticatorSelection"]["userVerification"]), (200, RP, "required"))
        estado, _, datos = self.fuera("POST", "/api/llaves", {"nombre": "Móvil", **movil.crear(reto["challenge"])}, cookie)
        self.assertEqual((estado, len(datos["codigos"])), (201, 10))
        return movil, cookie, datos["codigos"]

    def test_con_una_llave_la_contrasena_sola_no_abre(self) -> None:
        self.assertFalse(self.fuera("GET", "/api/sesion")[2]["pide_llave"])
        movil, _, codigos = self.con_llave()
        self.assertTrue(self.fuera("GET", "/api/sesion")[2]["pide_llave"])
        buena, mala = ({"clave": c} for c in ("clave-de-prueba", "otra"))
        respuestas = [self.fuera("POST", "/api/entrar", datos)[::2] for datos in (buena, mala, {**buena, "codigo": "aaaa-aaaa-aaaa"})]
        # A quien la está adivinando no se le dice que la contraseña era buena.
        self.assertEqual({r[0] for r in respuestas}, {401})
        self.assertEqual(len({r[1]["error"] for r in respuestas}), 1)
        self.assertEqual(self.fuera("POST", "/api/entrar", {**buena, "codigo": codigos[0]})[0], 200)
        self.assertEqual(self.fuera("POST", "/api/entrar", {**buena, "codigo": codigos[0]})[0], 401)
        # En el propio equipo sí vale: es la salida si se pierde todo lo demás.
        self.assertFalse(json.loads(self.pedir("GET", "/api/sesion")[2])["pide_llave"])
        self.assertEqual(self.pedir("POST", "/api/entrar", buena)[0], 200)
        estado, _, reto = self.fuera("POST", "/api/llave/reto")
        self.assertEqual((estado, reto["allowCredentials"], reto["rpId"]), (200, [], RP))
        estado, cabeceras, _ = self.fuera("POST", "/api/llave/entrar", movil.firmar(reto["challenge"]))
        self.assertEqual(estado, 200)
        self.assertEqual(self.fuera("GET", "/api/estado", cookie=self.galleta(cabeceras))[0], 200)
        self.assertEqual(self.fuera("POST", "/api/llave/entrar", movil.firmar(reto["challenge"]))[0], 401)

    def test_la_primera_llave_cierra_las_demas_sesiones(self) -> None:
        otra = self.galleta(self.fuera("POST", "/api/entrar", {"clave": "clave-de-prueba"})[1])
        _, esta, _ = self.con_llave()
        self.assertEqual([self.fuera("GET", "/api/estado", cookie=c)[0] for c in (otra, esta)], [401, 200])

    def test_cambiar_las_llaves_pide_confirmar(self) -> None:
        movil, cookie, codigos = self.con_llave()
        self.timon.almacen.ejecutar("UPDATE sesiones SET confirmada = 0")
        ident = self.fuera("GET", "/api/llaves", cookie=cookie)[2]["llaves"][0]["id"]
        for metodo, ruta in (("POST", "/api/llaves/reto"), ("POST", "/api/llaves"), ("POST", "/api/llaves/codigos"), ("DELETE", f"/api/llaves/{ident}")):
            estado, _, datos = self.fuera(metodo, ruta, {} if metodo == "POST" else None, cookie)
            self.assertEqual((estado, datos.get("confirmar")), (403, True), ruta)
        self.assertEqual(self.fuera("POST", "/api/confirmar", {"clave": "clave-de-prueba"}, cookie)[0], 403)
        # El reto que se pide para entrar no sirve para confirmar, ni el de otra sesión.
        reto = self.fuera("POST", "/api/llave/reto")[2]["challenge"]
        self.assertEqual(self.fuera("POST", "/api/confirmar", movil.firmar(reto), cookie)[0], 403)
        reto = self.fuera("POST", "/api/confirmar/reto", cookie=cookie)[2]["challenge"]
        self.assertEqual(self.fuera("POST", "/api/confirmar", movil.firmar(reto), cookie)[0], 200)
        self.assertEqual(len(self.fuera("POST", "/api/llaves/codigos", cookie=cookie)[2]["codigos"]), 10)
        self.assertEqual(self.fuera("DELETE", f"/api/llaves/{ident}", cookie=cookie)[0], 200)
        self.assertEqual(self.fuera("DELETE", f"/api/llaves/{ident}", cookie=cookie)[0], 404)
        self.assertEqual(self.fuera("POST", "/api/entrar", {"clave": "clave-de-prueba", "codigo": codigos[1]})[0], 200)

    def test_sin_sesion_no_se_toca_ninguna_llave(self) -> None:
        for metodo, ruta in (("GET", "/api/llaves"), ("POST", "/api/llaves/reto"), ("POST", "/api/llaves"), ("POST", "/api/llaves/codigos"),
                             ("DELETE", "/api/llaves/" + "a" * 27), ("POST", "/api/confirmar"), ("POST", "/api/confirmar/reto")):
            self.assertEqual(self.fuera(metodo, ruta)[0], 401, ruta)

    def test_por_https_las_cookies_son_solo_de_esta_web(self) -> None:
        cabeceras = self.fuera("POST", "/api/entrar", {"clave": "clave-de-prueba"})[1]
        for cookie in cabeceras["set-cookie"].split("\n"):
            if cookie.startswith(f"{COOKIE_PUERTA}="):
                continue  # la lee la puerta que hay delante de todas las webs, y no abre ninguna
            self.assertTrue(cookie.startswith("__Host-") and "; Secure" in cookie and "; Path=/" in cookie and "Domain" not in cookie, cookie)
        # La que podría poner otra web del mismo dominio no cuenta.
        valor = self.galleta(cabeceras).split("=", 1)[1]
        self.assertEqual(self.fuera("GET", "/api/estado", cookie=f"timon={valor}")[0], 401)
        self.assertEqual(self.fuera("GET", "/api/estado", cookie=f"__Host-timon={valor}")[0], 200)

    def test_una_cookie_robada_no_vale_en_otro_pais(self) -> None:
        cookie = self.galleta(self.fuera("POST", "/api/entrar", {"clave": "clave-de-prueba"})[1])
        self.assertEqual(self.fuera("GET", "/api/estado", cookie=cookie)[0], 200)
        self.assertEqual(self.fuera("GET", "/api/estado", cookie=cookie, CF_IPCountry="US")[0], 401)
        sesion = self.fuera("GET", "/api/sesion", cookie=cookie, CF_IPCountry="US")[2]
        self.assertEqual((sesion["autenticado"], sesion["otro_pais"]), (False, True))
        # Si es él, entra otra vez y ya vale en los dos sitios.
        nueva = self.galleta(self.fuera("POST", "/api/entrar", {"clave": "clave-de-prueba"}, cookie, CF_IPCountry="US")[1])
        self.assertEqual([self.fuera("GET", "/api/estado", cookie=nueva, CF_IPCountry=p)[0] for p in ("US", "ES", "NL")], [200, 200, 401])
        self.assertEqual(self.fuera("GET", "/api/estado", cookie=cookie)[0], 401)

    def test_al_salir_dejan_de_llegar_datos(self) -> None:
        cookie = self.galleta(self.fuera("POST", "/api/entrar", {"clave": "clave-de-prueba"})[1])
        cabeceras = "".join(f"{k}: {v}\r\n" for k, v in {**self.FUERA, "Cookie": cookie}.items())
        with socket.create_connection(("127.0.0.1", self.puerto), timeout=5) as conexion:
            conexion.sendall(f"GET /api/eventos HTTP/1.1\r\n{cabeceras}\r\n".encode())
            recibido = b""
            while b"event: hola" not in recibido:
                recibido += conexion.recv(4096)
            estado, vuelta, _ = self.fuera("POST", "/api/salir", cookie=cookie)
            self.assertEqual((estado, vuelta["clear-site-data"]), (200, '"cache"'))
            while conexion.recv(4096):  # el servidor cierra sin esperar al siguiente latido
                pass

    def test_avisa_mientras_no_haya_ninguna_llave(self) -> None:
        def avisos() -> set[str]:
            self.timon.recomponer()
            return {a["id"] for a in self.timon.estado.publico["atencion"]}

        with mock.patch.object(self.timon.config, "dominios", [RP]):
            self.assertIn("timon:llave", avisos())
            self.con_llave()
            self.assertNotIn("timon:llave", avisos())
            self.timon.almacen.ejecutar("DELETE FROM llaves")
        self.assertNotIn("timon:llave", avisos())  # si no sale a internet, no hace falta


# Las pruebas de Web ya se ejecutan en su módulo.
for nombre in [n for n in dir(test_web.Web) if n.startswith("test_")]:
    if nombre not in Entrada.__dict__:
        setattr(Entrada, nombre, None)


if __name__ == "__main__":
    unittest.main()

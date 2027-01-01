"""Pruebas del acceso único: la contraseña de Centinela, los pases a las demás apps, el freno a los
intentos y las sesiones; y de cómo se elige el icono de cada app.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.server
import json
import os
import re
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests import test_web

SVG_FICHA = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#2f5bd3"/><path d="M5 17h5"/></svg>'
SVG_SUELTO = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><circle cx="16" cy="16" r="15" fill="#ffc21a"/></svg>'


def png(lado: int, transparente: bool = False) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">IIBBBBB", lado, lado, 8, 6 if transparente else 2, 0, 0, 0) + b"\0" * 40


def clave_de_centinela(clave: str) -> str:
    """Una clave guardada como la guarda Centinela: scrypt con la sal y el resumen en hexadecimal."""
    sal = b"0123456789abcdef"
    return f"scrypt$16384$8$1${sal.hex()}${hashlib.scrypt(clave.encode(), salt=sal, n=16384, r=8, p=1, dklen=32).hex()}\n"


def abrir_pase(pase: str, secreto: str) -> dict:
    """Lo mismo que hace una app al recibir un pase: comprueba la firma y devuelve lo que dice."""
    cabecera, cuerpo, firma = pase.split(".")
    esperada = hmac.new(secreto.encode(), f"{cabecera}.{cuerpo}".encode(), hashlib.sha256).digest()
    if base64.urlsafe_b64decode(firma + "=" * (-len(firma) % 4)) != esperada:
        raise AssertionError("firma mala")
    return json.loads(base64.urlsafe_b64decode(cuerpo + "=" * (-len(cuerpo) % 4)))


class Acceso(test_web.Web):
    """Hereda el servidor de demostración de Web, sin repetir sus pruebas."""

    def setUp(self) -> None:
        self.timon.almacen.ejecutar("DELETE FROM intentos")

    def con_centinela(self, clave: str = "la-de-centinela") -> Path:
        fichero = Path(self.tmp.name) / "centinela" / "clave"
        fichero.parent.mkdir(exist_ok=True)
        fichero.write_text(clave_de_centinela(clave))
        fichero.chmod(0o600)
        parche = mock.patch.object(self.http.RequestHandlerClass.api.cerradura, "de_centinela", fichero)
        parche.start()
        self.addCleanup(parche.stop)
        return fichero

    def con_pase(self, app: str = "tienda", ruta: str = "/api/entrar/timon") -> str:
        from timon import pases

        secreto = pases.crear_secreto(app)
        self.addCleanup(pases.fichero(app).unlink, missing_ok=True)
        datos = next(a for a in self.timon.apps if a["id"] == app)
        parche = mock.patch.dict(datos, {"pase": ruta})
        parche.start()
        self.addCleanup(parche.stop)
        return secreto

    # ------------------------------------------------------- contraseña
    def test_se_entra_con_la_contrasena_de_centinela(self) -> None:
        cookie_vieja = self.entrar()
        self.con_centinela()
        sesion = json.loads(self.pedir("GET", "/api/sesion")[2])
        self.assertTrue(sesion["clave_de_centinela"] and sesion["tiene_clave"])
        # La propia deja de valer, y también lo que se abrió con ella.
        self.assertEqual(self.pedir("POST", "/api/entrar", {"clave": "clave-de-prueba"})[0], 401)
        self.assertEqual(self.pedir("GET", "/api/estado", cookie=cookie_vieja)[0], 401)
        estado, cabeceras, _ = self.pedir("POST", "/api/entrar", {"clave": "la-de-centinela"})
        self.assertEqual(estado, 200)
        self.assertEqual(self.pedir("GET", "/api/estado", cookie=cabeceras["set-cookie"].split(";")[0])[0], 200)

    def test_cambiar_la_contrasena_en_centinela_cierra_las_sesiones(self) -> None:
        fichero = self.con_centinela()
        cookie = self.pedir("POST", "/api/entrar", {"clave": "la-de-centinela"})[1]["set-cookie"].split(";")[0]
        self.assertEqual(self.pedir("GET", "/api/estado", cookie=cookie)[0], 200)
        fichero.write_text(clave_de_centinela("otra-distinta"))
        self.assertEqual(self.pedir("GET", "/api/estado", cookie=cookie)[0], 401)
        self.assertEqual(self.pedir("POST", "/api/entrar", {"clave": "la-de-centinela"})[0], 401)

    def test_con_clave_propia_valen_las_dos(self) -> None:
        fichero = self.con_centinela()
        parche = mock.patch.object(self.http.RequestHandlerClass.api.cerradura, "ambas", True)
        parche.start()
        self.addCleanup(parche.stop)
        sesion = json.loads(self.pedir("GET", "/api/sesion")[2])
        self.assertTrue(sesion["valen_dos_claves"] and not sesion["clave_de_centinela"])
        cookies = []
        for clave in ("la-de-centinela", "clave-de-prueba"):
            estado, cabeceras, _ = self.pedir("POST", "/api/entrar", {"clave": clave})
            self.assertEqual(estado, 200)
            cookies.append(cabeceras["set-cookie"].split(";")[0])
        self.assertEqual(self.pedir("POST", "/api/entrar", {"clave": "ninguna-de-las-dos"})[0], 401)
        # Entrar con la propia no borra el aviso de que la de Centinela es débil.
        avisos = [a["id"] for a in json.loads(self.pedir("GET", "/api/estado", cookie=cookies[1])[2])["atencion"]]
        self.assertIn("timon:clave", avisos)
        # Cambiar cualquiera cierra lo abierto, y la otra sigue valiendo.
        fichero.write_text(clave_de_centinela("otra-distinta"))
        for cookie in cookies:
            self.assertEqual(self.pedir("GET", "/api/estado", cookie=cookie)[0], 401)
        self.assertEqual(self.pedir("POST", "/api/entrar", {"clave": "la-de-centinela"})[0], 401)
        self.assertEqual(self.pedir("POST", "/api/entrar", {"clave": "clave-de-prueba"})[0], 200)

    def test_si_falta_el_fichero_de_centinela_vale_la_propia(self) -> None:
        self.con_centinela().unlink()
        self.assertFalse(json.loads(self.pedir("GET", "/api/sesion")[2])["clave_de_centinela"])
        self.assertEqual(self.pedir("POST", "/api/entrar", {"clave": "clave-de-prueba"})[0], 200)

    def test_la_contrasena_de_centinela_no_se_cambia_desde_timon(self) -> None:
        self.con_centinela()
        cookie = self.pedir("POST", "/api/entrar", {"clave": "la-de-centinela"})[1]["set-cookie"].split(";")[0]
        estado, _, cuerpo = self.pedir("POST", "/api/clave", {"actual": "la-de-centinela", "nueva": "Una-muy-larga-y-rara-48"}, cookie=cookie)
        self.assertEqual(estado, 409)
        self.assertIn("centinela clave", json.loads(cuerpo)["error"])

    def test_avisa_si_la_contrasena_que_lo_abre_todo_es_debil(self) -> None:
        fichero = self.con_centinela()

        def avisos(clave: str) -> list[str]:
            fichero.write_text(clave_de_centinela(clave))
            cookie = self.pedir("POST", "/api/entrar", {"clave": clave})[1]["set-cookie"].split(";")[0]
            return [a["id"] for a in json.loads(self.pedir("GET", "/api/estado", cookie=cookie)[2])["atencion"]]

        self.assertIn("timon:clave", avisos("corta-y-vale"))  # Centinela la admite, así que se entra
        self.assertNotIn("timon:clave", avisos("Una-muy-larga-y-rara-48"))

    def test_claves_guardadas_raras_no_abren(self) -> None:
        from timon.seguridad import comprobar_clave

        for guardada in ("", "scrypt$1$2", "scrypt$16384$8$1$zz$zz", "md5$16384$8$1$aa$bb", "scrypt$99999999$8$1$" + "00" * 16 + "$" + "00" * 32):
            self.assertFalse(comprobar_clave("x", guardada), guardada)
        self.assertTrue(comprobar_clave("sí", clave_de_centinela("sí")))

    # --------------------------------------------------------- intentos
    def test_un_equipo_conocido_no_se_queda_fuera_por_culpa_de_otros(self) -> None:
        marca = next(c.split(";")[0] for c in self.pedir("POST", "/api/entrar", {"clave": "clave-de-prueba"})[1]["set-cookie"].split("\n")
                     if c.startswith("timon-equipo="))
        self.timon.almacen.ejecutar("DELETE FROM intentos")
        ahora = int(time.time())
        for i in range(30):
            self.timon.almacen.ejecutar("INSERT INTO intentos (ip, ts) VALUES (?, ?)", (f"203.0.113.{i}", ahora))
        buena = {"clave": "clave-de-prueba"}
        self.assertEqual(self.pedir("POST", "/api/entrar", buena)[0], 429)
        self.assertEqual(self.pedir("POST", "/api/entrar", buena, cookie="timon-equipo=inventado.0123")[0], 429)
        self.assertEqual(self.pedir("POST", "/api/entrar", buena, cookie=marca)[0], 200)
        for _ in range(10):
            self.assertEqual(self.pedir("POST", "/api/entrar", {"clave": "mala"}, cookie=marca)[0], 401)
        self.assertEqual(self.pedir("POST", "/api/entrar", buena, cookie=marca)[0], 429)

    def test_en_ipv6_se_cuenta_la_red_entera(self) -> None:
        for i in range(5):
            self.pedir("POST", "/api/entrar", {"clave": "mala"}, cabeceras={"CF-Connecting-IP": f"2001:db8:1:2::{i + 1}"})
        otra_del_mismo = {"CF-Connecting-IP": "2001:db8:1:2:ffff::9"}
        self.assertEqual(self.pedir("POST", "/api/entrar", {"clave": "clave-de-prueba"}, cabeceras=otra_del_mismo)[0], 429)
        self.assertEqual(self.pedir("POST", "/api/entrar", {"clave": "clave-de-prueba"}, cabeceras={"CF-Connecting-IP": "2001:db8:1:3::1"})[0], 200)

    def test_sesiones_abiertas_y_cerrar_las_demas(self) -> None:
        self.assertEqual(self.pedir("GET", "/api/sesiones")[0], 401)
        otra, esta = self.entrar(), self.entrar()
        lista = json.loads(self.pedir("GET", "/api/sesiones", cookie=esta)[2])["sesiones"]
        self.assertEqual(sum(s["actual"] for s in lista), 1)
        self.assertGreaterEqual(len(lista), 2)
        self.assertNotIn("huella", lista[0])
        self.assertEqual(self.pedir("POST", "/api/sesiones/cerrar-otras", cookie=esta)[0], 200)
        self.assertEqual(self.pedir("GET", "/api/estado", cookie=otra)[0], 401)
        self.assertEqual(self.pedir("GET", "/api/estado", cookie=esta)[0], 200)

    # ------------------------------------------------------------ pases
    def test_abrir_una_app_con_pase(self) -> None:
        secreto = self.con_pase()
        cookie = self.entrar()
        estado, cabeceras, cuerpo = self.pedir("GET", "/abrir/tienda", cookie=cookie)
        texto = cuerpo.decode()
        self.assertEqual((estado, cabeceras["cache-control"], cabeceras["referrer-policy"]), (200, "no-store", "strict-origin"))
        # Una sola CSP, y el formulario solo puede ir a esa app.
        self.assertNotIn("\n", cabeceras["content-security-policy"])
        self.assertTrue(cabeceras["content-security-policy"].endswith("form-action https://tienda.ejemplo.com"))
        self.assertIn('action="https://tienda.ejemplo.com/api/entrar/timon"', texto)
        datos = abrir_pase(re.search(r'name="pase" value="([^"]+)"', texto)[1], secreto)
        self.assertEqual((datos["iss"], datos["aud"]), ("timon", "https://tienda.ejemplo.com"))
        self.assertLessEqual(datos["exp"] - time.time(), 60)
        otro = abrir_pase(re.search(r'value="([^"]+)"', self.pedir("GET", "/abrir/tienda", cookie=cookie)[2].decode())[1], secreto)
        self.assertNotEqual(datos["jti"], otro["jti"])

    def test_sin_sesion_no_hay_pase(self) -> None:
        self.con_pase()
        estado, _, cuerpo = self.pedir("GET", "/abrir/tienda")
        self.assertEqual(estado, 200)
        self.assertNotIn(b'name="pase"', cuerpo)
        self.assertIn(b'<div id="timon">', cuerpo)

    def test_abrir_una_app_sin_pase_va_directo(self) -> None:
        cookie = self.entrar()
        estado, cabeceras, _ = self.pedir("GET", "/abrir/fotos", cookie=cookie)
        self.assertEqual((estado, cabeceras["location"]), (303, "https://fotos.ejemplo.com"))
        # Con la ruta puesta pero sin secreto tampoco se inventa un pase.
        with mock.patch.dict(next(a for a in self.timon.apps if a["id"] == "fotos"), {"pase": "/api/entrar/timon"}):
            self.assertEqual(self.pedir("GET", "/abrir/fotos", cookie=cookie)[0], 303)
        self.assertIn(b'<div id="timon">', self.pedir("GET", "/abrir/no-existe", cookie=cookie)[2])
        self.assertEqual(self.pedir("POST", "/abrir/fotos", cookie=cookie)[0], 405)

    def test_secreto_en_un_env(self) -> None:
        from timon import pases

        env = Path(self.tmp.name) / "app.env"
        env.write_text("A=1\nAPP_TIMON=viejo\nB=2\n")
        pases.poner_en_env(env, "APP_TIMON", "nuevo")
        pases.poner_en_env(env, "OTRA", "x")
        self.assertEqual(env.read_text(), "A=1\nAPP_TIMON=nuevo\nB=2\nOTRA=x\n")
        self.assertEqual(env.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(ValueError):
            pases.poner_en_env(env, "mal nombre", "x")

    def test_configuracion_del_pase(self) -> None:
        from timon import config

        for mala in ("https://otra.example/x", "//otra.example", "api/entrar", "/a b"):
            with self.assertRaises(config.ErrorConfig):
                config.desde_dict({"app": [{"id": "a", "pase": mala}]})
        cfg = config.desde_dict({"general": {"clave_de_centinela": True, "centinela": "/x/centinela.db"}, "app": [{"id": "a", "pase": "/api/timon"}]})
        self.assertEqual((str(cfg.clave_centinela), cfg.apps[0].pase), ("/x/clave", "/api/timon"))
        self.assertIsNone(config.desde_dict({}).clave_centinela)
        self.assertFalse(cfg.clave_propia)
        self.assertTrue(config.desde_dict({"general": {"clave_de_centinela": True, "clave_propia": True}}).clave_propia)

    # ----------------------------------------------------------- índice
    def test_preferencias_del_indice(self) -> None:
        cookie = self.entrar()
        self.assertEqual(self.pedir("PUT", "/api/preferencias", {"orden": ["fotos", "tienda"], "ocultas": ["docs"], "otra": 1}, cookie=cookie)[0], 200)
        self.assertEqual(json.loads(self.pedir("GET", "/api/preferencias", cookie=cookie)[2]), {"orden": ["fotos", "tienda"], "ocultas": ["docs"]})
        self.assertEqual(self.pedir("PUT", "/api/preferencias", {"orden": "fotos"}, cookie=cookie)[0], 400)

    def test_iconos_solo_con_sesion_y_sin_poder_ejecutar_nada(self) -> None:
        self.assertEqual(self.pedir("GET", "/iconos/tienda")[0], 401)
        cookie = self.entrar()
        app = next(a for a in json.loads(self.pedir("GET", "/api/estado", cookie=cookie)[2])["apps"] if a["id"] == "tienda")
        self.assertTrue(app["se_abre"])
        estado, cabeceras, cuerpo = self.pedir("GET", app["icono"]["url"], cookie=cookie)
        self.assertEqual((estado, cabeceras["content-type"]), (200, "image/svg+xml"))
        self.assertIn("sandbox", cabeceras["content-security-policy"])
        self.assertIn("immutable", cabeceras["cache-control"])
        self.assertIn(b"<svg", cuerpo)
        self.assertEqual(self.pedir("GET", "/iconos/no-existe", cookie=cookie)[0], 404)


# Las pruebas de Web ya se ejecutan en su módulo.
for nombre in [n for n in dir(test_web.Web) if n.startswith("test_")]:
    if nombre not in Acceso.__dict__:
        setattr(Acceso, nombre, None)


class Iconos(unittest.TestCase):
    def servir(self, paginas: dict[str, bytes]) -> str:
        class Manejador(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                cuerpo = paginas.get(self.path)
                if cuerpo is not None and cuerpo.startswith(b"http"):
                    self.send_response(302)
                    self.send_header("Location", cuerpo.decode())
                    self.end_headers()
                    return
                self.send_response(200 if cuerpo is not None else 404)
                self.send_header("Content-Length", str(len(cuerpo or b"")))
                self.end_headers()
                self.wfile.write(cuerpo or b"")

            def log_message(self, *_: object) -> None:
                pass

        servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        return f"http://127.0.0.1:{servidor.server_address[1]}"

    def recoger(self, paginas: dict[str, bytes], **extra: object) -> tuple[dict, object]:
        from timon.fuentes.iconos import FuenteIconos

        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        base = self.servir(paginas)
        fuente = FuenteIconos(lambda: [{"id": "app", "local": base, "url": None, **extra}], Path(carpeta.name))
        return fuente.recoger()["iconos"], fuente

    def test_prefiere_el_svg_que_ya_es_una_ficha(self) -> None:
        iconos, fuente = self.recoger({"/": b'<link rel="apple-touch-icon" href="/t.png"><link rel="icon" href="icono.svg" type="image/svg+xml">',
                                       "/icono.svg": SVG_FICHA, "/t.png": png(180)})
        self.assertEqual(iconos["app"]["forma"], "ficha")
        self.assertEqual(fuente.leer("app"), (SVG_FICHA, "image/svg+xml"))

    def test_si_el_svg_no_llena_el_cuadrado_usa_el_del_movil(self) -> None:
        iconos, fuente = self.recoger({"/": b'<link rel="icon" href="/i.svg"><link rel="apple-touch-icon" href="/t.png">',
                                       "/i.svg": SVG_SUELTO, "/t.png": png(180, transparente=True)})
        self.assertEqual((iconos["app"]["forma"], fuente.leer("app")[1]), ("ficha", "image/png"))

    def test_manifiesto_y_favicon(self) -> None:
        manifiesto = json.dumps({"icons": [{"src": "chico.png", "sizes": "48x48"}, {"src": "bueno.png", "sizes": "192x192"}]}).encode()
        _, fuente = self.recoger({"/": b'<link rel="manifest" href="/m/app.webmanifest">', "/m/app.webmanifest": manifiesto, "/m/bueno.png": png(192)})
        self.assertEqual(fuente.leer("app")[0], png(192))
        iconos, _ = self.recoger({"/": b"<title>Vieja</title>", "/favicon.ico": b"\x00\x00\x01\x00" + b"\0" * 30})
        self.assertEqual(iconos["app"]["forma"], "suelto")

    def test_no_sale_de_la_app_ni_guarda_lo_que_no_es_una_imagen(self) -> None:
        otra = self.servir({"/robado.svg": SVG_FICHA})
        iconos, _ = self.recoger({"/": f'<link rel="icon" href="{otra.replace("127.0.0.1", "localhost")}/robado.svg">'.encode()})
        self.assertEqual(iconos, {})
        iconos, _ = self.recoger({"/": b'<link rel="icon" href="/x.svg">', "/x.svg": b"<html><script>alert(1)</script></html>"})
        self.assertEqual(iconos, {})
        iconos, _ = self.recoger({"/": f"http://localhost:{otra.rsplit(':', 1)[1]}/".encode()})
        self.assertEqual(iconos, {})

    def test_guarda_el_indice_y_no_vuelve_a_pedirlo_enseguida(self) -> None:
        from timon.fuentes.iconos import FuenteIconos

        _, fuente = self.recoger({"/": b'<link rel="icon" href="/i.svg">', "/i.svg": SVG_FICHA})
        with mock.patch("timon.fuentes.iconos.descargar", side_effect=AssertionError("no hacía falta")):
            fuente.recoger()
            otra = FuenteIconos(lambda: [], fuente.carpeta)
            self.assertEqual(otra.leer("app")[0], SVG_FICHA)

    def test_icono_puesto_a_mano(self) -> None:
        with tempfile.TemporaryDirectory() as carpeta:
            propio = Path(carpeta) / "mio.svg"
            propio.write_bytes(SVG_FICHA)
            iconos, fuente = self.recoger({"/": b""}, icono_config=str(propio))
        self.assertEqual((iconos["app"]["forma"], fuente.leer("app")[0]), ("ficha", SVG_FICHA))


if __name__ == "__main__":
    unittest.main()

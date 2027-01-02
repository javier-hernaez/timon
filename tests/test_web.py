"""Pruebas de la API: sesión, protección contra CSRF y DNS rebinding, límites, clave de Claude,
estáticos y operaciones básicas.

Usa las fuentes de la demo, así que no toca Docker, git ni systemd.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import os
import re
import socket
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

CLAVE_CLAUDE = "otra-clave-larga-solo-para-claude"


class Web(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["TIMON_CONFIG"] = str(Path(cls.tmp.name) / "config")
        os.environ["TIMON_DATOS"] = str(Path(cls.tmp.name) / "datos")
        from timon import config, rutas
        from timon.almacen import Almacen
        from timon.demo import EquipoDemo, fuentes_demo
        from timon.nucleo import Timon
        from timon.seguridad import guardar_clave
        from timon.web import servidor

        rutas.preparar()
        guardar_clave(rutas.fichero_clave(), "clave-de-prueba")
        guardar_clave(rutas.fichero_clave_claude(), CLAVE_CLAUDE)
        almacen = Almacen(rutas.base_de_datos())
        # Sin la orden claude de verdad: aquí solo se prueba la API, no se lanza nada.
        cls.timon = Timon(config.desde_dict({"general": {"github": False}, "claude": {"orden": "/bin/true"}}), almacen,
                          fuentes=fuentes_demo(almacen), equipo=EquipoDemo())
        for nombre in cls.timon.planificador.fuentes:
            cls.timon.planificador._ejecutar(nombre)
        cls.http = servidor.crear(cls.timon, "127.0.0.1", 0)
        cls.puerto = cls.http.server_address[1]
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.http.shutdown()
        cls.http.server_close()
        cls.timon.parar()
        cls.timon.almacen.cerrar()
        cls.tmp.cleanup()

    def pedir(self, metodo: str, ruta: str, cuerpo: object = None, cookie: str | None = None,
              cabeceras: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
        conexion = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        todas = {"X-Timon": "1"} if metodo != "GET" else {}
        todas.update(cabeceras or {})
        if cookie:
            todas["Cookie"] = cookie
        datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
        if datos:
            todas["Content-Type"] = "application/json"
        conexion.request(metodo, ruta, body=datos, headers=todas)
        respuesta = conexion.getresponse()
        # Una cabecera repetida (dos cookies) sale en varias líneas, en el orden en que llega.
        recibidas: dict[str, str] = {}
        for clave, valor in respuesta.getheaders():
            clave = clave.lower()
            recibidas[clave] = f"{recibidas[clave]}\n{valor}" if clave in recibidas else valor
        contenido = respuesta.read()
        conexion.close()
        return respuesta.status, recibidas, contenido

    def entrar(self) -> str:
        estado, cabeceras, _ = self.pedir("POST", "/api/entrar", {"clave": "clave-de-prueba"})
        self.assertEqual(estado, 200)
        self.assertIn("HttpOnly", cabeceras["set-cookie"])
        self.assertIn("SameSite=Strict", cabeceras["set-cookie"])
        return cabeceras["set-cookie"].split(";")[0]

    def test_un_navegador_que_corta_no_deja_traza(self) -> None:
        with mock.patch("sys.stderr", new_callable=io.StringIO) as salida:
            conexion = socket.create_connection(("127.0.0.1", self.puerto))
            conexion.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))  # cerrar de golpe, sin despedirse
            conexion.close()
            time.sleep(0.3)
        self.assertEqual(salida.getvalue(), "")

    def _en_crudo(self, *peticiones: str) -> list[bytes]:
        """Manda todo seguido por una sola conexión y devuelve el código de cada respuesta que llega."""
        with socket.create_connection(("127.0.0.1", self.puerto), 5) as conexion:
            conexion.sendall("".join(peticiones).encode())
            recibido = b""
            while trozo := conexion.recv(65536):
                recibido += trozo
        return re.findall(rb"HTTP/1\.1 (\d{3})", recibido)

    def test_una_peticion_no_esconde_otra(self) -> None:
        # Por la conexión del túnel llegan las de todo el mundo, una detrás de otra: lo que sobre de una no puede tomarse por la siguiente.
        host = f"Host: 127.0.0.1:{self.puerto}\r\n"
        colada = f"GET /salud HTTP/1.1\r\n{host}\r\n"
        ultima = f"GET /no-existe.js HTTP/1.1\r\n{host}Connection: close\r\n\r\n"
        self.assertEqual(self._en_crudo(ultima), [b"200"])
        for primera, codigo in (("POST /api/nada", b"403"), ("POST /salud", b"403"), ("GET /salud", b"200"), ("HEAD /salud", b"200"), ("DELETE /api/llaves/x", b"403")):
            peticion = f"{primera} HTTP/1.1\r\n{host}Content-Length: {len(colada)}\r\n\r\n{colada}"
            self.assertEqual(self._en_crudo(peticion, ultima), [codigo, b"200"], primera)
        # Si no se sabe dónde acaba, se contesta y se cuelga.
        for cabeceras in ("Transfer-Encoding: chunked\r\n", f"Content-Length: 5\r\nContent-Length: {len(colada)}\r\n", "Content-Length: 1_0\r\n", "Content-Length: +5\r\n"):
            self.assertEqual(self._en_crudo(f"POST /salud HTTP/1.1\r\n{host}{cabeceras}\r\n{colada}", ultima), [b"400"], cabeceras)

    def test_un_cuerpo_con_cuentagotas_no_retiene_la_conexion(self) -> None:
        with mock.patch("timon.web.servidor.TIEMPO_CUERPO", 0.3), socket.create_connection(("127.0.0.1", self.puerto), 5) as conexion:
            conexion.sendall(f"POST /api/entrar HTTP/1.1\r\nHost: 127.0.0.1:{self.puerto}\r\nContent-Length: 50\r\n\r\n".encode())
            with contextlib.suppress(OSError):  # puede haber cerrado ya
                for _ in range(8):
                    conexion.sendall(b"{")
                    time.sleep(0.1)
            with contextlib.suppress(ConnectionError):
                self.assertEqual(conexion.recv(100), b"")

    def test_salud_avisa_si_el_panel_se_para(self) -> None:
        def salud() -> tuple[int, dict]:
            estado, _, cuerpo = self.pedir("GET", "/salud")
            return estado, json.loads(cuerpo)

        planificador = self.timon.planificador
        self.assertEqual(salud()[0], 200)
        with self.assertLogs("timon", "WARNING") as registro:
            with mock.patch.dict(planificador._en_marcha, {"git": time.monotonic() - 3600}):
                estado, datos = salud()
                self.assertEqual((estado, datos["ok"]), (503, False))
                self.assertNotIn("git", json.dumps(datos))
                salud()
            self.assertEqual(salud()[0], 200)
            with mock.patch.object(planificador, "_vuelta", time.monotonic() - 3600):
                self.assertEqual(salud()[0], 503)
            muerto = threading.Thread(target=lambda: None)
            muerto.start()
            muerto.join()
            with mock.patch.object(self.timon.claude, "_hilo", muerto):
                self.assertEqual(salud()[0], 503)
            self.assertEqual(salud()[0], 200)
        # Una línea por cambio, no por consulta.
        self.assertEqual(len(registro.output), 5)
        self.assertIn("la fuente git no termina", registro.output[0])

    def test_sin_sesion_no_hay_datos(self) -> None:
        self.assertEqual(self.pedir("GET", "/api/estado")[0], 401)
        self.assertEqual(self.pedir("GET", "/salud")[0], 200)
        sesion = json.loads(self.pedir("GET", "/api/sesion")[2])
        self.assertFalse(sesion["autenticado"])

    def test_estado_y_cabeceras_de_seguridad(self) -> None:
        cookie = self.entrar()
        estado, cabeceras, cuerpo = self.pedir("GET", "/api/estado", cookie=cookie)
        self.assertEqual(estado, 200)
        datos = json.loads(cuerpo)
        self.assertIn("portada", datos)
        self.assertTrue(any(a["id"] == "tienda" for a in datos["apps"]))
        self.assertIn("default-src 'none'", cabeceras["content-security-policy"])
        self.assertIn("frame-ancestors 'none'", cabeceras["content-security-policy"])
        self.assertEqual(cabeceras["x-frame-options"], "DENY")
        self.assertEqual(cabeceras["referrer-policy"], "no-referrer")
        self.assertEqual(cabeceras["cross-origin-resource-policy"], "same-origin")
        self.assertEqual(cabeceras["cache-control"], "no-cache")
        self.assertNotIn("strict-transport-security", cabeceras)
        _, por_https, _ = self.pedir("GET", "/salud", cabeceras={"X-Forwarded-Proto": "https"})
        self.assertIn("max-age=", por_https["strict-transport-security"])
        estado, _, _ = self.pedir("GET", "/api/estado", cookie=cookie, cabeceras={"If-None-Match": cabeceras["etag"]})
        self.assertEqual(estado, 304)

    def test_consumo_de_los_contenedores(self) -> None:
        self.assertEqual(self.pedir("GET", "/api/consumo")[0], 401)
        cookie = self.entrar()
        for consulta in ("", "?horas=168", "?horas=nada"):
            estado, _, cuerpo = self.pedir("GET", "/api/consumo" + consulta, cookie=cookie)
            self.assertEqual(estado, 200)
            series = json.loads(cuerpo)["contenedores"]["tienda-app-1"]
            self.assertEqual(len(series["cpu"]), len(series["memoria"]))
        vivas = json.loads(self.pedir("GET", "/api/metricas", cookie=cookie)[2])["vivas"]
        self.assertEqual(vivas["contenedores"]["tienda-app-1"]["limite"], 768 * 1024**2)

    def test_sin_cabecera_x_timon_o_de_otro_origen(self) -> None:
        cookie = self.entrar()
        self.assertEqual(self.pedir("POST", "/api/pendientes", {"titulo": "x"}, cookie=cookie, cabeceras={"X-Timon": "0"})[0], 403)
        estado, _, _ = self.pedir("POST", "/api/pendientes", {"titulo": "x"}, cookie=cookie,
                                  cabeceras={"Origin": "https://malo.example"})
        self.assertEqual(estado, 403)
        # Otra web del mismo sitio o de otro, según el navegador (Sec-Fetch-Site)
        estado, _, _ = self.pedir("POST", "/api/pendientes", {"titulo": "x"}, cookie=cookie, cabeceras={"Sec-Fetch-Site": "same-site"})
        self.assertEqual(estado, 403)
        self.assertEqual(self.pedir("GET", "/api/estado", cookie=cookie, cabeceras={"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.pedir("GET", "/api/estado", cookie=cookie, cabeceras={"Sec-Fetch-Site": "same-origin"})[0], 200)

    def test_content_length_no_valido(self) -> None:
        for largo, esperado in (("abc", 400), ("-1", 400), (str(10 * 1024 * 1024), 413)):
            estado, _, cuerpo = self.pedir("POST", "/api/entrar", cabeceras={"Content-Length": largo})
            self.assertEqual(estado, esperado, largo)
            self.assertIn("error", json.loads(cuerpo))

    def test_solo_responde_a_sus_nombres(self) -> None:
        # Una web con un nombre que apunta a 127.0.0.1 (DNS rebinding) no llega a Timón.
        self.assertEqual(self.pedir("GET", "/", cabeceras={"Host": "malo.example"})[0], 421)
        self.assertEqual(self.pedir("POST", "/api/entrar", {"clave": "x"}, cabeceras={"Host": f"malo.example:{self.puerto}"})[0], 421)
        self.assertEqual(self.pedir("GET", "/salud", cabeceras={"Host": f"localhost:{self.puerto}"})[0], 200)

    def test_pendientes_por_escritura_rapida(self) -> None:
        cookie = self.entrar()
        estado, _, cuerpo = self.pedir("POST", "/api/pendientes", {"texto": "Revisar pagos #tienda !alta mañana"}, cookie=cookie)
        self.assertEqual(estado, 201)
        tarea = json.loads(cuerpo)
        self.assertEqual((tarea["titulo"], tarea["app"], tarea["prioridad"]), ("Revisar pagos", "tienda", 1))
        estado, _, _ = self.pedir("PATCH", f"/api/pendientes/{tarea['id']}", {"hecho": True}, cookie=cookie)
        self.assertEqual(estado, 200)
        self.assertEqual(self.pedir("DELETE", f"/api/pendientes/{tarea['id']}", cookie=cookie)[0], 204)
        self.assertEqual(self.pedir("POST", "/api/pendientes", {"titulo": ""}, cookie=cookie)[0], 400)

    def test_silenciar_un_aviso(self) -> None:
        cookie = self.entrar()
        datos = json.loads(self.pedir("GET", "/api/estado", cookie=cookie)[2])
        aviso = datos["atencion"][0]
        self.assertEqual(self.pedir("POST", "/api/silencios", {"id": aviso["id"], "hasta": "hora"}, cookie=cookie)[0], 200)
        datos = json.loads(self.pedir("GET", "/api/estado", cookie=cookie)[2])
        self.assertNotIn(aviso["id"], [a["id"] for a in datos["atencion"]])
        self.assertIn(aviso["id"], [a["id"] for a in datos["silenciados"]])
        self.assertEqual(self.pedir("DELETE", f"/api/silencios/{aviso['id']}", cookie=cookie)[0], 204)

    def test_acciones_solo_sobre_lo_conocido(self) -> None:
        cookie = self.entrar()
        self.assertEqual(self.pedir("POST", "/api/contenedores/no-existe/reiniciar", cookie=cookie)[0], 404)
        self.assertEqual(self.pedir("POST", "/api/contenedores/tienda-app-1/eliminar", cookie=cookie)[0], 409)
        self.assertEqual(self.pedir("POST", "/api/unidades/sshd.service/reiniciar", cookie=cookie)[0], 404)
        self.assertEqual(self.pedir("GET", "/api/repos/tienda/diff?ruta=/etc/passwd", cookie=cookie)[0], 404)

    def resumen_claude(self, cookie: str) -> dict[str, object]:
        estado, _, cuerpo = self.pedir("GET", "/api/claude", cookie=cookie)
        self.assertEqual(estado, 200)
        return json.loads(cuerpo)["resumen"]

    def test_un_numero_raro_en_la_direccion_no_es_un_fallo(self) -> None:
        cookie = self.entrar()
        for raro in ("abc", "-1", "0", "%C2%B2", "%D9%A3", "1_0", "9" * 25, "9" * 5000, ""):
            for ruta in ("/api/bitacora?limite=", "/api/bitacora?antes=", "/api/metricas?horas=", "/api/consumo?horas="):
                with self.subTest(ruta + raro[:12]):
                    self.assertEqual(self.pedir("GET", ruta + raro, cookie=cookie)[0], 200)
        for ruta in ("/api/claude/", "/api/pendientes/"):
            metodo = "GET" if "claude" in ruta else "DELETE"
            for ident in ("9" * 18, "9" * 25, "9" * 5000):
                with self.subTest(ruta + ident[:12]):
                    self.assertEqual(self.pedir(metodo, ruta + ident, cookie=cookie)[0], 404)

    def test_claude_pide_su_propia_clave_y_solo_desde_casa(self) -> None:
        cookie = self.entrar()
        resumen = self.resumen_claude(cookie)
        self.assertTrue(resumen["disponible"] and resumen["aqui"] and resumen["clave"])
        self.assertEqual(resumen["desbloqueo"], 0)
        # Con sesión pero sin la clave de Claude, no.
        self.assertEqual(self.pedir("POST", "/api/claude", {"texto": "hola"}, cookie=cookie)[0], 403)
        # Por un túnel público (Cloudflare) tampoco, ni con la clave buena.
        estado, _, _ = self.pedir("POST", "/api/claude", {"texto": "hola", "clave_claude": CLAVE_CLAUDE}, cookie=cookie,
                                  cabeceras={"CF-Connecting-IP": "203.0.113.9"})
        self.assertEqual(estado, 403)
        # La IP buena es la última de X-Forwarded-For: las anteriores las puede inventar el cliente.
        estado, _, _ = self.pedir("POST", "/api/claude", {"texto": "hola", "clave_claude": CLAVE_CLAUDE}, cookie=cookie,
                                  cabeceras={"X-Forwarded-For": "100.101.102.103, 8.8.4.4"})
        self.assertEqual(estado, 403)
        # Con la clave, sí (queda en cola: aquí no corre el trabajador), y la sesión queda desbloqueada un rato.
        estado, _, _ = self.pedir("POST", "/api/claude", {"texto": "hola", "clave_claude": CLAVE_CLAUDE}, cookie=cookie)
        self.assertEqual(estado, 201)
        self.assertGreater(self.resumen_claude(cookie)["desbloqueo"], 200)
        estado, _, _ = self.pedir("POST", "/api/claude", {"texto": "otra cosa"}, cookie=cookie,
                                  cabeceras={"X-Forwarded-For": "100.101.102.103"})
        self.assertEqual(estado, 201)  # Tailscale: se acepta
        self.assertEqual(self.pedir("POST", "/api/claude", {"texto": "hola", "aviso": "no-existe"}, cookie=cookie)[0], 400)
        self.assertEqual(self.pedir("GET", "/api/claude/999", cookie=cookie)[0], 404)
        # Otra sesión no hereda el desbloqueo.
        self.assertEqual(self.pedir("POST", "/api/claude", {"texto": "hola"}, cookie=self.entrar())[0], 403)
        # «Bloquear encargos» vuelve a pedir la clave.
        self.assertEqual(self.pedir("POST", "/api/claude/bloquear", cookie=cookie)[0], 200)
        self.assertEqual(self.pedir("POST", "/api/claude", {"texto": "hola"}, cookie=cookie)[0], 403)
        bitacora = json.loads(self.pedir("GET", "/api/bitacora", cookie=cookie)[2])["eventos"]
        encargo = next(e for e in bitacora if e["tipo"] == "claude")
        self.assertEqual(encargo["detalle"]["ip"], "100.101.102.103")
        self.timon.almacen.ejecutar("UPDATE encargos SET estado = 'cancelado'")

    def test_clave_de_claude_mala_cierra_la_sesion_y_bloquea(self) -> None:
        try:
            for _ in range(3):
                cookie = self.entrar()
                estado, cabeceras, _ = self.pedir("POST", "/api/claude", {"texto": "hola", "clave_claude": "no-es-esta"}, cookie=cookie)
                self.assertEqual(estado, 401)
                self.assertIn("Max-Age=0", cabeceras["set-cookie"])
                self.assertEqual(self.pedir("GET", "/api/estado", cookie=cookie)[0], 401)
            # Tres fallos en una hora: bloqueado, ni con la clave buena.
            cookie = self.entrar()
            self.assertTrue(self.resumen_claude(cookie)["bloqueado"])
            estado, _, _ = self.pedir("POST", "/api/claude", {"texto": "hola", "clave_claude": CLAVE_CLAUDE}, cookie=cookie)
            self.assertEqual(estado, 423)
            bitacora = json.loads(self.pedir("GET", "/api/bitacora?nivel=critico", cookie=cookie)[2])["eventos"]
            self.assertTrue(any("Clave de Claude incorrecta" in e["texto"] for e in bitacora))
        finally:
            self.timon.almacen.ejecutar("DELETE FROM intentos_claude")

    def test_sin_clave_de_claude_no_hay_encargos(self) -> None:
        from timon import rutas

        fichero = rutas.fichero_clave_claude()
        guardada = fichero.read_text()
        fichero.unlink()
        try:
            cookie = self.entrar()
            self.assertFalse(self.resumen_claude(cookie)["clave"])
            estado, _, cuerpo = self.pedir("POST", "/api/claude", {"texto": "hola", "clave_claude": "lo-que-sea"}, cookie=cookie)
            self.assertEqual(estado, 403)
            self.assertIn("clave-claude", json.loads(cuerpo)["error"])
        finally:
            fichero.write_text(guardada)
            fichero.chmod(0o600)

    def test_estaticos_y_rutas_de_la_web(self) -> None:
        estado, cabeceras, cuerpo = self.pedir("GET", "/codigo")
        self.assertEqual(estado, 200)
        self.assertIn(b'<div id="timon">', cuerpo)
        self.assertEqual(self.pedir("GET", "/estaticos/../timon.py")[0], 404)
        self.assertEqual(self.pedir("GET", "/estaticos/js/principal.js")[1]["content-type"], "text/javascript; charset=utf-8")
        self.assertEqual(self.pedir("HEAD", "/")[0], 200)
        self.assertEqual(self.pedir("POST", "/")[0], 405)

    def test_freno_a_los_intentos(self) -> None:
        cabeceras = {"X-Forwarded-For": "203.0.113.9"}
        for _ in range(5):
            self.assertEqual(self.pedir("POST", "/api/entrar", {"clave": "mala"}, cabeceras=cabeceras)[0], 401)
        self.assertEqual(self.pedir("POST", "/api/entrar", {"clave": "clave-de-prueba"}, cabeceras=cabeceras)[0], 429)

    def test_primera_clave_solo_desde_el_equipo(self) -> None:
        estado, _, _ = self.pedir("POST", "/api/clave", {"nueva": "otra-clave-larga"}, cabeceras={"CF-Connecting-IP": "1.1.1.1"})
        self.assertEqual(estado, 401)

    def test_clave_nueva_del_panel_exigente(self) -> None:
        cookie = self.entrar()
        for nueva in ("corta", "aaaaaaaaaaaaaaaaaaaa", CLAVE_CLAUDE):
            estado, _, _ = self.pedir("POST", "/api/clave", {"actual": "clave-de-prueba", "nueva": nueva}, cookie=cookie)
            self.assertEqual(estado, 400, nueva)


if __name__ == "__main__":
    unittest.main()

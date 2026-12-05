"""Pruebas de la API: sesión, protección contra CSRF, límites, estáticos y operaciones básicas.

Usa las fuentes de la demo, así que no toca Docker, git ni systemd.
"""

from __future__ import annotations

import http.client
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path


class Web(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["TIMON_CONFIG"] = str(Path(cls.tmp.name) / "config")
        os.environ["TIMON_DATOS"] = str(Path(cls.tmp.name) / "datos")
        from timon import config, rutas
        from timon.almacen import Almacen
        from timon.demo import fuentes_demo
        from timon.nucleo import Timon
        from timon.seguridad import guardar_clave
        from timon.web import servidor

        rutas.preparar()
        guardar_clave(rutas.fichero_clave(), "clave-de-prueba")
        almacen = Almacen(rutas.base_de_datos())
        # Sin la orden claude de verdad: aquí solo se prueba la API, no se lanza nada.
        cls.timon = Timon(config.desde_dict({"general": {"github": False}, "claude": {"orden": "/bin/true"}}), almacen,
                          fuentes=fuentes_demo(almacen), escuchar_docker=False)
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
        resultado = (respuesta.status, {k.lower(): v for k, v in respuesta.getheaders()}, respuesta.read())
        conexion.close()
        return resultado

    def entrar(self) -> str:
        estado, cabeceras, _ = self.pedir("POST", "/api/entrar", {"clave": "clave-de-prueba"})
        self.assertEqual(estado, 200)
        self.assertIn("HttpOnly", cabeceras["set-cookie"])
        self.assertIn("SameSite=Strict", cabeceras["set-cookie"])
        return cabeceras["set-cookie"].split(";")[0]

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
        self.assertIn("default-src 'self'", cabeceras["content-security-policy"])
        self.assertEqual(cabeceras["x-frame-options"], "DENY")
        estado, _, _ = self.pedir("GET", "/api/estado", cookie=cookie, cabeceras={"If-None-Match": cabeceras["etag"]})
        self.assertEqual(estado, 304)

    def test_sin_cabecera_x_timon_o_de_otro_origen(self) -> None:
        cookie = self.entrar()
        self.assertEqual(self.pedir("POST", "/api/pendientes", {"titulo": "x"}, cookie=cookie, cabeceras={"X-Timon": "0"})[0], 403)
        estado, _, _ = self.pedir("POST", "/api/pendientes", {"titulo": "x"}, cookie=cookie,
                                  cabeceras={"Origin": "https://malo.example"})
        self.assertEqual(estado, 403)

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

    def test_claude_solo_desde_casa(self) -> None:
        cookie = self.entrar()
        estado, _, cuerpo = self.pedir("GET", "/api/claude", cookie=cookie)
        self.assertEqual(estado, 200)
        datos = json.loads(cuerpo)
        self.assertTrue(datos["resumen"]["disponible"])
        self.assertTrue(datos["resumen"]["aqui"])
        # Por un túnel público (Cloudflare) no se aceptan encargos, aunque haya sesión.
        estado, _, cuerpo = self.pedir("POST", "/api/claude", {"texto": "hola"}, cookie=cookie,
                                       cabeceras={"CF-Connecting-IP": "203.0.113.9"})
        self.assertEqual(estado, 403)
        estado, _, _ = self.pedir("POST", "/api/claude", {"texto": "hola"}, cookie=cookie,
                                  cabeceras={"X-Forwarded-For": "100.101.102.103"})
        self.assertEqual(estado, 201)  # Tailscale: se acepta (queda en cola: aquí no corre el trabajador)
        estado, _, _ = self.pedir("POST", "/api/claude", {"texto": "hola", "aviso": "no-existe"}, cookie=cookie)
        self.assertEqual(estado, 400)
        estado, _, _ = self.pedir("GET", "/api/claude/999", cookie=cookie)
        self.assertEqual(estado, 404)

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


if __name__ == "__main__":
    unittest.main()

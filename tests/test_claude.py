"""Encargos a Claude Code con una orden `claude` de mentira que imita su salida stream-json."""

from __future__ import annotations

import json
import os
import sqlite3
import stat
import subprocess
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

FALSO = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, os, sys, time
    with open(os.environ["CLAUDE_FALSO_REGISTRO"], "a") as f:
        # El de verdad lee el mensaje de la entrada, y no admite uno que empiece por un guion en la orden.
        mensaje = sys.stdin.read()
        f.write(json.dumps({"orden": sys.argv[1:], "mensaje": mensaje}) + "\\n")
    def decir(d):
        print(json.dumps(d), flush=True)
    decir({"type": "system", "subtype": "init", "session_id": "sesion-1"})
    if "tarda" in mensaje:
        time.sleep(30)
    decir({"type": "assistant", "message": {"content": [
        {"type": "text", "text": "Miro los contenedores."},
        {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "docker ps", "description": "Lista los contenedores"}}]}})
    decir({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": "sin permiso"}]}})
    if "rompe" in mensaje:
        sys.exit(3)
    decir({"type": "result", "subtype": "success", "is_error": False, "result": "Arreglado: " + mensaje[:20],
           "session_id": "sesion-1", "total_cost_usd": 0.25, "num_turns": 2, "permission_denials": []})
''')


class Encargos(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        os.environ["TIMON_DATOS"] = str(base / "datos")
        os.environ["TIMON_CONFIG"] = str(base / "config")
        self.registro = base / "llamadas.jsonl"
        os.environ["CLAUDE_FALSO_REGISTRO"] = str(self.registro)
        falso = base / "claude"
        falso.write_text(FALSO)
        falso.chmod(falso.stat().st_mode | stat.S_IEXEC)
        from timon import config, rutas
        from timon.almacen import Almacen
        from timon.claude import Claude

        rutas.preparar()
        self.almacen = Almacen(base / "timon.db")
        self.eventos: list[tuple[str, object]] = []
        cfg = config.desde_dict({"claude": {"orden": str(falso), "aparte": False, "carpeta": str(base)}})
        contexto = lambda datos: {"titulo": "Carrete está parado", "texto": "Timón muestra este problema: Carrete está parado",
                                  "app": "carrete", "aviso": datos.get("aviso")} if datos.get("aviso") else {}
        self.claude = Claude(cfg, self.almacen, lambda t, d: self.eventos.append((t, d)), contexto)
        self.claude.iniciar()

    def tearDown(self) -> None:
        self.claude.parar()
        self.almacen.cerrar()
        self.tmp.cleanup()

    def esperar(self, ident: int, estados: tuple[str, ...] = ("hecho", "fallo", "cancelado"), segundos: float = 10) -> dict:
        limite = time.time() + segundos
        while time.time() < limite:
            encargo = self.claude.obtener(ident)
            if encargo["estado"] in estados:
                return encargo
            time.sleep(0.05)
        self.fail(f"el encargo sigue en {self.claude.obtener(ident)['estado']}")

    def llamadas(self) -> list[dict]:
        return [json.loads(linea) for linea in self.registro.read_text().splitlines()]

    def test_encargo_completo_y_seguir(self) -> None:
        encargo = self.claude.encargar({"aviso": "contenedor:carrete", "texto": "no toques la base de datos"})
        self.assertEqual(encargo["titulo"], "Carrete está parado")
        hecho = self.esperar(encargo["id"])
        self.assertEqual(hecho["estado"], "hecho")
        self.assertEqual(hecho["sesion"], "sesion-1")
        self.assertAlmostEqual(hecho["coste"], 0.25)
        tipos = [p["tipo"] for p in hecho["pasos"]]
        self.assertEqual(tipos[0], "tu")
        self.assertIn("claude", tipos)
        self.assertIn("herramienta", tipos)
        self.assertIn("fallo", tipos)
        herramienta = next(p for p in hecho["pasos"] if p["tipo"] == "herramienta")
        self.assertEqual(herramienta["texto"], "Lista los contenedores")
        self.assertEqual(herramienta["detalle"]["detalle"], "docker ps")
        primera, mensaje = self.llamadas()[0]["orden"], self.llamadas()[0]["mensaje"]
        self.assertIn("Carrete está parado", mensaje)
        self.assertIn("no toques la base de datos", mensaje)
        self.assertEqual(primera[primera.index("--permission-mode") + 1], "auto")
        self.assertIn("--name", primera)
        self.assertNotIn("no toques la base de datos", " ".join(primera))

        self.claude.seguir(encargo["id"], {"texto": "- ahora explícalo", "modo": "mirar"})
        segundo = self.esperar(encargo["id"])
        self.assertEqual(segundo["estado"], "hecho")
        self.assertEqual(self.llamadas()[1]["mensaje"], "- ahora explícalo")
        llamada = self.llamadas()[1]["orden"]
        self.assertEqual(llamada[llamada.index("--resume") + 1], "sesion-1")
        self.assertEqual(llamada[llamada.index("--permission-mode") + 1], "plan")
        self.assertAlmostEqual(segundo["coste"], 0.5)
        self.assertTrue(any(t == "claude" for t, _ in self.eventos))
        self.assertTrue(any(t == "bitacora" for t, _ in self.eventos))

    def test_la_cola_sigue_aunque_falle_la_base_de_datos(self) -> None:
        obtener, cerrar = self.claude.obtener, self.claude._cerrar
        fallos = {"obtener": 1, "cerrar": 1}

        def obtener_falla(ident: int, pasos: bool = True) -> dict | None:
            if not pasos and fallos["obtener"]:
                fallos["obtener"] -= 1
                raise sqlite3.OperationalError("database is locked")
            return obtener(ident, pasos)

        def cerrar_falla(*args: object, **kwargs: object) -> None:
            if fallos["cerrar"]:
                fallos["cerrar"] -= 1
                raise sqlite3.OperationalError("database is locked")
            cerrar(*args, **kwargs)

        with mock.patch("timon.claude.ESPERA_REINTENTO", 0), self.assertLogs("timon", "ERROR"), \
                mock.patch.object(self.claude, "obtener", obtener_falla):
            primero = self.claude.encargar({"texto": "hola"})
            self.assertEqual(self.esperar(primero["id"])["estado"], "hecho")
            self.assertEqual(fallos["obtener"], 0)

            with mock.patch.object(self.claude, "_cerrar", cerrar_falla), \
                    mock.patch.object(self.claude, "_trabajar", side_effect=OSError("sin procesos")):
                self.claude.encargar({"texto": "este falla"})
                limite = time.time() + 5
                while fallos["cerrar"] and time.time() < limite:
                    time.sleep(0.02)
            self.assertEqual(fallos["cerrar"], 0)
        ultimo = self.claude.encargar({"texto": "y este ya va"})
        self.assertEqual(self.esperar(ultimo["id"])["estado"], "hecho")

    def test_sin_resultado_es_fallo(self) -> None:
        encargo = self.claude.encargar({"texto": "esto rompe"})
        hecho = self.esperar(encargo["id"])
        self.assertEqual(hecho["estado"], "fallo")
        self.assertEqual(hecho["pasos"][-1]["tipo"], "fin_fallo")
        self.assertIn("código 3", hecho["resumen"])

    def test_cancelar(self) -> None:
        encargo = self.claude.encargar({"texto": "esto tarda"})
        self.esperar(encargo["id"], ("trabajando",))
        time.sleep(0.3)
        self.claude.cancelar(encargo["id"])
        hecho = self.esperar(encargo["id"], segundos=20)
        self.assertEqual(hecho["estado"], "cancelado")

    def test_tras_un_apagon_no_se_confunde_con_otro_programa(self) -> None:
        """El número del proceso de un encargo lo lleva ahora otro: ni se retoma ni se para."""
        from timon import claude

        encargo = self.claude.encargar({"texto": "esto tarda"})
        self.esperar(encargo["id"], ("trabajando",))
        fila = self.almacen.uno("SELECT pid, arranque FROM encargos WHERE id = ?", (encargo["id"],))
        self.assertTrue(claude._vivo(fila["pid"], fila["arranque"]))
        self.assertNotIn("arranque", self.claude.obtener(encargo["id"]))
        self.claude.cancelar(encargo["id"])
        self.assertEqual(self.esperar(encargo["id"], segundos=20)["estado"], "cancelado")

        otro = subprocess.Popen(["sleep", "30"], start_new_session=True)
        self.addCleanup(lambda: (otro.kill(), otro.wait()))
        antes = claude._arranque(otro.pid).replace(":", ":1")
        self.almacen.ejecutar("UPDATE encargos SET estado = 'trabajando', pid = ?, arranque = ? WHERE id = ?",
                              (otro.pid, antes, encargo["id"]))
        with mock.patch.object(claude, "_senal") as senal, mock.patch.object(claude.threading, "Timer"):
            self.claude.cancelar(encargo["id"])
            senal.assert_not_called()
        nuevo = claude.Claude(self.claude.config, self.almacen, lambda *_: None)
        nuevo.iniciar()
        self.addCleanup(nuevo.parar)
        self.assertEqual(self.claude.obtener(encargo["id"])["estado"], "interrumpido")
        self.assertIsNone(otro.poll())

    def test_validaciones(self) -> None:
        from timon.claude import ErrorEncargo

        with self.assertRaises(ErrorEncargo):
            self.claude.encargar({"texto": ""})
        with self.assertRaises(ErrorEncargo):
            self.claude.encargar({"texto": "hola", "modo": "borrarlo-todo"})
        with self.assertRaises(ErrorEncargo):
            self.claude.seguir(999, {"texto": "hola"})


class Traduccion(unittest.TestCase):
    def test_herramientas_legibles(self) -> None:
        from timon.claude import describir_herramienta

        casa = str(Path.home())
        self.assertEqual(describir_herramienta("Read", {"file_path": f"{casa}/work/x.py"})[0], "Lee ~/work/x.py")
        self.assertEqual(describir_herramienta("Bash", {"command": "ls"}), ("Ejecuta una orden", "ls"))
        self.assertTrue(describir_herramienta("Desconocida", {"algo": "valor"})[0].startswith("Desconocida"))

    def test_lineas_raras(self) -> None:
        from timon.claude import Traductor

        traductor = Traductor()
        self.assertEqual(traductor.linea(""), [])
        self.assertEqual(traductor.linea("Error: algo")[0]["tipo"], "error")
        self.assertEqual(traductor.linea("[1, 2]"), [])
        pasos = traductor.linea(json.dumps({"type": "result", "subtype": "success", "session_id": "s",
                                            "permission_denials": [{"tool_name": "Bash"}]}))
        self.assertEqual(pasos[0]["tipo"], "denegado")
        self.assertEqual(traductor.sesion, "s")


if __name__ == "__main__":
    unittest.main()

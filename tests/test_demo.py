"""La demo no toca el equipo: ni Docker, ni systemd, ni git, ni Claude. Todo pasa por EquipoDemo y por una orden `claude` inventada."""

from __future__ import annotations

import inspect
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from timon.demo import EquipoDemo, claude_de_mentira
from timon.equipo import Equipo
from timon.web.api.puerta import ORDENES

TIMON = Path(__file__).parent.parent / "timon"


class Demo(unittest.TestCase):
    def test_inventa_todo_lo_que_se_puede_pedir(self) -> None:
        """Si Equipo aprende a hacer algo más, la demo tiene que inventárselo: heredarlo sería hacerlo de verdad."""
        for nombre, metodo in inspect.getmembers(Equipo, inspect.isfunction):
            if nombre.startswith("_"):
                continue
            with self.subTest(nombre):
                self.assertIn(nombre, vars(EquipoDemo))
                self.assertEqual(list(inspect.signature(metodo).parameters), list(inspect.signature(vars(EquipoDemo)[nombre]).parameters))

    def test_no_ejecuta_nada(self) -> None:
        demo, repo = EquipoDemo(), Path("/home/ejemplo/proyectos/tienda")
        with mock.patch("subprocess.Popen", side_effect=AssertionError("ha lanzado algo")), \
                mock.patch("socket.socket", side_effect=AssertionError("se ha conectado a algo")):
            self.assertEqual(len(demo.registros_contenedor("tienda-app-1", 40)), 40)
            self.assertEqual(len(demo.registros_unidad("copias.service", True, 12)), 12)
            demo.accion_contenedor("tienda-app-1", "parar")
            demo.accion_contenedor("tienda-app-1", "arrancar")
            demo.accion_unidad("copias.service", "arrancar")
            demo.traer(repo)
            self.assertIn("+", demo.cambios(repo, {"ruta": "app/carrito.py", "tipo": "modificado"}, False)["diff"])
            self.assertEqual(demo.commit(repo, "9f2c1ab")["autor"], "Ana")
            for orden in ORDENES:
                self.assertEqual(demo.mandar_puerta(orden, {"vetar": ["203.0.113.9", "--dias=1"], "perdonar": ["203.0.113.9"], "ataque": ["tienda", "--minutos=5"],
                                                            "olvidar": ["Zk3uV9aQ"], "fin": []}.get(orden, ["todas", "--motivo=x"])), "")
            demo.equipo_nuevo("Firefox en Linux")
            self.assertIn("Firefox en Linux", [e["nombre"] for e in demo.leer_puerta()["equipos"]])

    def test_la_web_solo_llega_al_equipo_por_su_puerta(self) -> None:
        """Una llamada directa desde el servidor funcionaría también en la demo, y ahí tocaría el equipo de verdad."""
        servidor = "\n".join(f.read_text() for f in sorted((TIMON / "web").rglob("*.py")))
        self.assertEqual(re.findall(r"from \.+fuentes[.\w]* import (.+)", servidor), ["nombre_valido", "unidad_valida"])
        self.assertEqual(re.findall(r"\bsubprocess\b|(?<!almacen)\.ejecutar\(|timon\.docker\b", servidor), [])

    def test_claude_de_mentira(self) -> None:
        with tempfile.TemporaryDirectory() as carpeta:
            orden = claude_de_mentira(Path(carpeta))
            guion = (TIMON / "demo_claude.py").read_text()
            self.assertEqual(re.findall(r"^import (.+)$|\bopen\(", guion, re.M), ["json", "sys", "time"])
            salida = subprocess.run([str(orden), "-p", "hola", "--resume", "x"], capture_output=True, text=True, timeout=30, check=True).stdout
        self.assertEqual([json.loads(linea)["type"] for linea in salida.splitlines()][-1], "result")


if __name__ == "__main__":
    unittest.main()

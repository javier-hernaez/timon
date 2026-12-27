"""Lo que dice la documentación tiene que seguir siendo verdad: el receptor de docs/pases.md se ejecuta
tal cual está escrito, contra pases firmados por Timón, y a la plantilla de timon.toml no le falta ninguna clave.
"""

from __future__ import annotations

import base64
import dataclasses
import inspect
import json
import re
import time
import tomllib
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from timon import config, pases

RAIZ = Path(__file__).parents[1]
SECRETO = "s" * 43
APP = "https://tienda.ejemplo.com"


def b64(datos: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(datos).encode()).decode().rstrip("=")


class ReceptorDePases(unittest.TestCase):
    def setUp(self) -> None:
        codigo = re.search(r"```python\n(.*?)```", (RAIZ / "docs/pases.md").read_text(encoding="utf-8"), re.S)
        self.assertIsNotNone(codigo)
        self.modulo: dict[str, Any] = {}
        exec(compile(codigo[1], "docs/pases.md", "exec"), self.modulo)  # noqa: S102  # nosemgrep: python.lang.security.audit.exec-detected.exec-detected
        self.pases = self.modulo["Pases"](SECRETO)

    def test_un_pase_bueno_vale_una_vez(self) -> None:
        pase = pases.firmar(SECRETO, f"{APP}/portada")
        self.assertTrue(self.pases.vale(pase, APP))
        self.assertFalse(self.pases.vale(pase, APP))
        self.assertTrue(self.pases.vale(pases.firmar(SECRETO, APP), APP))

    def test_lo_que_no_vale(self) -> None:
        bueno = pases.firmar(SECRETO, APP)
        cabecera, cuerpo, firma = bueno.split(".")
        otro_cuerpo = b64({"iss": "timon", "aud": APP, "iat": 0, "exp": 9e9, "jti": "x"})
        casos = {
            "otro secreto": pases.firmar("t" * 43, APP),
            "otra app": pases.firmar(SECRETO, "https://otra.ejemplo.com"),
            "caducado": pases.firmar(SECRETO, APP, time.time() - 61),
            "del futuro": pases.firmar(SECRETO, APP, time.time() + 300),
            "cuerpo cambiado": f"{cabecera}.{otro_cuerpo}.{firma}",
            "sin firma": f"{cabecera}.{cuerpo}.",
            "sin algoritmo": f"{b64({'alg': 'none'})}.{cuerpo}.",
            "vacío": "", "basura": "ñ.ñ.ñ", "solo puntos": "..",
        }
        for nombre, pase in casos.items():
            with self.subTest(nombre):
                self.assertFalse(self.pases.vale(pase, APP))
        self.assertTrue(self.pases.vale(bueno, APP))

    def test_tras_reiniciar_no_valen_los_de_antes(self) -> None:
        pase = pases.firmar(SECRETO, APP)
        self.assertTrue(self.pases.vale(pase, APP))
        with mock.patch.object(self.modulo["time"], "time", return_value=time.time() + 5):
            reiniciada = self.modulo["Pases"](SECRETO)
            self.assertFalse(reiniciada.vale(pase, APP))

    def test_sin_secreto_no_arranca(self) -> None:
        for malo in ("", "corto"):
            with self.assertRaises(ValueError):
                self.modulo["Pases"](malo)

    def test_la_cabecera_es_la_que_firma_timon(self) -> None:
        self.assertEqual(self.modulo["CABECERA"], pases.CABECERA)


class PlantillaDeConfiguracion(unittest.TestCase):
    def setUp(self) -> None:
        claves = re.sub(r"(?m)^# ?(?=\[|[a-z_]+ = )", "", config.PLANTILLA)  # como si se descomentara todo
        self.datos = tomllib.loads(claves)

    def test_todo_lo_que_propone_vale(self) -> None:
        cfg = config.desde_dict(self.datos)
        self.assertEqual((cfg.host, cfg.puerto, cfg.apps[0].pase), ("127.0.0.1", 8040, "/api/entrar/timon"))

    def test_estan_todas_las_claves(self) -> None:
        codigo = inspect.getsource(config.desde_dict)
        for tabla in ("general", "avisos", "claude"):
            self.assertEqual(set(re.findall(rf'{tabla}\.get\("(\w+)"', codigo)), set(self.datos[tabla]), tabla)
        self.assertEqual({c.name for c in dataclasses.fields(config.AppConfig)}, set(self.datos["app"][0]))


if __name__ == "__main__":
    unittest.main()

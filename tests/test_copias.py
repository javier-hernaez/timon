"""Las copias de seguridad y su simulacro de restauración: lo que se lee, lo que se avisa y lo que se apunta."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

from timon import atencion, bitacora, config
from timon.fuentes.varias import ATASCADO, FuenteCopias

APP = {"id": "copias", "nombre": "Copias", "url": None, "centinela": None, "repo": None, "contenedores": [], "unidades": [], "docker": None}


def ejercicio(nombre: str, bien: bool = True, texto: str = "todo igual") -> dict:
    return {"nombre": nombre, "bien": bien, "texto": texto, "segundos": 1.5}


class Copias(unittest.TestCase):
    def setUp(self) -> None:
        self.carpeta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.ahora = time.time()
        self.escribir("estado.json", resultado="ok", Duración="4 min")

    def escribir(self, nombre: str, **datos: object) -> Path:
        ruta = self.carpeta / nombre
        ruta.write_text(json.dumps({"Fecha": f"{datetime.fromtimestamp(self.ahora):%F %T}", **datos}, ensure_ascii=False))
        return ruta

    def leer(self) -> dict:
        return FuenteCopias(self.carpeta).recoger()

    def avisos(self) -> dict[str, dict]:
        fuentes = {"copias": {"datos": self.leer(), "error": None, "ts": self.ahora}}
        return {a["id"]: a for a in atencion.calcular(atencion.Contexto(config.desde_dict({}), [APP], fuentes))}

    def eventos(self, antes: dict | None) -> tuple[dict, list[tuple[str, str]]]:
        resumen, eventos = bitacora.detectar("copias", antes, self.leer(), {})
        return json.loads(json.dumps(resumen)), [(e["nivel"], e["texto"]) for e in eventos]

    # ------------------------------------------------------------ lo que se lee
    def test_el_simulacro_ejercicio_a_ejercicio(self) -> None:
        self.assertEqual(self.leer()["prueba"], None)
        self.escribir("ultima-prueba.json", resultado="ok", dura=412, Restaurado="2 GB", ejercicios=[ejercicio("Bajar la copia"), "raro", {"nombre": "A medias"}])
        prueba = self.leer()["prueba"]
        self.assertEqual((prueba["dura"], prueba["detalles"]), (412, {"Restaurado": "2 GB"}))
        self.assertEqual(prueba["ejercicios"], [ejercicio("Bajar la copia"), {"nombre": "A medias", "bien": False, "texto": "", "segundos": None}])

    def test_uno_que_no_los_cuenta_tambien_vale(self) -> None:
        self.escribir("ultima-prueba.json", resultado="ok")
        self.assertEqual((self.leer()["prueba"]["ejercicios"], self.avisos()), ([], {}))

    def test_por_donde_va(self) -> None:
        ruta = self.escribir("simulacro-en-marcha.json", hechos=3, total=19, ahora="Arrancar Fotos", desde=self.ahora)
        self.assertEqual(self.leer()["en_marcha"], {"hechos": 3, "total": 19, "ahora": "Arrancar Fotos"})
        # Si se fue la luz a medias, el fichero se queda ahí: no puede salir «en marcha» para siempre.
        os.utime(ruta, (self.ahora - ATASCADO - 5,) * 2)
        self.assertIsNone(self.leer()["en_marcha"])
        ruta.write_text("{")
        self.assertIsNone(self.leer()["en_marcha"])

    # ----------------------------------------------------------- lo que se avisa
    def test_si_no_llega_a_la_nube_se_dice_por_que(self) -> None:
        self.assertEqual(list(self.avisos()), ["copias:prueba"])
        self.escribir("ultima-prueba.json", resultado="ok")
        self.assertEqual(self.avisos(), {})
        self.escribir("estado.json", **{"resultado": "error", "Falló en": "repositorio", "Motivo": "Google ha retirado el permiso", "En este equipo": "copia hecha (4b77e00d)"})
        aviso = self.avisos()["copias:fallo"]
        self.assertEqual((aviso["nivel"], aviso["titulo"]), ("critico", "La copia de seguridad no llega a la nube"))
        self.assertTrue(aviso["detalle"].startswith("Google ha retirado el permiso. En este equipo sí está hecha. Fue "), aviso["detalle"])
        self.escribir("estado.json", **{"resultado": "error", "Falló en": "volcado de fotos"})
        self.assertEqual(self.avisos()["copias:fallo"]["titulo"], "La última copia de seguridad falló")

    def test_una_copia_con_avisos_no_es_una_que_falla(self) -> None:
        self.escribir("estado.json", resultado="aviso", Avisos="la base de datos de otra-db no se copia")
        aviso = self.avisos()["copias:fallo"]
        self.assertEqual((aviso["nivel"], aviso["titulo"]), ("aviso", "La última copia de seguridad tiene avisos"))
        self.assertTrue(aviso["detalle"].startswith("La base de datos de otra-db no se copia. "), aviso["detalle"])

    def test_un_simulacro_que_falla_dice_en_que(self) -> None:
        mal = [ejercicio(f"Arrancar {app}", False, "no contesta") for app in ("Fotos", "Tienda", "Docs", "Blog")]
        self.escribir("ultima-prueba.json", resultado="error", ejercicios=[ejercicio("Bajar la copia"), *mal])
        aviso = self.avisos()["copias:prueba"]
        self.assertEqual((aviso["titulo"], aviso["detalle"]),
                         ("El simulacro de restauración ha fallado", "Arrancar Fotos: no contesta. Arrancar Tienda: no contesta. Y 2 fallos más."))
        self.assertEqual(aviso["acciones"], [{"tipo": "ir", "vista": "seguridad#simulacros", "etiqueta": "Ver seguridad"}])

    # ---------------------------------------------------------- lo que se apunta
    def test_en_la_bitacora(self) -> None:
        antes, eventos = self.eventos(None)
        self.assertEqual(eventos, [])
        self.escribir("ultima-prueba.json", resultado="ok", ejercicios=[ejercicio("Bajar la copia"), ejercicio("Arrancar Fotos")])
        antes, eventos = self.eventos(antes)
        self.assertEqual(eventos, [("ok", "Simulacro de restauración: 2 de 2 bien")])
        self.assertEqual(antes["ejercicios"], [])
        self.ahora += 60
        self.escribir("ultima-prueba.json", resultado="error", ejercicios=[ejercicio("Bajar la copia"), ejercicio("Arrancar Fotos", False)])
        self.escribir("estado.json", **{"resultado": "error", "En este equipo": "copia hecha"})
        antes, eventos = self.eventos(antes)
        self.assertEqual(eventos, [("critico", "La copia de seguridad se ha quedado en este equipo: no ha llegado a la nube"),
                                   ("critico", "Simulacro de restauración: 1 de 2 bien. Ha fallado: arrancar Fotos")])
        self.ahora += 60
        self.escribir("estado.json", resultado="aviso", Avisos="un volcado ha encogido")
        self.assertEqual(self.eventos(antes)[1], [("aviso", "Copia de seguridad hecha, con avisos: un volcado ha encogido")])


if __name__ == "__main__":
    unittest.main()

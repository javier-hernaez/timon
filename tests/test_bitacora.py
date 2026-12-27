"""Pruebas de la bitácora: que cuente lo que ha pasado, una vez y sin alarmas de más."""

from __future__ import annotations

import json
import time
import unittest
from unittest import mock

from tests.apoyo import contenedor, unidad
from timon import bitacora

RESOLUTORES = {
    "nombre": lambda x: x.capitalize(),
    "contenedor": lambda nombre: nombre.split("-")[0] if nombre.startswith(("fotos-", "tienda-", "docs-")) else None,
    "proyecto": lambda proyecto: proyecto if proyecto in ("fotos", "tienda", "docs") else None,
}


class Historia:
    """Una sucesión de lecturas con su hora, como las que hace Timón, guardando el resumen igual que en la base."""

    def __init__(self, fuente: str = "docker") -> None:
        self.fuente = fuente
        self.antes: dict | None = None
        self.inicio = time.time()

    def lee(self, segundo: float, *cosas: dict, **mas: object) -> list[tuple[str, str]]:
        datos = {"contenedores" if self.fuente == "docker" else "unidades": list(cosas), **mas}
        with mock.patch("timon.bitacora.time.time", return_value=self.inicio + segundo):
            resumen, self.eventos = bitacora.detectar(self.fuente, self.antes, datos, RESOLUTORES)
        self.antes = json.loads(json.dumps(resumen))
        return [(e["nivel"], e["texto"]) for e in self.eventos]


class Contenedores(unittest.TestCase):
    def setUp(self) -> None:
        self.h = Historia()
        self.ahora = self.h.inicio

    def fotos(self, servicio: str = "app", **extra: object) -> dict:
        return contenedor(f"fotos-{servicio}-1", "fotos", **{"iniciado": self.ahora - 9999, **extra})

    def test_la_primera_vez_solo_mira(self) -> None:
        self.assertEqual(self.h.lee(0, self.fotos(), self.fotos("db", estado="exited")), [])

    def test_una_actualizacion_es_una_linea(self) -> None:
        # Lo que manda Docker cuando Watchtower cambia la imagen de dos contenedores: parar, quitar y crear cada uno.
        viejo = {"revision": "viejo00"}
        app, worker = self.fotos(**viejo), self.fotos("worker", **viejo)
        nuevo = {"imagen_id": "bbb", "revision": "0123456789", "id": "c2"}
        self.h.lee(0, app, worker)
        for segundo, lectura in (
                (1, [app, self.fotos("worker", **viejo, estado="exited", salud="unhealthy", codigo_salida=137)]),
                (2, [app]),
                (4, [self.fotos(**viejo, estado="exited", salud="unhealthy")]),
                (5, []),
                (6, [self.fotos("worker", **nuevo, iniciado=self.ahora + 6)])):
            self.assertEqual(self.h.lee(segundo, *lectura), [], segundo)
        despues = [self.fotos("worker", **nuevo, iniciado=self.ahora + 6), self.fotos(**nuevo, iniciado=self.ahora + 7, salud="starting")]
        self.assertEqual(self.h.lee(7, *despues), [("ok", "fotos-app-1 y fotos-worker-1 se han actualizado (0123456)")])
        [evento] = self.h.eventos
        self.assertEqual((evento["app"], evento["tipo"], evento["ts"]), ("fotos", "despliegue", self.ahora + 7))
        self.assertEqual(evento["detalle"], {"revision": "0123456789", "anterior": "viejo00"})
        for segundo in (30, 90, 300):
            self.assertEqual(self.h.lee(segundo, *despues), [])

    def test_actualizado_entre_dos_lecturas(self) -> None:
        self.h.lee(0, self.fotos())
        self.assertEqual(self.h.lee(20, self.fotos(imagen_id="bbb", id="c2", iniciado=self.ahora + 9)), [("ok", "fotos-app-1 se ha actualizado")])
        self.assertEqual(self.h.lee(40, self.fotos(imagen_id="bbb", id="c3", iniciado=self.ahora + 30)), [("info", "fotos-app-1 se ha vuelto a crear")])
        self.assertEqual(self.h.lee(60, self.fotos(imagen_id="bbb", id="c3", iniciado=self.ahora + 50)), [("aviso", "fotos-app-1 se ha reiniciado")])

    def test_una_caida_se_cuenta_cuando_no_vuelve(self) -> None:
        self.h.lee(0, self.fotos())
        caido = self.fotos(estado="exited", codigo_salida=1)
        self.assertEqual(self.h.lee(5, caido), [])
        self.assertEqual(self.h.lee(50, caido), [])
        self.assertEqual(self.h.lee(70, caido), [("critico", "fotos-app-1 se ha parado (código 1)")])
        self.assertEqual(self.h.eventos[0]["ts"], self.ahora + 5)  # con la hora a la que se cayó, no a la que se anota
        self.assertEqual(self.h.lee(90, caido), [])
        # Al volver espera a que aguante un rato: así uno que no levanta cabeza no se da por arreglado cada vez.
        en_pie = self.fotos(iniciado=self.ahora + 200)
        self.assertEqual(self.h.lee(201, en_pie), [])
        self.assertEqual(self.h.lee(265, en_pie), [("ok", "fotos-app-1 vuelve a estar en marcha")])
        self.assertEqual(self.h.lee(285, en_pie), [])

    def test_uno_que_se_reinicia_sin_parar_no_llena_la_bitacora(self) -> None:
        self.h.lee(0, self.fotos())
        contado = []
        for vuelta in range(1, 60):  # diez minutos cayéndose y levantándose
            contado += self.h.lee(vuelta * 10, self.fotos(estado="restarting", codigo_salida=1))
            contado += self.h.lee(vuelta * 10 + 5, self.fotos(iniciado=self.ahora + vuelta * 10 + 4))
        self.assertEqual(contado, [("aviso", "fotos-app-1 se ha reiniciado")])
        contado = self.h.lee(700, self.fotos(estado="restarting", codigo_salida=1)) + self.h.lee(765, self.fotos(estado="restarting", codigo_salida=1))
        self.assertEqual(contado, [("critico", "fotos-app-1 se reinicia sin parar")])
        self.assertEqual(self.h.lee(770, self.fotos(iniciado=self.ahora + 769)), [])
        self.assertEqual(self.h.lee(840, self.fotos(estado="restarting", codigo_salida=1)), [])
        self.assertEqual(self.h.lee(910, self.fotos(estado="restarting", codigo_salida=1)), [])

    def test_lo_de_usar_y_tirar_no_se_anota(self) -> None:
        suelto = lambda nombre, **extra: contenedor(nombre, None, politica="no", **extra)
        prueba = lambda s, **extra: contenedor(f"prueba-{s}-1", "prueba", iniciado=self.ahora + 1, **extra)
        self.h.lee(0, self.fotos(), suelto("pruebas-bd"))
        self.assertEqual(self.h.lee(5, self.fotos(), suelto("busy_rosalind"), suelto("pruebas-bd", estado="exited", codigo_salida=137), prueba("app"), prueba("db")), [])
        self.assertEqual(self.h.lee(40, self.fotos(), suelto("busy_rosalind", estado="exited", codigo_salida=1), prueba("app", estado="exited")), [])
        for segundo in (50, 80, 200):
            self.assertEqual(self.h.lee(segundo, self.fotos()), [])
        self.assertEqual(sorted(self.h.antes), ["fotos-app-1"])

    def test_crear_y_quitar_un_proyecto_son_dos_lineas(self) -> None:
        self.h.lee(0, self.fotos())
        tienda = [contenedor(f"tienda-{s}-1", "tienda", iniciado=self.ahora + 5) for s in ("app", "db", "worker", "cola", "backup")]
        contado = []
        for segundo, cuantos in ((5, 2), (6, 5), (30, 5), (66, 5), (90, 5)):
            contado += self.h.lee(segundo, self.fotos(), *tienda[:cuantos])
        self.assertEqual(contado, [("info", "Se han creado 5 contenedores")])
        contado = []
        for segundo, cuantos in ((500, 5), (501, 3), (505, 0), (562, 0), (580, 0), (600, 0)):
            self.h.lee(segundo, self.fotos(), *tienda[:cuantos])
            contado += self.h.eventos
        self.assertEqual([(e["texto"], e["app"], e["detalle"]["contenedores"][0]) for e in contado],
                         [("Se han eliminado 5 contenedores", "tienda", "tienda-app-1")])
        self.assertEqual(sorted(self.h.antes), ["fotos-app-1"])

    def test_tras_apagarse_el_servidor_es_una_linea(self) -> None:
        todos = lambda **extra: [contenedor(f"{p}-{s}-1", p, **extra) for p in ("fotos", "tienda", "docs") for s in ("app", "db")]
        self.h.lee(0, *todos(iniciado=1.0))
        self.assertEqual(self.h.lee(300, *todos(iniciado=self.ahora + 290)), [("aviso", "6 contenedores se han reiniciado")])
        self.assertIsNone(self.h.eventos[0]["app"])

    def test_la_salud(self) -> None:
        self.h.lee(0, self.fotos(salud="healthy"))
        self.assertEqual(self.h.lee(20, self.fotos(salud="unhealthy")), [("critico", "fotos-app-1 no pasa su comprobación de salud")])
        self.assertEqual(self.h.lee(40, self.fotos(salud="unhealthy")), [])
        self.assertEqual(self.h.lee(60, self.fotos(salud="healthy")), [("ok", "fotos-app-1 vuelve a estar sano")])

    def test_una_tarea_que_acaba_bien_no_es_una_caida(self) -> None:
        tarea = lambda **extra: self.fotos("migrar", politica="no", **extra)
        self.h.lee(0, tarea())
        self.h.lee(10, tarea(estado="exited"))
        self.assertEqual(self.h.lee(75, tarea(estado="exited")), [("info", "fotos-migrar-1 ha terminado")])

    def test_sigue_desde_lo_que_guardaba_la_version_anterior(self) -> None:
        viejo = {"estado": "running", "salud": "healthy", "iniciado": self.ahora - 9999, "imagen": "aaa", "revision": None, "codigo": 0}
        self.h.antes = {"fotos-app-1": {**viejo, "proyecto": "fotos"}, "tienda-db-1": {**viejo, "proyecto": "tienda"},
                        "great_hellman": {**viejo, "proyecto": None}}
        self.assertEqual(self.h.lee(0, self.fotos(salud="healthy")), [])
        self.assertEqual(self.h.lee(65, self.fotos(salud="healthy")), [("info", "Se ha eliminado tienda-db-1")])


class Servicios(unittest.TestCase):
    def test_los_que_no_se_vigilan_solo_cuentan_si_fallan(self) -> None:
        h = Historia("systemd")
        self.assertEqual(h.lee(0, unidad("fotos.service")), [])
        self.assertEqual(h.lee(30, unidad("fotos.service"), unidad("nueva.service")), [])
        self.assertEqual(h.lee(60, unidad("fotos.service", activo="failed"), unidad("nueva.service"),
                               unidad("cups.service", usuario=False, activo="failed", propia=False)),
                         [("critico", "fotos.service ha fallado"), ("aviso", "cups.service ha fallado")])
        self.assertEqual(h.lee(90, unidad("fotos.service"), unidad("nueva.service")), [("ok", "fotos.service vuelve a funcionar")])

    def test_una_tarea_que_falla_es_una_linea(self) -> None:
        h = Historia("systemd")
        tarea = lambda **extra: unidad("copia.timer", activa="copia.service", **extra)
        h.lee(0, tarea(ultima=1), unidad("copia.service", activo="inactive"))
        self.assertEqual(h.lee(30, tarea(ultima=2, ultimo_resultado="exit-code"), unidad("copia.service", activo="failed")),
                         [("critico", "copia.service ha fallado")])


class Incidentes(unittest.TestCase):
    def test_incidente_abre_y_cierra(self) -> None:
        def datos(incidente: object) -> dict:
            return {"comprobaciones": [{"clave": "fotos/web", "app": "fotos", "nombre": "web", "detalle": "HTTP 502",
                                        "incidente": incidente}]}
        antes, _ = bitacora.detectar("centinela", None, datos(None), RESOLUTORES)
        antes, eventos = bitacora.detectar("centinela", antes, datos({"id": 3, "inicio": time.time() - 60, "detalle": "HTTP 502"}), RESOLUTORES)
        self.assertEqual(eventos[0]["nivel"], "critico")
        _, eventos = bitacora.detectar("centinela", antes, datos(None), RESOLUTORES)
        self.assertEqual(eventos[0]["nivel"], "ok")
        self.assertIn("vuelve a funcionar", eventos[0]["texto"])


if __name__ == "__main__":
    unittest.main()

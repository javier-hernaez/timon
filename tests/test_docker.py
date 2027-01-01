"""Pruebas de los contenedores, su consumo y las imágenes nuevas, con un Docker y unos registros de mentira."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from timon import atencion, bitacora, config
from timon.almacen import Almacen
from timon.fuentes import docker, imagenes

A, B, C = ("sha256:" + letra * 64 for letra in "abc")


def contenedor(nombre: str, imagen: str, digest: str = A, **extra: Any) -> dict[str, Any]:
    return {"nombre": nombre, "imagen": imagen, "imagen_digest": digest, "estado": "running", "una_vez": False,
            "proyecto": "tienda", "watchtower": False, **extra}


class DockerFalso:
    def __init__(self) -> None:
        self.lista: list[dict[str, Any]] = []
        self.detalles: dict[str, dict[str, Any]] = {}
        self.medidas: dict[str, dict[str, int]] = {}

    def contenedores(self) -> list[dict[str, Any]]:
        return self.lista

    def json(self, ruta: str) -> dict[str, Any]:
        ident = ruta.split("/")[2]
        if ident not in self.detalles:
            raise docker.ErrorDocker("no such image")
        return self.detalles[ident]

    def en_marcha(self) -> list[str]:
        return [*self.medidas, "recien-parado"]

    def medir(self, nombre: str) -> dict[str, int] | None:
        return self.medidas.get(nombre)


class Consumo(unittest.TestCase):
    def setUp(self) -> None:
        self.almacen = Almacen(":memory:")
        self.addCleanup(self.almacen.cerrar)
        self.docker = DockerFalso()
        self.fuente = docker.FuenteConsumo(self.docker, self.almacen, lambda: 16_000)  # type: ignore[arg-type]

    def medir(self, cpu: int, sistema: int, memoria: int = 100, limite: int = 16_000) -> dict[str, Any]:
        self.docker.medidas = {"web": {"cpu": cpu, "sistema": sistema, "memoria": memoria, "limite": limite}}
        return self.fuente.recoger()["contenedores"]["web"]

    def test_cpu_entre_dos_lecturas(self) -> None:
        self.assertEqual(self.medir(1_000, 10_000), {"cpu": None, "memoria": 100, "limite": None})
        self.assertEqual(self.medir(1_250, 11_000, limite=400)["cpu"], 25.0)
        self.assertIsNone(self.medir(10, 12_000)["cpu"])  # se ha reiniciado: el contador vuelve a empezar
        self.assertEqual(self.medir(10, 13_000, limite=400), {"cpu": 0.0, "memoria": 100, "limite": 400})

    def test_historial(self) -> None:
        self.medir(0, 1_000)
        self.medir(100, 2_000, memoria=50)
        self.medir(400, 3_000, memoria=90)
        self.assertEqual(self.almacen.consumos(0, 300)["contenedores"], {})
        self.fuente._guardado -= 301
        self.medir(400, 4_000, memoria=70)
        series = self.almacen.consumos(0, 300)["contenedores"]["web"]
        self.assertAlmostEqual(series["cpu"][0], (10 + 30 + 0) / 3, places=1)
        self.assertEqual(series["memoria"], [90])

    def test_huecos_del_historial(self) -> None:
        self.almacen.guardar_consumo(300, {"web": (1, 10), "db": (2, 20)})
        self.almacen.guardar_consumo(900, {"web": (3, 30)})
        self.assertEqual(self.almacen.consumos(0, 300), {"desde": 300, "paso": 300, "contenedores": {
            "web": {"cpu": [1, None, 3], "memoria": [10, None, 30]},
            "db": {"cpu": [2, None, None], "memoria": [20, None, None]}}})
        self.almacen.limpiar()
        self.assertEqual(self.almacen.consumos(0, 300), {"desde": 0, "paso": 300, "contenedores": {}})

    def test_lectura_de_la_api(self) -> None:
        cliente = docker.ClienteDocker()
        datos = {"cpu_stats": {"cpu_usage": {"total_usage": 7}, "system_cpu_usage": 9},
                 "memory_stats": {"usage": 100, "limit": 500, "stats": {"inactive_file": 30}}}
        with mock.patch.object(cliente, "json", return_value=datos):
            self.assertEqual(cliente.medir("web"), {"cpu": 7, "sistema": 9, "memoria": 70, "limite": 500})
        with mock.patch.object(cliente, "json", return_value={"cpu_stats": {}, "memory_stats": {}}):
            self.assertIsNone(cliente.medir("web"))
        with mock.patch.object(cliente, "json", side_effect=docker.ErrorDocker("no such container")):
            self.assertIsNone(cliente.medir("web"))


def _de_la_api(nombre: str, etiquetas: dict[str, str]) -> dict[str, Any]:
    etiquetas = {f"com.docker.compose.{k}": v for k, v in etiquetas.items()}
    return docker._contenedor({"Id": "0" * 64, "Names": [f"/{nombre}"], "Labels": etiquetas},
                              {"State": {"Status": "running"}, "Config": {"Image": "img"}, "Image": A})


class DeUsarYTirar(unittest.TestCase):
    def test_los_que_se_van_solos(self) -> None:
        def una_vez(etiquetas: dict[str, str]) -> bool:
            return docker._contenedor({"Id": "0" * 64, "Names": ["/x"], "Labels": etiquetas}, {})["una_vez"]

        self.assertFalse(una_vez({"com.docker.compose.project": "fotos", "com.docker.compose.oneoff": "False"}))
        self.assertTrue(una_vez({"com.docker.compose.project": "fotos", "com.docker.compose.oneoff": "True"}))
        self.assertTrue(una_vez({"com.docker.compose.project": "simulacro-fotos", "simulacro": "restauracion"}))


class EtiquetasPerdidas(unittest.TestCase):
    """Watchtower quita las etiquetas de Compose si iban dentro de la imagen vieja."""

    def test_vuelve_a_su_proyecto(self) -> None:
        def leer(*contenedores: dict[str, Any]) -> list[tuple[Any, ...]]:
            docker._devolver_a_su_proyecto(lista := list(contenedores))
            return [(c["nombre"], c["proyecto"], c["servicio"], c["perdido"]) for c in lista]

        def de(carpeta: str) -> dict[str, str]:
            return {"project.working_dir": carpeta, "project.config_files": f"{carpeta}/docker-compose.yml"}

        db = _de_la_api("fotos-db-1", {**de("/srv/Fotos/deploy"), "project": "fotos", "service": "db"})
        self.assertEqual(leer(db, _de_la_api("fotos-app-1", de("/srv/Fotos/deploy")),
                              _de_la_api("fotos-cola-lenta-1", {**de("/srv/Fotos/deploy"), "service": "cola-lenta"}),
                              _de_la_api("mi-fotos", de("/srv/Fotos/deploy"))),
                         [("fotos-db-1", "fotos", "db", False), ("fotos-app-1", "fotos", "app", True),
                          ("fotos-cola-lenta-1", "fotos", "cola-lenta", True), ("mi-fotos", "fotos", None, True)])
        # Sin ningún compañero que lo diga, por su nombre o por el de la carpeta.
        self.assertEqual(leer(_de_la_api("tienda-app-1", de("/srv/deploy")), _de_la_api("radio", de("/srv/Radio"))),
                         [("tienda-app-1", "tienda", "app", True), ("radio", "radio", None, True)])
        # Los que no son de Compose se quedan sueltos.
        self.assertEqual(leer(_de_la_api("busy_rosalind", {})), [("busy_rosalind", None, None, False)])


class ServiciosQueFaltan(unittest.TestCase):
    def test_un_servicio_sin_contenedor(self) -> None:
        carpeta = self.enterContext(tempfile.TemporaryDirectory())
        Path(carpeta, "docker-compose.yml").touch()
        de = {"project": "fotos", "project.working_dir": carpeta, "project.config_files": f"{carpeta}/docker-compose.yml"}
        cliente = mock.Mock()
        fuente = docker.FuenteCompose(cliente)

        def leer(*contenedores: dict[str, Any]) -> list[str]:
            cliente.contenedores.return_value = list(contenedores)
            return fuente.recoger()["proyectos"]["fotos"]["faltan"]

        app, worker = (_de_la_api(f"fotos-{s}-1", {**de, "service": s}) for s in ("app", "worker"))
        with mock.patch.object(docker, "hashes_compose", return_value={"app": "1", "worker": "2"}):
            self.assertEqual(leer(app, worker), [])
            self.assertEqual(leer(app), [])             # puede estar actualizándose
            self.assertEqual(leer(app), ["worker"])
            self.assertEqual(leer(app, worker), [])
            leer(app)
            # Un contenedor del proyecto del que no se sabe el servicio puede ser el que falta.
            self.assertEqual(leer(app, {**worker, "servicio": None}), [])

    def test_en_la_bitacora(self) -> None:
        def datos(desfasados: list[str], faltan: list[str]) -> dict[str, Any]:
            return {"proyectos": {"fotos": {"desfasados": desfasados, "faltan": faltan}}}

        def eventos(antes: dict[str, Any] | None, ahora: dict[str, Any]) -> tuple[dict[str, Any], list[tuple[str, str]]]:
            resumen, lista = bitacora.detectar("compose", antes, ahora, {"proyecto": lambda p: p})
            return resumen, [(e["nivel"], e["texto"]) for e in lista]

        antes, _ = eventos(None, datos([], []))
        antes, lista = eventos(antes, datos([], ["worker"]))
        self.assertEqual(lista, [("critico", "fotos: falta worker, que está en el docker-compose.yml")])
        antes, lista = eventos(antes, datos(["fotos-app-1"], ["worker"]))
        self.assertEqual(lista, [("aviso", "fotos: el docker-compose.yml ha cambiado y falta aplicarlo")])
        self.assertEqual(eventos(antes, datos([], []))[1], [("ok", "fotos: ya no falta worker"), ("ok", "fotos: compose aplicado")])


class Imagenes(unittest.TestCase):
    def setUp(self) -> None:
        self.almacen = Almacen(":memory:")
        self.addCleanup(self.almacen.cerrar)
        self.docker = DockerFalso()
        self.registro: dict[tuple[str, str, str], Any] = {}
        self.preguntas: list[str] = []

    def consultar(self, *clave: str) -> str:
        self.preguntas.append(clave[1])
        respuesta = self.registro[clave]  # type: ignore[index]
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    def recoger(self) -> dict[str, dict[str, Any]]:
        fuente = imagenes.FuenteImagenes(self.docker, self.almacen, self.consultar)  # type: ignore[arg-type]
        return {i["imagen"]: i for i in fuente.recoger()["imagenes"]}

    def test_analizar(self) -> None:
        hub = "registry-1.docker.io"
        casos = {
            "postgres:17-alpine": (hub, "library/postgres", "17-alpine"),
            "postgres": (hub, "library/postgres", "latest"),
            "ana/tienda:1.2": (hub, "ana/tienda", "1.2"),
            "docker.io/ana/tienda": (hub, "ana/tienda", "latest"),
            "ghcr.io/ana/tienda:latest": ("ghcr.io", "ana/tienda", "latest"),
            "registro.casa:5000/tienda:2": ("registro.casa:5000", "tienda", "2"),
            f"postgres:17@{A}": (hub, "library/postgres", "17"),
            f"postgres@{A}": None,  # sin etiqueta no hay nada que seguir
            "localhost:5000/tienda:2": None,
            "tienda:local": None,
            "3540c0362c80": None,  # un identificador, no un nombre
            "Mal Nombre": None,
            "": None,
        }
        for texto, esperado in casos.items():
            with self.subTest(texto):
                self.assertEqual(imagenes.analizar(texto), esperado)

    def test_compara_cada_contenedor_con_el_registro(self) -> None:
        self.docker.lista = [
            contenedor("db-1", "postgres:17", A), contenedor("db-2", "postgres:17", B),
            contenedor("web", "ghcr.io/ana/web:latest", C), contenedor("parado", "redis:8", estado="exited"),
            contenedor("propia", "tienda-app:latest", C)]
        self.docker.detalles = {
            A: {"RepoDigests": [], "Config": {"Labels": None}},
            B: {"RepoDigests": [f"postgres@{B}"]},
            C: {"RepoDigests": [], "Config": {"Labels": {"com.docker.compose.project": "tienda"}}}}
        self.registro = {("registry-1.docker.io", "library/postgres", "17"): B}
        datos = self.recoger()
        # Lo construido en el equipo no se pregunta fuera, ni lo que está parado.
        self.assertEqual(self.preguntas, ["library/postgres"])
        self.assertEqual(datos["postgres:17"]["estado"], "nueva")
        self.assertEqual(datos["postgres:17"]["viejos"], ["db-1"])

    def test_recuerda_desde_cuando_y_aguanta_un_fallo_del_registro(self) -> None:
        clave = ("registry-1.docker.io", "library/postgres", "17")
        self.docker.lista = [contenedor("db", "postgres:17", A)]
        self.registro = {clave: B}
        self.recoger()
        self.almacen.recordar("imagenes", {"postgres:17": {"digest": B, "desde": 1000}})
        self.assertEqual(self.recoger()["postgres:17"]["desde"], 1000)
        self.registro[clave] = imagenes.ErrorRegistro("no responde")
        datos = self.recoger()["postgres:17"]
        self.assertEqual((datos["estado"], datos["desde"], datos["detalle"]), ("nueva", 1000, "no responde"))
        self.registro[clave] = C  # otra versión más: vuelve a contar
        self.assertGreater(self.recoger()["postgres:17"]["desde"], 1000)
        self.registro[clave] = imagenes.SinAcceso("privada")
        self.assertEqual(self.recoger()["postgres:17"]["estado"], "sin_acceso")

    def test_no_repite_la_consulta_enseguida(self) -> None:
        self.docker.lista = [contenedor("db", "postgres:17", A)]
        self.registro = {("registry-1.docker.io", "library/postgres", "17"): A}
        fuente = imagenes.FuenteImagenes(self.docker, self.almacen, self.consultar)  # type: ignore[arg-type]
        self.assertEqual(fuente.recoger(), fuente.recoger())
        self.assertEqual(len(self.preguntas), 1)

    def test_permiso_anonimo(self) -> None:
        reto = 'Bearer realm="https://auth.ejemplo/token",service="registro",scope="repository:ana/web:pull"'
        pedidos = []

        def pedir(metodo: str, servidor: str, ruta: str, cabeceras: dict[str, str]) -> tuple[int, dict[str, str], bytes]:
            pedidos.append((metodo, servidor, ruta.partition("?")[0]))
            if servidor == "auth.ejemplo":
                self.assertIn("scope=repository%3Aana%2Fweb%3Apull", ruta)
                return 200, {}, b'{"token": "x"}'
            if cabeceras.get("Authorization") == "Bearer x":
                return 200, {"Docker-Content-Digest": B}, b""
            return 401, {"WWW-Authenticate": reto}, b""

        with mock.patch.object(imagenes, "_pedir", pedir):
            self.assertEqual(imagenes.digest_actual("ghcr.io", "ana/web", "latest"), B)
        self.assertEqual(pedidos, [("HEAD", "ghcr.io", "/v2/ana/web/manifests/latest"), ("GET", "auth.ejemplo", "/token"),
                                   ("HEAD", "ghcr.io", "/v2/ana/web/manifests/latest")])

    def test_respuestas_raras_del_registro(self) -> None:
        for respuesta, error in (
            ((401, {"WWW-Authenticate": 'Bearer realm="http://sin-cifrar/token"'}, b""), imagenes.SinAcceso),
            ((401, {}, b""), imagenes.SinAcceso),
            ((404, {}, b""), imagenes.SinAcceso),
            ((429, {}, b""), imagenes.ErrorRegistro),
            ((200, {"Docker-Content-Digest": "cualquier cosa"}, b""), imagenes.ErrorRegistro),
        ):
            with self.subTest(respuesta), mock.patch.object(imagenes, "_pedir", return_value=respuesta):
                with self.assertRaises(error):
                    imagenes.digest_actual("ghcr.io", "ana/web", "latest")


class Avisos(unittest.TestCase):
    def avisos(self, **fuentes: Any) -> dict[str, dict[str, Any]]:
        contexto = atencion.Contexto(config.desde_dict({}), [{"id": "tienda", "nombre": "Tienda", "contenedores": ["web", "db"]}],
                                     {nombre: {"datos": datos} for nombre, datos in fuentes.items()})
        return {a["id"]: a for a in [*atencion._consumo(contexto), *atencion._imagenes(contexto)]}

    def test_memoria_casi_llena(self) -> None:
        avisos = self.avisos(consumo={"contenedores": {
            "web": {"cpu": 1, "memoria": 95, "limite": 100}, "db": {"cpu": 1, "memoria": 95, "limite": None}}})
        self.assertEqual(list(avisos), ["memoria:web"])
        self.assertEqual(avisos["memoria:web"]["app"], "tienda")

    def test_imagenes_nuevas(self) -> None:
        ahora = time.time()
        contenedores = [contenedor("db", "postgres:17"), contenedor("web", "ana/web", watchtower=True)]

        def imagen(nombre: str, viejo: str, desde: float) -> dict[str, Any]:
            return {"imagen": nombre, "estado": "nueva", "viejos": [viejo, "ya-no-existe"], "desde": desde, "detalle": None}

        recientes = {"imagenes": [imagen("postgres:17", "db", ahora - 60), imagen("ana/web", "web", ahora - 60)]}
        avisos = self.avisos(docker={"contenedores": contenedores}, imagenes=recientes)
        # Lo que lleva Watchtower tiene un día de margen para actualizarse solo.
        self.assertEqual(list(avisos), ["docker:imagenes"])
        self.assertEqual(avisos["docker:imagenes"]["detalle"], "postgres:17 (db).")
        atrasada = {"imagenes": [imagen("ana/web", "web", ahora - 2 * 86400)]}
        avisos = self.avisos(docker={"contenedores": contenedores}, imagenes=atrasada)
        self.assertEqual(list(avisos), ["imagen:ana/web"])
        self.assertEqual(avisos["imagen:ana/web"]["nivel"], "aviso")


if __name__ == "__main__":
    unittest.main()

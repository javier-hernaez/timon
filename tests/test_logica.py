"""Pruebas de la lógica pura: configuración, git, pendientes, catálogo y avisos."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from unittest import mock

from tests.apoyo import contenedor, unidad
from timon import atencion, catalogo, config
from timon.almacen import ESQUEMA, Almacen
from timon.equipo import Equipo
from timon.fuentes import Fuente, git
from timon.nucleo import Timon
from timon.pendientes import Pendientes, _pascua, analizar
from timon.seguridad import (
    MINIMO_CLAUDE,
    MINIMO_PANEL,
    ErrorGuardia,
    GuardiaClaude,
    Limitador,
    Saturado,
    Sesiones,
    cifrar_clave,
    comprobar_clave,
    generar_clave,
    guardar_clave,
    huella,
    leer_clave,
    problemas_clave,
)
from timon.textos import lista_y

APPS = [{"id": "tienda", "nombre": "Tienda"}, {"id": "panel-casa", "nombre": "panel-casa"},
        {"id": "copias", "nombre": "Copias de seguridad"}]


class Configuracion(unittest.TestCase):
    def test_sin_fichero_usa_valores_por_defecto(self) -> None:
        cfg = config.desde_dict({})
        self.assertEqual((cfg.host, cfg.puerto), ("127.0.0.1", 8040))
        self.assertEqual(cfg.fetch_minutos, 30)
        self.assertTrue(cfg.github)

    def test_apps_y_errores(self) -> None:
        cfg = config.desde_dict({"general": {"escuchar": "0.0.0.0:9000"},
                                 "app": [{"id": "web", "url": "https://ejemplo.com/", "color": "#112233", "favorita": True}],
                                 "unidad": {"x.service": {"aviso": "cuidado"}}})
        self.assertEqual(cfg.puerto, 9000)
        self.assertEqual(cfg.apps[0].url, "https://ejemplo.com")
        self.assertEqual(cfg.avisos_unidades["x.service"], "cuidado")
        for malo in ({"app": [{"id": "Mal Id"}]}, {"app": [{"id": "a", "url": "ftp://x"}]},
                     {"app": [{"id": "a"}, {"id": "a"}]}, {"general": {"escuchar": "sin-puerto"}},
                     {"app": [{"id": "a", "color": "rojo"}]}):
            with self.assertRaises(config.ErrorConfig):
                config.desde_dict(malo)


class Git(unittest.TestCase):
    def test_analizar_porcelain(self) -> None:
        salida = "\0".join([
            "# branch.oid abc", "# branch.head main", "# branch.upstream origin/main", "# branch.ab +2 -1", "# stash 3",
            "1 .M N... 100644 100644 100644 aaa bbb fichero con espacios.py",
            "2 R. N... 100644 100644 100644 aaa bbb R100 nuevo.txt", "viejo.txt",
            "u UU N... 100644 100644 100644 100644 a b c conflicto.py",
            "? carpeta/", "",
        ])
        datos = git.analizar_estado(salida)
        self.assertEqual(datos["rama"]["delante"], 2)
        self.assertEqual(datos["rama"]["detras"], 1)
        self.assertEqual(datos["stash"], 3)
        rutas = [f["ruta"] for f in datos["ficheros"]]
        self.assertEqual(rutas, ["fichero con espacios.py", "nuevo.txt", "conflicto.py", "carpeta/"])
        self.assertEqual(datos["ficheros"][1]["origen"], "viejo.txt")
        self.assertEqual(datos["ficheros"][2]["tipo"], "conflicto")
        self.assertTrue(datos["ficheros"][3]["carpeta"])

    def test_slug_y_credenciales(self) -> None:
        self.assertEqual(git.slug_github("https://github.com/ana/tienda.git"), "ana/tienda")
        self.assertEqual(git.slug_github("git@github.com:ana/tienda.git"), "ana/tienda")
        self.assertIsNone(git.slug_github("https://gitlab.com/ana/tienda"))
        self.assertEqual(git._sin_credenciales("https://ana:ghp_secreto@github.com/ana/t.git"), "https://github.com/ana/t.git")

    def test_repo_real_con_remoto(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ejecutar = lambda *a, cwd=base: subprocess.run(a, cwd=cwd, check=True, capture_output=True)
            entorno = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
            os.environ.update(entorno)
            ejecutar("git", "init", "-q", "--bare", "-b", "main", "remoto.git")
            ejecutar("git", "clone", "-q", "remoto.git", "repo")
            repo = base / "repo"
            (repo / "a.txt").write_text("a\n")
            ejecutar("git", "add", ".", cwd=repo)
            ejecutar("git", "commit", "-qm", "primero", cwd=repo)
            ejecutar("git", "push", "-q", "-u", "origin", "main", cwd=repo)
            (repo / "a.txt").write_text("b\n")
            ejecutar("git", "commit", "-qam", "segundo", cwd=repo)
            (repo / "nuevo.txt").write_text("x\n")
            datos = git.estado_repo(repo)
            self.assertEqual(datos["rama"], "main")
            self.assertEqual(datos["delante"], 1)
            self.assertEqual(datos["commits_sin_subir"][0]["asunto"], "segundo")
            self.assertEqual(datos["cambios"]["nuevos"], 1)
            self.assertFalse(datos["sin_remoto"])
            self.assertIn("nuevo.txt", git.contenido_nuevo(repo, "nuevo.txt")["diff"])
            with self.assertRaises(ValueError):
                git.contenido_nuevo(repo, "../remoto.git/config")
            self.assertEqual(git.descubrir(base), [repo])

            # Un worktree en uso no es noticia; uno que lleva semanas sin tocar, sí.
            ejecutar("git", "worktree", "add", "-qb", "feature/idea", str(base / "idea"), cwd=repo)
            [worktree] = git.estado_repo(repo)["worktrees"]
            self.assertEqual((worktree["rama"], worktree["ruta"]), ("feature/idea", str(base / "idea")))
            self.assertAlmostEqual(worktree["ts"], time.time(), delta=60)
            (base / "idea").rename(base / "movido")
            self.assertIsNone(git.estado_repo(repo)["worktrees"][0]["ts"])


class EscrituraRapida(unittest.TestCase):
    hoy = date(2026, 12, 3)  # jueves

    def test_etiqueta_prioridad_y_fecha(self) -> None:
        r = analizar("Subir la tienda a GitHub #tienda !alta mañana", APPS, self.hoy)
        self.assertEqual(r, {"titulo": "Subir la tienda a GitHub", "app": "tienda", "prioridad": 1, "vence": "2026-12-04"})

    def test_fechas(self) -> None:
        casos = {"x el viernes": "2026-12-04", "x el jueves": "2026-12-10", "x para el 15/12": "2026-12-15",
                 "x el 2/1": "2027-01-02", "x en 3 días": "2026-12-06", "x la semana que viene": "2026-12-07",
                 "x pasado mañana": "2026-12-05", "x hoy": "2026-12-03"}
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                r = analizar(texto, APPS, self.hoy)
                self.assertEqual(r["vence"], esperado)
                self.assertEqual(r["titulo"], "X")

    def test_lo_que_parece_una_fecha_y_no_lo_es(self) -> None:
        for texto in ("Llamar por la mañana", "Regar cada mañana", "Comprar 3/4 de madera", "Echar 1/2 kilo de harina",
                      "Soporte 24/7", "Cita a las 10-12", "Llamar a Domingo", "Abre de lunes a viernes", "Probar el 31/2",
                      "Revisar 1/1/99999", "Revisar 10/12/123"):
            with self.subTest(texto=texto):
                r = analizar(texto, APPS, self.hoy)
                self.assertEqual((r["titulo"], r["vence"]), (texto, None))

    def test_la_fecha_buena_entre_las_que_no_lo_son(self) -> None:
        casos = {"Llamar mañana por la mañana": ("Llamar por la mañana", "2026-12-04"),
                 "Comprar 3/4 de madera para el 15/12": ("Comprar 3/4 de madera", "2026-12-15"),
                 "Pagar antes del 3/4 de Ana": ("Pagar de Ana", "2027-04-03"),
                 "Entregar 2027-02-03": ("Entregar", "2027-02-03"),
                 "Entregar el 15-12": ("Entregar", "2026-12-15"),
                 "Entregar 15-12-26": ("Entregar", "2026-12-15"),
                 "Cumple de Ana el 29/2": ("Cumple de Ana", "2028-02-29"),
                 # quitar la fecha dejaría la frase a medias
                 "Preparar la reunión del lunes": ("Preparar la reunión del lunes", "2026-12-07"),
                 "Sacar la basura los martes": ("Sacar la basura los martes", "2026-12-08"),
                 "Terminar este viernes": ("Terminar", "2026-12-04")}
        for texto, (titulo, vence) in casos.items():
            with self.subTest(texto=texto):
                r = analizar(texto, APPS, self.hoy)
                self.assertEqual((r["titulo"], r["vence"]), (titulo, vence))

    def test_dias_de_semana_santa(self) -> None:
        casos = {"Billetes para Viernes Santo": "2027-03-26", "Palma el Domingo de Ramos": "2027-03-21",
                 "Mona el lunes de Pascua": "2027-03-29", "Disfraz martes de carnaval": "2027-02-09"}
        for texto, vence in casos.items():
            with self.subTest(texto=texto):
                r = analizar(texto, APPS, self.hoy)
                self.assertEqual((r["titulo"], r["vence"]), (texto, vence))
        self.assertEqual([_pascua(a).isoformat() for a in (2024, 2025, 2026, 2027, 2038)],
                         ["2024-03-31", "2025-04-20", "2026-04-05", "2027-03-28", "2038-04-25"])

    def test_etiqueta_por_prefijo_y_desconocida(self) -> None:
        self.assertEqual(analizar("probar #panel", APPS, self.hoy)["app"], "panel-casa")
        r = analizar("algo #nadaquever", APPS, self.hoy)
        self.assertIsNone(r["app"])
        self.assertIn("#nadaquever", r["titulo"])

    def test_crud(self) -> None:
        almacen = Almacen(":memory:")
        self.addCleanup(almacen.cerrar)
        pendientes = Pendientes(almacen)
        tarea = pendientes.crear({"titulo": "Hola", "vence": "2026-12-24"})
        self.assertEqual(tarea["vence"], "2026-12-24")
        self.assertEqual(pendientes.cambiar(tarea["id"], {"hecho": True})["hecho"] is not None, True)
        self.assertEqual(pendientes.abiertos(), [])
        self.assertTrue(pendientes.borrar(tarea["id"]))


class Seguridad(unittest.TestCase):
    def test_clave(self) -> None:
        guardada = cifrar_clave("una clave larga")
        self.assertTrue(comprobar_clave("una clave larga", guardada))
        self.assertFalse(comprobar_clave("otra", guardada))
        self.assertFalse(comprobar_clave("x", "basura"))

    def test_sesiones_y_limitador(self) -> None:
        almacen = Almacen(":memory:")
        self.addCleanup(almacen.cerrar)
        sesiones = Sesiones(almacen)
        token = sesiones.crear()
        self.assertTrue(sesiones.valida(token))
        self.assertFalse(sesiones.valida("inventado"))
        sesiones.cerrar(token)
        self.assertFalse(sesiones.valida(token))
        limitador = Limitador(almacen)
        for _ in range(5):
            self.assertEqual(limitador.intentar("1.2.3.4"), 0)
        self.assertGreater(limitador.intentar("1.2.3.4"), 0)
        self.assertEqual(limitador.intentar("5.6.7.8"), 0)
        limitador.exito("1.2.3.4")
        self.assertEqual(limitador.intentar("1.2.3.4"), 0)

    def test_muchos_intentos_a_la_vez_no_se_cuelan(self) -> None:
        almacen = Almacen(":memory:")
        self.addCleanup(almacen.cerrar)
        limitador = Limitador(almacen)
        with ThreadPoolExecutor(max_workers=20) as hilos:
            esperas = list(hilos.map(lambda _: limitador.intentar("1.2.3.4"), range(60)))
        self.assertEqual(sum(1 for e in esperas if not e), 5)

    def test_solo_se_comprueban_dos_claves_a_la_vez(self) -> None:
        from timon import seguridad

        ocupadas = mock.Mock(spec=threading.BoundedSemaphore())
        ocupadas.acquire.return_value = False
        with mock.patch.object(seguridad, "_PLAZAS", ocupadas), self.assertRaises(Saturado):
            comprobar_clave("x", "scrypt$16384$8$1$" + "00" * 16 + "$" + "00" * 32)
        ocupadas.release.assert_not_called()

    def test_una_sesion_que_aparece_en_otro_pais(self) -> None:
        almacen = Almacen(":memory:")
        self.addCleanup(almacen.cerrar)
        sesiones = Sesiones(almacen)
        token = sesiones.crear(paises={"ES"})
        self.assertEqual([sesiones.situacion(token, p) for p in ("ES", "", "US", "ES")], ["abierta", "abierta", "otro_pais", "abierta"])
        nueva = sesiones.crear(paises=sesiones.paises(token) | {"US"})
        self.assertEqual([sesiones.situacion(nueva, p) for p in ("ES", "US", "NL")], ["abierta", "abierta", "otro_pais"])
        # Las de antes de saber el país no se cierran por eso.
        self.assertEqual(sesiones.situacion(sesiones.crear(), "US"), "abierta")

    def test_sesion_caduca_sin_uso_y_a_los_30_dias(self) -> None:
        almacen = Almacen(":memory:")
        self.addCleanup(almacen.cerrar)
        sesiones = Sesiones(almacen)
        token = sesiones.crear("navegador", "1.2.3.4")
        ahora = int(time.time())
        almacen.ejecutar("UPDATE sesiones SET caduca = ? WHERE huella = ?", (ahora - 1, huella(token)))
        self.assertFalse(sesiones.valida(token))
        token = sesiones.crear()
        almacen.ejecutar("UPDATE sesiones SET creada = ?, caduca = ? WHERE huella = ?", (ahora - 31 * 86400, ahora + 3600, huella(token)))
        self.assertFalse(sesiones.valida(token))
        self.assertEqual(sesiones.cerrar_todas(), 1)  # la caducada se borró al crear la segunda

    def test_claves_exigentes(self) -> None:
        for mala in ("corta", "a" * 30, "abcdefghijklmnopqrstuvwxyz", "MiPasswordDeTimonLarga2026!", " espacio-delante-y-larga-123"):
            self.assertTrue(problemas_clave(mala, MINIMO_CLAUDE), mala)
        for buena in ("caballo grapa batería correcta luna", "K7#pz-Q2m!x9-Lr4w&b8"):
            self.assertEqual(problemas_clave(buena, MINIMO_CLAUDE), [], buena)
        self.assertEqual(problemas_clave("mi gato duerme al sol", MINIMO_PANEL), [])
        generadas = {generar_clave() for _ in range(20)}
        self.assertEqual(len(generadas), 20)
        self.assertTrue(all(len(c) == 35 and not problemas_clave(c, MINIMO_CLAUDE) for c in generadas))

    def test_fichero_de_clave(self) -> None:
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "clave"
            self.assertIsNone(leer_clave(ruta))
            guardar_clave(ruta, "una clave cualquiera")
            self.assertEqual(ruta.stat().st_mode & 0o777, 0o600)
            ruta.chmod(0o644)
            self.assertTrue(comprobar_clave("una clave cualquiera", leer_clave(ruta) or ""))
            self.assertEqual(ruta.stat().st_mode & 0o777, 0o600)  # se cierran los permisos al leerla

    def test_guardia_de_claude(self) -> None:
        almacen = Almacen(":memory:")
        self.addCleanup(almacen.cerrar)
        with tempfile.TemporaryDirectory() as carpeta:
            fichero = Path(carpeta) / "clave-claude"
            guardia = GuardiaClaude(almacen, fichero)
            token = Sesiones(almacen).crear()
            with self.assertRaises(ErrorGuardia) as sin_clave:
                guardia.autorizar(token, "lo-que-sea", "1.2.3.4", 5)
            self.assertEqual(sin_clave.exception.estado, 403)
            guardar_clave(fichero, "la clave buena de claude")
            guardia.autorizar(token, "la clave buena de claude", "1.2.3.4", 5)
            self.assertGreater(guardia.restante(token), 290)
            guardia.autorizar(token, None, "1.2.3.4", 5)  # desbloqueada: no la vuelve a pedir
            guardia.bloquear_sesiones()
            with self.assertRaises(ErrorGuardia):
                guardia.autorizar(token, None, "1.2.3.4", 5)
            for _ in range(3):
                with self.assertRaises(ErrorGuardia) as mala:
                    guardia.autorizar(token, "otra", "1.2.3.4", 5)
                self.assertTrue(mala.exception.cerrar_sesion)
            with self.assertRaises(ErrorGuardia) as bloqueada:
                guardia.autorizar(token, "la clave buena de claude", "1.2.3.4", 5)
            self.assertEqual(bloqueada.exception.estado, 423)
            # Cinco fallos en un día: bloqueada hasta poner otra clave en la terminal.
            ayer = int(time.time()) - 7200
            almacen.ejecutar("UPDATE intentos_claude SET ts = ?", (ayer,))
            almacen.ejecutar("INSERT INTO intentos_claude (ip, ts) VALUES ('5.6.7.8', ?), ('5.6.7.8', ?)", (ayer, ayer))
            self.assertEqual(guardia.bloqueo(), (True, 0))
            guardia.reiniciar()
            self.assertEqual(guardia.bloqueo(), (False, 0))
            guardia.autorizar(token, "la clave buena de claude", "1.2.3.4", 0)
            self.assertEqual(guardia.restante(token), 0)  # desbloqueo_minutos = 0: la pide siempre


class BaseDeDatos(unittest.TestCase):
    def test_se_pone_al_dia_sin_perder_nada_mas_que_el_ruido(self) -> None:
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "timon.db"
            vieja = sqlite3.connect(ruta)  # como la deja la 1.2
            for paso in ESQUEMA[:3]:
                vieja.executescript(paso)
            vieja.execute("PRAGMA user_version = 3")
            vieja.executemany("INSERT INTO bitacora (ts, nivel, tipo, texto) VALUES (1, 'critico', ?, ?)",
                              [("contenedor", "busy_rosalind se ha parado"), ("caida", "Fotos: falla «web»"), ("copia", "Copia hecha")])
            vieja.execute("INSERT INTO pendientes (titulo, creado) VALUES ('Renovar el dominio', 1)")
            vieja.commit()
            vieja.close()
            almacen = Almacen(ruta)
            self.addCleanup(almacen.cerrar)
            self.assertEqual(almacen.uno("PRAGMA user_version"), {"user_version": len(ESQUEMA)})
            self.assertEqual([e["texto"] for e in almacen.bitacora()], ["Copia hecha", "Fotos: falla «web»"])
            self.assertEqual(almacen.uno("SELECT titulo FROM pendientes"), {"titulo": "Renovar el dominio"})
            self.assertEqual(ruta.stat().st_mode & 0o777, 0o600)


class Parada(unittest.TestCase):
    def test_parar_con_una_fuente_a_medias_no_deja_errores(self) -> None:
        empezada, seguir = threading.Event(), threading.Event()

        class Lenta(Fuente):
            nombre = "docker"

            def __init__(self, mal: bool) -> None:
                self.mal = mal

            def recoger(self) -> dict[str, object]:
                empezada.set()
                seguir.wait(5)
                if self.mal:
                    raise OSError("se ha ido")
                return {"contenedores": [contenedor("tienda-app-1")]}

        for mal in (False, True):
            with self.subTest(mal=mal), self.assertNoLogs("timon", "WARNING"):
                empezada.clear()
                seguir.clear()
                almacen = Almacen(":memory:")
                timon = Timon(config.desde_dict({"claude": {"orden": "/bin/true"}}), almacen, fuentes=[Lenta(mal)], equipo=mock.Mock(spec=Equipo))
                timon.planificador.iniciar()
                self.assertTrue(empezada.wait(5))
                timon.parar()
                almacen.cerrar()
                seguir.set()
                timon.planificador._hilos.shutdown(wait=True)


class Catalogo(unittest.TestCase):
    def test_junta_centinela_docker_y_repos(self) -> None:
        centinela = {"fotos": {"id": "fotos", "nombre": "Fotos", "grupo": "Aplicaciones", "descripcion": None,
                               "comprobaciones": [{"tipo": "http", "url": "https://fotos.ejemplo.com/salud", "nombre": "acceso público"},
                                                  {"tipo": "docker", "proyecto": "fotos"}]}}
        contenedores = [contenedor("fotos-app-1", "fotos"), contenedor("otra-1", "otra")]
        repos = [{"nombre": "Fotos", "ruta": "/proyectos/fotos"}, {"nombre": "notas", "ruta": "/proyectos/notas"}]
        cfg = config.desde_dict({"app": [{"id": "otra", "nombre": "La otra", "favorita": True}]})
        apps = {a["id"]: a for a in catalogo.construir(cfg, centinela, contenedores, repos, [])}
        self.assertEqual(apps["fotos"]["url"], "https://fotos.ejemplo.com")
        self.assertEqual(apps["fotos"]["local"], "http://127.0.0.1:8010")
        self.assertEqual(apps["fotos"]["repo"], "Fotos")
        self.assertEqual(apps["fotos"]["contenedores"], ["fotos-app-1"])
        self.assertEqual(apps["otra"]["nombre"], "La otra")
        self.assertTrue(apps["otra"]["favorita"])
        self.assertEqual(apps["notas"]["grupo"], "Proyectos")


    def test_timon_se_reconoce_entre_por_donde_se_entre(self) -> None:
        cfg = config.desde_dict({"general": {"escuchar": "127.0.0.1:8040", "dominios": ["timon.ejemplo.com"]}})
        es = lambda **app: catalogo.es_el_panel(app, cfg)
        self.assertTrue(es(url="https://timon.ejemplo.com", local=None))
        self.assertTrue(es(url=None, local="http://localhost:8040"))
        self.assertFalse(es(url="https://fotos.ejemplo.com", local="http://127.0.0.1:8010"))
        self.assertFalse(es(url=None, local="http://192.168.1.20:8040"))  # el mismo puerto en otro equipo
        self.assertFalse(es(url=None, local="http://127.0.0.1:99999"))
        self.assertFalse(es(url=None, local=None))


class Atencion(unittest.TestCase):
    def contexto(self, **fuentes: object) -> atencion.Contexto:
        apps = [{"id": "fotos", "nombre": "Fotos", "centinela": "fotos", "repo": "Fotos", "contenedores": ["fotos-app-1"],
                 "unidades": [], "docker": "fotos"}]
        return atencion.Contexto(config.desde_dict({}), apps,
                                 {k: {"datos": v, "error": None, "ts": time.time()} for k, v in fuentes.items()})

    def test_caida_de_centinela_absorbe_la_delcontenedor(self) -> None:
        ctx = self.contexto(
            docker={"contenedores": [contenedor("fotos-app-1", "fotos", estado="exited", codigo_salida=137,
                                                 terminado=time.time() - 120)]},
            centinela={"ultima_ronda": time.time(), "comprobaciones": [
                {"clave": "fotos/contenedores", "app": "fotos", "nombre": "contenedores", "ok": False, "ts": time.time(),
                 "detalle": "1 parado", "incidente": {"id": 1, "inicio": time.time() - 100, "detalle": "1 parado"}}]})
        avisos = atencion.calcular(ctx)
        criticos = [a for a in avisos if a["nivel"] == "critico"]
        self.assertEqual(len(criticos), 1)
        self.assertIn("fotos-app-1 está parado", criticos[0]["detalle"])
        self.assertTrue(any(a["tipo"] == "contenedor" for a in criticos[0]["acciones"]))
        portada = atencion.frase(avisos, ctx.apps)
        self.assertEqual(portada["tono"], "critico")

    def test_una_comprobacion_que_ya_no_se_hace_no_avisa(self) -> None:
        def avisos(hace: int) -> list[str]:
            ahora = time.time()
            ctx = self.contexto(centinela={"ultima_ronda": ahora, "comprobaciones": [
                {"clave": "fotos/web", "app": "fotos", "nombre": "web", "ok": False, "ts": ahora - hace, "detalle": "HTTP 502", "incidente": None}]})
            return [a["titulo"] for a in atencion.calcular(ctx) if a["categoria"] == "caida"]

        self.assertEqual(avisos(20), ["Fotos: «web» acaba de fallar"])
        self.assertEqual(avisos(3600), [])  # quitada de Centinela, o en mantenimiento

    def test_una_actualizacion_no_es_una_caida(self) -> None:
        def avisos(hace: int) -> list[str]:
            parado = contenedor("fotos-app-1", "fotos", estado="exited", codigo_salida=143, terminado=time.time() - hace)
            return [a["titulo"] for a in atencion.calcular(self.contexto(docker={"contenedores": [parado]}))]

        self.assertEqual(avisos(3), [])  # Watchtower lo para, lo quita y pone el nuevo
        self.assertEqual(avisos(90), ["fotos-app-1 está parado"])

    def test_cada_servicio_fallado_pesa_lo_suyo(self) -> None:
        hora = time.time() - 7200
        fallo = {"activo": "failed", "resultado": "exit-code", "codigo": 1, "desde": hora}
        ctx = self.contexto(systemd={
            "unidades": [unidad("fotos.service", descripcion="Servidor de fotos", **fallo),
                         unidad("run-u7.service", propia=False, **fallo),
                         unidad("cups.service", usuario=False, propia=False, **fallo)],
            "del_escritorio": [unidad(f"{n}.service", activo="failed", resultado="oom-kill", desde=hora)
                               for n in ("mpris-proxy", "ssh-agent", "evolution", "ibus", "portal", "pipewire")]})
        avisos = {a["id"]: a for a in atencion.calcular(ctx)}
        self.assertEqual(avisos["unidad:fotos.service"]["nivel"], "critico")
        self.assertEqual(avisos["unidad:fotos.service"]["detalle"], "Servidor de fotos. Terminó con error (código 1) hace 2\u00a0h.")
        self.assertEqual(avisos["unidad:run-u7.service"]["nivel"], "aviso")
        self.assertEqual(avisos["unidad:run-u7.service"]["detalle"], "Terminó con error (código 1) hace 2\u00a0h.")
        self.assertEqual(avisos["unidad:cups.service"]["nivel"], "aviso")
        self.assertNotIn("reiniciar", str(avisos["unidad:cups.service"]["acciones"]))  # del sistema: pide sudo
        # Los del escritorio, todos en un aviso de los que pueden esperar: no tapan lo importante ni son un problema.
        escritorio = avisos["escritorio:fallidos"]
        self.assertEqual((escritorio["nivel"], escritorio["titulo"]), ("info", "6 servicios del escritorio fallaron"))
        self.assertEqual(escritorio["detalle"], "El sistema los cerró por falta de memoria hace 2\u00a0h. No son de ninguna app: "
                         "evolution, ibus, mpris-proxy, pipewire y 2 más. Si no los echas en falta, esta orden los quita de la lista.")
        self.assertEqual(len(avisos), 4)
        self.assertEqual(atencion.frase(list(avisos.values()), ctx.apps)["titular"], "fotos.service ha fallado")

    def test_una_tarea_que_falla_se_cuenta_una_vez(self) -> None:
        tarea = unidad("copia.timer", tipo=None, activa="copia.service", ultima=time.time() - 60, ultimo_resultado="exit-code", ultimo_codigo=2)
        servicio = unidad("copia.service", activo="failed", resultado="exit-code", codigo=2, programada="copia.timer", tipo="oneshot")
        titulos = lambda *u: [a["titulo"] for a in atencion.calcular(self.contexto(systemd={"unidades": list(u), "del_escritorio": []}))]
        self.assertEqual(titulos(tarea, servicio), ["copia.service ha fallado"])
        self.assertEqual(titulos(tarea), ["La última ejecución de copia.service falló"])

    def test_avisa_si_compose_ha_perdido_un_contenedor(self) -> None:
        def avisos(desfasados: list[str], *contenedores: dict) -> list[dict]:
            return atencion.calcular(self.contexto(
                docker={"contenedores": list(contenedores)},
                compose={"proyectos": {"fotos": {"carpeta": "/proyectos/fotos", "desfasados": desfasados, "error": None}}}))

        bien, perdido = contenedor("fotos-db-1", "fotos"), contenedor("fotos-app-1", "fotos", perdido=True)
        self.assertEqual(avisos([], bien), [])
        [aviso] = avisos([], bien, perdido)
        self.assertEqual((aviso["nivel"], aviso["titulo"]), ("aviso", "Fotos: Compose ha perdido 1 contenedor"))
        orden = "cd /proyectos/fotos && docker rm -f fotos-app-1 && docker compose up -d"
        self.assertEqual(aviso["acciones"][0]["texto"], orden)
        # Con el compose cambiado, la orden de siempre fallaría: tiene que quitarlo antes.
        [aviso] = avisos(["fotos-app-1"], bien, perdido)
        self.assertEqual((aviso["titulo"], aviso["acciones"][0]["texto"]), ("Fotos: cambios del compose sin aplicar", orden))
        [aviso] = avisos(["fotos-db-1"], bien)
        self.assertEqual(aviso["acciones"][0]["texto"], "cd /proyectos/fotos && docker compose up -d")

    def test_avisa_si_falta_un_servicio_del_compose(self) -> None:
        def avisos(faltan: list[str], desfasados: list[str] = []) -> list[dict]:
            return atencion.calcular(self.contexto(
                docker={"contenedores": [contenedor("fotos-db-1", "fotos")]},
                compose={"proyectos": {"fotos": {"carpeta": "/proyectos/fotos", "desfasados": desfasados, "faltan": faltan, "error": None}}}))

        [aviso] = avisos(["worker"])
        self.assertEqual((aviso["nivel"], aviso["titulo"]), ("critico", "Fotos: falta worker"))
        self.assertIn("no tiene contenedor", aviso["detalle"])
        self.assertEqual(aviso["acciones"][0]["texto"], "cd /proyectos/fotos && docker compose up -d")
        [aviso] = avisos(["backup", "worker"], ["fotos-db-1"])
        self.assertEqual(aviso["titulo"], "Fotos: faltan backup y worker")
        self.assertIn("ha cambiado", aviso["detalle"])

    def test_codigo_viejo_y_copias(self) -> None:
        repo = {"nombre": "Fotos", "ruta": "/x", "rama": "main", "oid": "a", "delante": 0, "detras": 0, "stash": 0,
                "sin_subir": False, "sin_remoto": False, "sin_publicar": 0, "worktrees": [], "ramas": [],
                "commits_sin_subir": [], "operacion": None, "principal": "main",
                "cambios": {"total": 2, "preparados": 0, "nuevos": 0, "conflictos": 0, "desde": time.time() - 3 * 86400}}
        ctx = self.contexto(git={"repos": [repo]}, copias={"ultima": {"resultado": "ok", "ts": time.time() - 50 * 3600}})
        avisos = {a["id"]: a for a in atencion.calcular(ctx)}
        self.assertEqual(avisos["repo:Fotos:cambios"]["nivel"], "aviso")
        self.assertEqual(avisos["copias:vieja"]["nivel"], "critico")
        self.assertEqual(avisos["copias:prueba"]["titulo"], "Nunca se ha probado a restaurar una copia")
        self.assertEqual(atencion.frase(list(avisos.values()), ctx.apps)["titular"], "La última copia es de hace 2\u00a0días")

        def worktrees(*lista: dict) -> list[str]:
            ctx = self.contexto(git={"repos": [{**repo, "worktrees": list(lista)}]})
            return [a["titulo"] + " | " + a["detalle"] for a in atencion.calcular(ctx) if a["id"].endswith(":worktrees")]

        en_uso, viejo = {"ruta": "/x2", "rama": "feature/hoy", "ts": time.time()}, {"ruta": "/x3", "rama": "feature/idea", "ts": time.time() - 30 * 86400}
        self.assertEqual(worktrees(en_uso), [])
        self.assertEqual(worktrees(en_uso, viejo), ["Fotos: 1 worktree olvidado | feature/idea: sin tocar desde hace más de dos "
                                                    "semanas. Si ya no lo necesitas, quítalo con git worktree remove."])
        self.assertEqual(len(worktrees({"ruta": "/ya-no", "ts": None, "prunable": True})), 1)

    def test_todo_en_orden(self) -> None:
        self.assertEqual(atencion.frase([], [])["titular"], "Todo funciona")

    def test_la_frase_dice_que_falla(self) -> None:
        apps = [{"id": i, "nombre": i.capitalize()} for i in ("fotos", "tienda", "docs", "radio")]

        def frase(*avisos: tuple) -> str:
            return atencion.frase([atencion._aviso(f"x:{i}", nivel, categoria, titulo, app=app, no_responde=web)
                                   for i, (nivel, categoria, titulo, app, web) in enumerate(avisos)], apps)["titular"]

        web = lambda app: ("critico", "caida", f"{app}: falla «web»", app, True)
        otra = lambda app: ("critico", "caida", f"{app}-worker está parado", app, False)
        self.assertEqual(frase(("aviso", "codigo", "2 commits sin subir", "fotos", False)), "Todo funciona")
        self.assertEqual(frase(web("fotos")), "Fotos no responde")
        self.assertEqual(frase(web("fotos"), otra("fotos")), "Fotos no responde")
        self.assertEqual(frase(web("fotos"), web("tienda")), "Fotos y Tienda no responden")
        self.assertEqual(frase(otra("fotos")), "fotos-worker está parado")
        self.assertEqual(frase(otra("fotos"), otra("tienda")), "Fallan Fotos y Tienda")
        self.assertEqual(frase(*[web(a["id"]) for a in apps]), "4 apps no responden")
        self.assertEqual(frase(web("fotos"), ("critico", "copias", "La última copia falló", None, False)), "Hay 2 problemas")

    def test_la_frase_cuenta_las_que_no_tienen_nada(self) -> None:
        apps = [{"id": i, "nombre": i.capitalize(), "comprobaciones": 1} for i in ("fotos", "tienda", "docs", "radio")]
        apps.append({"id": "notas", "nombre": "Notas", "comprobaciones": 0})  # no se vigila: no se sabe si funciona

        def detalle(*avisos: tuple) -> str:
            return atencion.frase([atencion._aviso(f"x:{i}", "critico", categoria, titulo, app=app, detalle=texto)
                                   for i, (categoria, titulo, app, texto) in enumerate(avisos)], apps)["detalle"]

        caida = ("caida", "Fotos: falla «web»", "fotos", "HTTP 502 desde hace 9 min.")
        ci = ("github", "Tienda: CI en rojo en main", "tienda", "Fallan Pruebas e Imagen.")
        copias = ("copias", "La última copia falló", None, "Fue ayer.")
        self.assertEqual(detalle(caida), "HTTP 502 desde hace 9 min. Las otras 3 funcionan.")
        self.assertEqual(detalle(caida, ci), "Fotos: falla «web»; Tienda: CI en rojo en main. Las otras 2 funcionan.")
        self.assertEqual(detalle(caida, ci, ("caida", "Docs: falla «web»", "docs", None)),
                         "Fotos: falla «web»; Tienda: CI en rojo en main; Docs: falla «web». La otra funciona.")
        self.assertEqual(detalle(copias), "Fue ayer.")  # no se ha nombrado ninguna app: no hay «otras»
        self.assertEqual(detalle(("caida", "fotos-app-1 no pasa su comprobación", "fotos", "curl: (7) Failed to connect")),
                         "curl: (7) Failed to connect. Las otras 3 funcionan.")
        self.assertEqual(detalle(("caida", "Fotos: falla «web»", "fotos", None)), "Las otras 3 funcionan.")


class Textos(unittest.TestCase):
    def test_listas_en_castellano(self) -> None:
        self.assertEqual(lista_y([]), "")
        self.assertEqual(lista_y(["Fotos", ""]), "Fotos")
        self.assertEqual(lista_y(["Pruebas", "Imagen"]), "Pruebas e Imagen")
        self.assertEqual(lista_y(["Fotos", "Tienda", "Índice"]), "Fotos, Tienda e Índice")
        self.assertEqual(lista_y(["web", "«iconos»"]), "web e «iconos»")
        self.assertEqual(lista_y(["agua", "hilos"]), "agua e hilos")
        self.assertEqual(lista_y(["agua", "hielo"]), "agua y hielo")


if __name__ == "__main__":
    unittest.main()

"""Pruebas de la lógica pura: configuración, git, pendientes, catálogo, avisos y bitácora."""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path

from timon import atencion, bitacora, catalogo, config
from timon.almacen import Almacen
from timon.fuentes import git
from timon.pendientes import Pendientes, analizar
from timon.seguridad import (
    MINIMO_CLAUDE,
    MINIMO_PANEL,
    ErrorGuardia,
    GuardiaClaude,
    Limitador,
    Sesiones,
    cifrar_clave,
    comprobar_clave,
    generar_clave,
    guardar_clave,
    huella,
    leer_clave,
    problemas_clave,
)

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
            self.assertEqual(limitador.bloqueado("1.2.3.4"), 0)
            limitador.fallo("1.2.3.4")
        self.assertGreater(limitador.bloqueado("1.2.3.4"), 0)
        self.assertEqual(limitador.bloqueado("5.6.7.8"), 0)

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


def _contenedor(nombre: str, proyecto: str | None, **extra: object) -> dict:
    base = {"nombre": nombre, "proyecto": proyecto, "servicio": "app", "una_vez": False, "estado": "running", "salud": None,
            "codigo_salida": 0, "oom": False, "terminado": None, "iniciado": time.time() - 9999, "reinicios": 0,
            "politica": "unless-stopped", "carpeta": f"/proyectos/{proyecto}/deploy" if proyecto else None,
            "puertos": [{"ip": "127.0.0.1", "publico": 8010, "privado": 8000, "protocolo": "tcp"}], "revision": None,
            "imagen_id": "aaa", "imagen": "img"}
    base.update(extra)
    return base


class Catalogo(unittest.TestCase):
    def test_junta_centinela_docker_y_repos(self) -> None:
        centinela = {"fotos": {"id": "fotos", "nombre": "Fotos", "grupo": "Aplicaciones", "descripcion": None,
                               "comprobaciones": [{"tipo": "http", "url": "https://fotos.ejemplo.com/salud", "nombre": "acceso público"},
                                                  {"tipo": "docker", "proyecto": "fotos"}]}}
        contenedores = [_contenedor("fotos-app-1", "fotos"), _contenedor("otra-1", "otra")]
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


class Atencion(unittest.TestCase):
    def contexto(self, **fuentes: object) -> atencion.Contexto:
        apps = [{"id": "fotos", "nombre": "Fotos", "centinela": "fotos", "repo": "Fotos", "contenedores": ["fotos-app-1"],
                 "unidades": [], "docker": "fotos"}]
        return atencion.Contexto(config.desde_dict({}), apps,
                                 {k: {"datos": v, "error": None, "ts": time.time()} for k, v in fuentes.items()})

    def test_caida_de_centinela_absorbe_la_del_contenedor(self) -> None:
        ctx = self.contexto(
            docker={"contenedores": [_contenedor("fotos-app-1", "fotos", estado="exited", codigo_salida=137,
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

    def test_codigo_viejo_y_copias(self) -> None:
        repo = {"nombre": "Fotos", "ruta": "/x", "rama": "main", "oid": "a", "delante": 0, "detras": 0, "stash": 0,
                "sin_subir": False, "sin_remoto": False, "sin_publicar": 0, "worktrees": [], "ramas": [],
                "commits_sin_subir": [], "operacion": None, "principal": "main",
                "cambios": {"total": 2, "preparados": 0, "nuevos": 0, "conflictos": 0, "desde": time.time() - 3 * 86400}}
        ctx = self.contexto(git={"repos": [repo]}, copias={"ultima": {"resultado": "ok", "ts": time.time() - 50 * 3600}})
        avisos = {a["id"]: a for a in atencion.calcular(ctx)}
        self.assertEqual(avisos["repo:Fotos:cambios"]["nivel"], "aviso")
        self.assertEqual(avisos["copias:vieja"]["nivel"], "critico")
        self.assertEqual(atencion.frase(list(avisos.values()), ctx.apps)["titular"], "La última copia es de hace 2 días.")

    def test_todo_en_orden(self) -> None:
        self.assertEqual(atencion.frase([], [])["titular"], "Todo en orden.")


class Bitacora(unittest.TestCase):
    def test_primera_vez_sin_eventos_y_despliegue(self) -> None:
        r = {"contenedor": lambda n: "fotos", "nombre": lambda x: "Fotos"}
        antes, eventos = bitacora.detectar("docker", None, {"contenedores": [_contenedor("fotos-app-1", "fotos")]}, r)
        self.assertEqual(eventos, [])
        nuevo = {"contenedores": [_contenedor("fotos-app-1", "fotos", imagen_id="bbb", revision="0123456789")]}
        _, eventos = bitacora.detectar("docker", antes, nuevo, r)
        self.assertEqual(eventos[0]["tipo"], "despliegue")
        self.assertIn("0123456", eventos[0]["texto"])

    def test_incidente_abre_y_cierra(self) -> None:
        def datos(incidente: object) -> dict:
            return {"comprobaciones": [{"clave": "fotos/web", "app": "fotos", "nombre": "web", "detalle": "HTTP 502",
                                        "incidente": incidente}]}
        r = {"nombre": lambda x: "Fotos"}
        antes, _ = bitacora.detectar("centinela", None, datos(None), r)
        antes, eventos = bitacora.detectar("centinela", antes, datos({"id": 3, "inicio": time.time() - 60, "detalle": "HTTP 502"}), r)
        self.assertEqual(eventos[0]["nivel"], "critico")
        _, eventos = bitacora.detectar("centinela", antes, datos(None), r)
        self.assertEqual(eventos[0]["nivel"], "ok")
        self.assertIn("vuelve a funcionar", eventos[0]["texto"])


if __name__ == "__main__":
    unittest.main()

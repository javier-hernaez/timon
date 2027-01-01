"""Pruebas de la puerta de las webs vista desde Timón: lo que se le manda, lo que se avisa y cómo se presenta cada equipo.

La puerta es otro programa (Rompeolas). Aquí hace de ella un programa de cuatro líneas, para las órdenes,
y la de la demo para todo lo demás.
"""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests import test_web
from tests.apoyo import contenedor, unidad
from timon import atencion, bitacora, config, demo
from timon.demo_puerta import PuertaDemo
from timon.equipo import Equipo, ErrorEquipo
from timon.fuentes.puerta import Puerta
from timon.textos import navegador
from timon.web.api.puerta import BAJAN_LA_GUARDIA, ORDENES
from timon.web.api.sesion import COOKIE_PUERTA

ROMPEOLAS = '''
import json, sys
assert sys.argv[1:3] == ["--desde", "timon"], "sin decir quién lo pide"
orden, args = sys.argv[3], sys.argv[4:]
if orden == "estado":
    print(json.dumps({"args": args}))
elif orden == "equipo-nuevo":
    print(f"__Secure-puerta=abc; {args[0]}")
elif orden == "emergencia":
    print("Avisando…", file=sys.stderr)
    print("No se ha podido parar docs-1")
    sys.exit(3)
elif orden == "vetar":
    print("una línea de más", file=sys.stderr)
    sys.exit("No se ha podido: esa dirección es de casa")
'''
APPS = [{"id": ident, "nombre": nombre, "url": f"https://{ident}.ejemplo.com", "centinela": ident, "repo": None, "contenedores": [f"{ident}-app-1"],
         "unidades": [], "docker": ident} for ident, nombre in (("tienda", "La tienda"), ("fotos", "Fotos"), ("timon", "Timón"))]


class Ordenes(unittest.TestCase):
    def setUp(self) -> None:
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.carpeta = Path(carpeta.name)
        (self.carpeta / "rompeolas").mkdir()
        (self.carpeta / "rompeolas" / "__main__.py").write_text(ROMPEOLAS)
        self.equipo = Equipo(mock.Mock(), Puerta(self.carpeta))

    def test_se_manda_como_en_la_terminal(self) -> None:
        self.assertEqual(self.equipo.leer_puerta(), {"args": ["--json"]})
        self.assertEqual(self.equipo.mandar_puerta("calma", ["todas"]), "")
        self.assertEqual(self.equipo.equipo_nuevo("Firefox en Linux"), "__Secure-puerta=abc; --nombre=Firefox en Linux")

    def test_lo_que_se_queda_a_medias_no_es_un_error(self) -> None:
        self.assertEqual(self.equipo.mandar_puerta("emergencia", []), "No se ha podido parar docs-1")
        with self.assertRaisesRegex(ErrorEquipo, "^No se ha podido: esa dirección es de casa$"):
            self.equipo.mandar_puerta("vetar", ["192.168.1.2"])

    def test_sin_puerta_o_sin_su_carpeta(self) -> None:
        with self.assertRaisesRegex(ErrorEquipo, "falta «rompeolas»"):
            Equipo(mock.Mock()).leer_puerta()
        with self.assertRaisesRegex(ErrorEquipo, "no existe la carpeta /no/existe"):
            Equipo(mock.Mock(), Puerta(Path("/no/existe"))).leer_puerta()


class Avisos(unittest.TestCase):
    def setUp(self) -> None:
        self.puerta = PuertaDemo()
        self.puerta.sucesos.clear()
        self.ahora = time.time()

    def contexto(self, puerta: dict | None = None, **fuentes: object) -> atencion.Contexto:
        fuentes["puerta"] = puerta or self.puerta.estado()
        return atencion.Contexto(config.desde_dict({}), APPS, {k: {"datos": v, "error": None, "ts": self.ahora} for k, v in fuentes.items()})

    def avisos(self, puerta: dict | None = None, **fuentes: object) -> dict[str, dict]:
        return {a["id"]: a for a in atencion.calcular(self.contexto(puerta, **fuentes))}

    def caidas(self, *apps: str) -> dict:
        """Centinela y Docker, con esas apps caídas del todo."""
        hora = self.ahora - 300
        return {
            "docker": {"contenedores": [contenedor(f"{a}-app-1", a, estado="exited", codigo_salida=137, terminado=hora) for a in apps]},
            "centinela": {"ultima_ronda": self.ahora, "comprobaciones": [
                {"clave": f"{a}/web", "app": a, "nombre": "web", "ok": False, "ts": self.ahora, "detalle": "HTTP 503",
                 "incidente": {"id": 1, "inicio": hora, "detalle": "HTTP 503"}} for a in apps]}}

    def test_con_la_puerta_en_calma_no_hay_nada_que_mirar(self) -> None:
        self.assertEqual(self.avisos(), {})

    def test_sin_cortafuegos_se_dice_como_ponerlo(self) -> None:
        ctx = self.contexto({**self.puerta.estado(), "cortafuegos": False})
        ctx.config.rompeolas = Path("/srv/rompeolas")
        [aviso] = atencion.calcular(ctx)
        self.assertEqual((aviso["nivel"], aviso["titulo"]), ("aviso", "El servidor no tiene cortafuegos"))
        self.assertEqual(aviso["acciones"][0]["texto"], "sudo /srv/rompeolas/deploy/servidor.sh --aplicar")

    def test_el_simulacro_tira_la_puerta_y_eso_no_es_una_caida(self) -> None:
        def avisos(carpeta: str, despues: float, dura: int | None = 79) -> list[str]:
            simulacro = {"momento": self.ahora - 600, "en_marcha": dura is None, "total": 17, "ejercicios": []}
            puerta = {**self.puerta.estado(), "maniobras": simulacro if dura is None else {**simulacro, "dura": dura}}
            ctx = self.contexto(puerta, docker={"contenedores": [
                contenedor("rompeolas-puerta-1", "rompeolas", carpeta=carpeta, reinicios=7, iniciado=self.ahora - 600 + despues)]})
            ctx.config.rompeolas = Path("/srv/rompeolas")
            return [a["id"] for a in atencion.calcular(ctx)]
        self.assertEqual(avisos("/srv/rompeolas/deploy", 40), [])
        self.assertEqual(avisos("/srv/rompeolas/deploy", 40, dura=None), [])  # aún no ha acabado
        for carpeta, despues in (("/srv/rompeolas/deploy", -30), ("/srv/rompeolas/deploy", 300), ("/srv/tienda", 40)):
            self.assertEqual(avisos(carpeta, despues), ["reinicios:rompeolas-puerta-1"], (carpeta, despues))

    def test_lo_que_se_cierra_no_se_cuenta_como_caido(self) -> None:
        self.puerta.orden("cortar", ["tienda"])
        avisos = self.avisos(**self.caidas("tienda", "fotos"))
        self.assertEqual(avisos["puerta:cerrada:tienda"]["titulo"], "La tienda está cerrada")
        self.assertEqual(avisos["puerta:cerrada:tienda"]["nivel"], "aviso")
        self.assertEqual({a["app"] for a in avisos.values() if a["categoria"] == "caida"}, {"fotos"})
        self.puerta.orden("abrir", ["tienda"])
        self.puerta.orden("congelar", ["tienda"])
        self.assertIn("puerta:congelada:tienda", self.avisos(**self.caidas("tienda")))
        self.assertEqual(atencion.cerradas(self.contexto()), {"tienda": "congelada"})

    def test_con_todas_cerradas_basta_un_aviso_y_timon_sigue_contando(self) -> None:
        for web in ("tienda", "todas"):
            self.puerta.orden("cortar", [web])
        avisos = self.avisos(**self.caidas("tienda", "fotos", "timon"))
        self.assertEqual([i for i in avisos if i.startswith("puerta:")], ["puerta:cerradas"])
        self.assertEqual({a["app"] for a in avisos.values() if a["categoria"] == "caida"}, {"timon"})

    def test_una_emergencia_va_por_delante_de_todo(self) -> None:
        self.puerta.orden("emergencia", ["--motivo=a mano"])
        self.puerta.emergencia["fallos"] = ["parar docs-1"]
        parado = contenedor("puente-app-1", "puente", estado="exited", codigo_salida=0, terminado=self.ahora - 300)
        roto = contenedor("otro-app-1", "otro", estado="exited", codigo_salida=1, terminado=self.ahora - 300)
        fuentes = {"docker": {"contenedores": [parado, roto]}, "systemd": {"unidades": [unidad("centinela.service", activo="failed", desde=self.ahora - 300)]}}
        puerta = {**self.puerta.estado(), "parado": ["puente-app-1", "centinela.service"]}
        avisos = self.avisos(puerta, **fuentes)
        self.assertEqual(sorted(i for i in avisos if i.startswith(("puerta:", "contenedor:", "unidad:"))), ["contenedor:otro-app-1", "puerta:emergencia"])
        self.assertIn("No se ha podido hacer todo: parar docs-1", avisos["puerta:emergencia"]["detalle"])
        frase = atencion.frase(list(avisos.values()), APPS)
        self.assertEqual((frase["titular"], frase["tono"]), ("Emergencia: todo está cerrado", "critico"))

    def test_el_modo_ataque_dice_por_que_y_donde(self) -> None:
        self.puerta.orden("ataque", ["tienda", "--minutos=30"])
        aviso = self.avisos()["puerta:ataque:tienda"]
        self.assertEqual((aviso["titulo"], aviso["app"], aviso["categoria"]), ("Modo ataque en La tienda", "tienda", "seguridad"))
        self.assertTrue(aviso["detalle"].startswith("Puesto a mano. "))
        self.puerta.orden("ataque", ["todas", "--minutos=30"])
        self.assertEqual(self.avisos()["puerta:ataque:todas"]["titulo"], "Modo ataque en todas las webs")

    def test_si_nadie_vigila_es_critico_y_se_dice_una_vez(self) -> None:
        puerta = {**self.puerta.estado(), "vivos": {"vigia": False, "dentro": True}}
        parada = {"unidades": [unidad("rompeolas-vigia.service", activo="failed", resultado="exit-code", codigo=1, desde=self.ahora - 300)]}
        avisos = self.avisos(puerta, systemd=parada)
        self.assertEqual([(a["nivel"], a["titulo"]) for a in avisos.values()], [("critico", "Nadie vigila la puerta de las webs")])
        self.assertEqual({a["tipo"] for a in avisos["unidad:rompeolas-vigia.service"]["acciones"]}, {"registros", "unidad"})
        # Recién encendido el equipo aún no han dado señales.
        self.assertEqual([i for i in self.avisos(puerta, sistema={**demo._sistema(), "arranque": self.ahora - 60}) if "rompeolas" in i], [])

    def test_lo_que_ha_visto_se_junta_y_caduca(self) -> None:
        def suceso(ident: int, gravedad: str, clase: str, hace: float, web: str = "tienda", quien: str = "") -> dict:
            return {"id": ident, "momento": self.ahora - hace, "gravedad": gravedad, "clase": clase, "web": web, "direccion": "", "texto": f"Suceso {ident}",
                    "quien": quien}

        puerta = {**self.puerta.estado(), "sucesos": [
            suceso(9, "grave", "intruso", 60), suceso(8, "aviso", "intruso", 90), suceso(7, "aviso", "puerto", 3600, web=""), suceso(6, "apunte", "equipo", 10),
            suceso(5, "aviso", "programas", 2 * 86400), suceso(4, "grave", "minero", 6 * 86400, web=""), suceso(3, "grave", "ssh", 8 * 86400, web=""),
            suceso(2, "grave", "expulsion", 60, quien="timon"), suceso(1, "aviso", "ataque", 60)]}
        avisos = self.avisos(puerta)
        self.assertEqual({i: a["nivel"] for i, a in avisos.items()}, {"puerta:intruso:tienda": "critico", "puerta:puerto:": "aviso", "puerta:minero:": "critico"})
        intruso = avisos["puerta:intruso:tienda"]
        self.assertEqual((intruso["titulo"], intruso["detalle"], intruso["app"]), ("Posible intruso en La tienda", "Suceso 9. Ha pasado 2 veces.", "tienda"))
        self.assertIn({"tipo": "visto"}, intruso["acciones"])
        # Si el propio suceso ya lo dice todo, no se repite debajo.
        abierto = avisos["puerta:puerto:"]
        self.assertEqual((abierto["titulo"], abierto["detalle"]), ("Suceso 7", "Si no has sido tú, en Servidor se ve qué programa es."))
        # Si vuelve a pasar, lo que se había dado por visto cuenta otra vez.
        otra = self.avisos({**puerta, "sucesos": [suceso(10, "grave", "intruso", 1), *puerta["sucesos"]]})["puerta:intruso:tienda"]
        self.assertNotEqual(otra["huella"], intruso["huella"])

    def test_cada_aviso_lleva_a_donde_se_explica(self) -> None:
        for clase, sitio, titulo in (("maniobras", "simulacros", "El simulacro de ataque ha fallado"), ("revision", "fallos", "La revisión de la semana ha encontrado algo"),
                                     ("cebo", "sucesos", "Alguien ha buscado claves en el servidor")):
            self.puerta.sucesos.clear()
            self.puerta._suceso("aviso", clase, "", "Lo que sea")
            [aviso] = self.avisos().values()
            self.assertEqual((aviso["titulo"], aviso["acciones"][0]["vista"]), (titulo, f"seguridad#{sitio}"))

    def test_lo_que_se_repite_deja_de_avisar_cuando_sale_bien(self) -> None:
        def salta(clase: str, **ultimo: object) -> bool:
            suceso = {"id": 1, "momento": self.ahora - 7200, "gravedad": "aviso", "clase": clase, "web": "", "direccion": "", "texto": "Ha fallado", "quien": ""}
            return bool(self.avisos({**self.puerta.estado(), "sucesos": [suceso], clase: {"momento": self.ahora - 60, **ultimo}}))

        ejercicio, imagen = {"nombre": "Tira la puerta", "texto": ""}, {"imagen": "web", "contenedores": ["web"], "altos": 3}
        for clase, bien, mal in (
                ("simulacro", {"falla": ""}, [{"falla": "no la ha parado"}]),
                ("maniobras", {"en_marcha": False, "ejercicios": [{**ejercicio, "bien": True}]},
                 [{"en_marcha": True, "ejercicios": []}, {"en_marcha": False, "ejercicios": [{**ejercicio, "bien": False}]}]),
                ("revision", {"sin_mirar": [], "imagenes": [{**imagen, "criticos": 0}]},
                 [{"sin_mirar": ["no se ha podido mirar web"], "imagenes": []}, {"sin_mirar": [], "imagenes": [{**imagen, "criticos": 1}]}])):
            self.assertFalse(salta(clase, **bien), clase)
            self.assertTrue(salta(clase, **{**bien, "momento": self.ahora - 7200}), f"{clase}: es el mismo que falló")
            for ultimo in mal:
                self.assertTrue(salta(clase, **ultimo), (clase, ultimo))

    def test_si_no_se_puede_leer_se_dice(self) -> None:
        ctx = atencion.Contexto(config.desde_dict({}), APPS, {"puerta": {"datos": None, "error": "no existe la carpeta /x", "ts": self.ahora}})
        [aviso] = atencion.calcular(ctx)
        self.assertEqual((aviso["titulo"], aviso["detalle"]), ("No se puede leer la puerta de las webs", "no existe la carpeta /x"))


class EnLaBitacora(unittest.TestCase):
    def test_cuenta_lo_nuevo_y_lo_que_no_ha_hecho_timon(self) -> None:
        puerta = PuertaDemo()
        resolver = {"dominio": lambda d: "tienda" if d == "tienda.ejemplo.com" else None}

        def lee(antes: dict | None) -> tuple[dict, list]:
            resumen, eventos = bitacora.detectar("puerta", antes, puerta.estado(), resolver)
            return json.loads(json.dumps(resumen)), [(e["nivel"], e["app"], e["texto"]) for e in eventos]

        antes, eventos = lee(None)
        self.assertEqual(eventos, [])
        puerta.orden("cortar", ["tienda"])  # desde Timón: ya se apuntó al mandarlo, con quién ha sido
        puerta._suceso("apunte", "equipo", "", "Equipo nuevo")
        puerta._suceso("grave", "intruso", "tienda", "Han entrado a la tienda desde fuera")
        puerta._suceso("aviso", "corte", "", "Cerrada en la terminal", quien="terminal")
        puerta._suceso("apunte", "maniobras", "", "Simulacro de ataque: 17 de 17 bien")
        antes, eventos = lee(antes)
        self.assertEqual(eventos, [("critico", "tienda", "Han entrado a la tienda desde fuera"), ("aviso", None, "Cerrada en la terminal"),
                                   ("ok", None, "Simulacro de ataque: 17 de 17 bien")])
        self.assertEqual(lee(antes)[1], [])


class Api(test_web.Web):
    """Hereda el servidor de demostración de Web, y pide como llega por el túnel: con https y su nombre de fuera."""

    FUERA = {"Host": "timon.ejemplo.com", "X-Forwarded-Proto": "https", "CF-Connecting-IP": "198.51.100.7", "CF-IPCountry": "ES",
             "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"}

    def setUp(self) -> None:
        self.api = self.http.RequestHandlerClass.api
        self.http.nombres |= {"timon.ejemplo.com", "timon.otra.org"}
        for tabla in ("intentos", "sesiones"):
            self.timon.almacen.ejecutar(f"DELETE FROM {tabla}")
        demo._PUERTA.__init__()
        self.timon.releer_puerta()

    def fuera(self, metodo: str, ruta: str, cuerpo: object = None, cookie: str | None = None, **cabeceras: str) -> tuple[int, dict, dict]:
        estado, recibidas, datos = self.pedir(metodo, ruta, cuerpo, cookie, {**self.FUERA, **{k.replace("_", "-"): v for k, v in cabeceras.items()}})
        return estado, recibidas, json.loads(datos) if recibidas.get("content-type", "").startswith("application/json") else {}

    def abrir(self, cookie: str | None = None, **cabeceras: str) -> tuple[str, str | None]:
        """Entra desde fuera. Devuelve la cookie de la sesión y la que se lleva para la puerta, si le dan una."""
        estado, recibidas, _ = self.fuera("POST", "/api/entrar", {"clave": "clave-de-prueba"}, cookie, **cabeceras)
        self.assertEqual(estado, 200)
        cookies = {c.partition("=")[0]: c.partition(";")[0] for c in recibidas["set-cookie"].split("\n")}
        return cookies["__Host-timon"], cookies.get(COOKIE_PUERTA)

    def manda(self, cookie: str, orden: str, **datos: object) -> tuple[int, dict]:
        estado, _, respuesta = self.fuera("POST", f"/api/seguridad/{orden}", datos, cookie)
        return estado, respuesta

    def ver(self, cookie: str) -> dict:
        estado, _, datos = self.fuera("GET", "/api/seguridad", cookie=cookie)
        self.assertEqual(estado, 200)
        return datos

    def sin_confirmar(self) -> None:
        self.timon.almacen.ejecutar("UPDATE sesiones SET confirmada = 0")

    # ------------------------------------------------------------ órdenes
    def test_sin_sesion_ni_se_ve_ni_se_manda(self) -> None:
        self.assertEqual(self.fuera("GET", "/api/seguridad")[0], 401)
        for orden in ORDENES:
            self.assertEqual(self.fuera("POST", f"/api/seguridad/{orden}", {})[0], 401, orden)

    def test_sin_puerta_lo_dice_y_no_manda_nada(self) -> None:
        cookie, _ = self.abrir()
        sin_ella = {k: v for k, v in self.timon.planificador.fuentes.items() if k != "puerta"}
        with mock.patch.dict(self.timon.planificador.fuentes, sin_ella, clear=True):
            sin_nada = self.ver(cookie)
            self.assertEqual(set(sin_nada), {"activa", "simulacros"})
            self.assertFalse(sin_nada["activa"])
            estado, datos = self.manda(cookie, "emergencia")
            self.assertEqual(estado, 409)
            self.assertIn("falta «rompeolas»", datos["error"])

    def test_para_cerrar_basta_la_sesion_y_para_abrir_hay_que_confirmar(self) -> None:
        cookie, _ = self.abrir()
        self.sin_confirmar()
        self.assertEqual(self.manda(cookie, "cortar", web="tienda"), (200, {"falta": None}))
        self.assertTrue(next(w for w in self.ver(cookie)["webs"] if w["id"] == "tienda")["cortada"])
        for orden in BAJAN_LA_GUARDIA:
            estado, datos = self.manda(cookie, orden, web="tienda", direccion="203.0.113.84", equipo="Zk3uV9aQ")
            self.assertEqual((estado, datos.get("confirmar")), (403, True), orden)
        self.assertEqual(self.fuera("POST", "/api/confirmar", {"clave": "clave-de-prueba"}, cookie)[0], 200)
        self.assertEqual(self.manda(cookie, "abrir", web="tienda")[0], 200)
        self.assertFalse(next(w for w in self.ver(cookie)["webs"] if w["id"] == "tienda")["cortada"])

    def test_vetar_y_perdonar(self) -> None:
        cookie, _ = self.abrir()
        self.assertEqual(self.manda(cookie, "vetar", direccion=" 203.0.113.200 ", dias=3)[0], 200)
        primero = self.ver(cookie)["vetos"][0]
        self.assertEqual((primero["direccion"], primero["a_mano"], round((primero["hasta"] - primero["desde"]) / 86400)), ("203.0.113.200", True, 3))
        self.assertEqual(self.manda(cookie, "perdonar", direccion="203.0.113.200")[0], 200)
        self.assertNotIn("203.0.113.200", [v["direccion"] for v in self.ver(cookie)["vetos"]])

    def test_lo_que_se_manda_se_comprueba_antes(self) -> None:
        cookie, _ = self.abrir()
        with mock.patch.object(self.timon.equipo, "mandar_puerta") as mandar:
            for orden, datos, esperado in (
                    ("vetar", {}, 400), ("vetar", {"direccion": "--motivo=x"}, 400), ("vetar", {"direccion": "ejemplo.com"}, 400),
                    ("vetar", {"direccion": "203.0.113.9/8"}, 400), ("vetar", {"direccion": ["203.0.113.9"]}, 400),
                    ("vetar", {"direccion": "203.0.113.9", "dias": 0}, 400), ("vetar", {"direccion": "203.0.113.9", "dias": True}, 400),
                    ("vetar", {"direccion": "203.0.113.9", "dias": "7"}, 400), ("ataque", {"web": "tienda", "minutos": 10 ** 9}, 400),
                    ("ataque", {}, 404), ("cortar", {"web": "--todo"}, 404), ("cortar", {"web": "timon"}, 404), ("expulsar", {"web": None}, 404),
                    ("congelar", {"web": "todas"}, 404), ("descongelar", {"web": "todas"}, 404), ("olvidar", {"equipo": "todos"}, 404), ("borrar", {}, 404)):
                self.assertEqual(self.manda(cookie, orden, **datos)[0], esperado, (orden, datos))
            self.assertEqual(self.fuera("POST", "/api/seguridad/cortar", ["tienda"], cookie)[0], 400)
            mandar.assert_not_called()
            mandar.return_value = ""
            self.manda(cookie, "pruebas", motivo="  algo\nraro\x00 --menos=x  ")
            self.assertEqual(mandar.call_args.args, ("pruebas", ["--motivo=algoraro --menos=x"]))

    def test_una_emergencia_deja_solo_la_sesion_que_la_da(self) -> None:
        otra, (cookie, _) = self.abrir()[0], self.abrir()
        with mock.patch.object(self.timon.equipo, "mandar_puerta", return_value="No se ha podido parar docs-1") as mandar:
            self.assertEqual(self.manda(cookie, "emergencia"), (200, {"falta": "No se ha podido parar docs-1"}))
        # Timón no se cierra ni se expulsa a sí mismo: es desde donde se vuelve a abrir.
        self.assertEqual(mandar.call_args.args, ("emergencia", ["--motivo=a mano", "--menos=timon"]))
        self.assertEqual([self.fuera("GET", "/api/estado", cookie=c)[0] for c in (otra, cookie)], [401, 200])
        eventos = json.loads(self.pedir("GET", "/api/bitacora?nivel=critico", cookie=self.entrar())[2])["eventos"]
        self.assertEqual(eventos[0]["texto"], "Emergencia: lo has cerrado todo, desde 198.51.100.7")

    def test_si_la_puerta_no_puede_se_dice_por_que(self) -> None:
        cookie, _ = self.abrir()
        with mock.patch.object(self.timon.equipo, "mandar_puerta", side_effect=ErrorEquipo("No se ha podido: esa dirección es de casa")):
            estado, datos = self.manda(cookie, "vetar", direccion="192.168.1.2")
        self.assertEqual((estado, datos["error"]), (502, "No se ha podido: esa dirección es de casa"))

    def test_los_dos_simulacros_se_cuentan_igual(self) -> None:
        cookie, _ = self.abrir()
        hechos = self.ver(cookie)["simulacros"]
        self.assertEqual([(cual, set(s), s["en_marcha"], all(e["bien"] for e in s["ejercicios"])) for cual, s in hechos.items()],
                         [(cual, {"momento", "dura", "ejercicios", "en_marcha"}, None, True) for cual in ("ataque", "copia")])
        # Al lanzarlo desde la web se va viendo por dónde va.
        self.assertEqual(self.fuera("POST", "/api/unidades/rompeolas-simulacro.service/arrancar", {}, cookie)[0], 200)
        self.timon.releer_puerta()
        self.assertEqual(self.ver(cookie)["simulacros"]["ataque"]["en_marcha"], {"hechos": 0, "total": 8, "ahora": ""})
        # Lo que se probó uno a uno solo va en esta página, no en el estado que reciben todas.
        copias = self.fuera("GET", "/api/estado", cookie=cookie)[2]["copias"]
        self.assertNotIn("ejercicios", copias["prueba"])
        self.assertEqual(copias["prueba"]["dura"], 174)

    # ------------------------------------------------------- equipos conocidos
    def test_cada_equipo_se_presenta_una_vez(self) -> None:
        estado, cabeceras, _ = self.fuera("POST", "/api/entrar", {"clave": "clave-de-prueba"})
        completa = next(c for c in cabeceras["set-cookie"].split("\n") if c.startswith(COOKIE_PUERTA))
        for parte in ("Domain=ejemplo.com", "Secure", "HttpOnly", "SameSite=Lax"):
            self.assertIn(f"; {parte}", completa)
        sesion = next(c.split(";")[0] for c in cabeceras["set-cookie"].split("\n") if c.startswith("__Host-timon="))
        equipo = completa.partition("=")[2][:8]
        datos = self.ver(sesion)
        self.assertEqual((datos["este"], datos["equipos"][0]["nombre"]), (equipo, "Firefox en Linux"))
        # Un navegador que no la guarda no se lleva otra cada vez que se pregunta por la sesión.
        cuantos = len(datos["equipos"])
        for ruta in ("/api/sesion", "/abrir/tienda"):
            self.assertNotIn(COOKIE_PUERTA, self.fuera("GET", ruta, cookie=sesion)[1].get("set-cookie", ""))
        # Al volver a entrar desde el mismo, es el mismo.
        otra, nueva = self.abrir(completa.split(";")[0])
        self.assertIsNone(nueva)
        datos = self.ver(otra)
        self.assertEqual((datos["este"], len(datos["equipos"])), (equipo, cuantos))

    def test_a_una_sesion_de_antes_se_le_da_al_volver(self) -> None:
        with mock.patch.object(self.api, "_presentar", return_value=[]):
            cookie, puerta = self.abrir()
        self.assertIsNone(puerta)
        self.assertIn(COOKIE_PUERTA, self.fuera("GET", "/api/sesion", cookie=cookie)[1]["set-cookie"])

    def test_solo_por_https_y_en_el_dominio_de_las_webs(self) -> None:
        cuantos = len(self.timon.puerta()["equipos"])
        self.assertIsNone(self.abrir(Host="timon.otra.org")[1])
        self.assertNotIn(COOKIE_PUERTA, self.pedir("POST", "/api/entrar", {"clave": "clave-de-prueba"})[1]["set-cookie"])
        self.assertNotIn("set-cookie", self.fuera("GET", "/api/sesion")[1])  # sin sesión, a nadie
        self.assertEqual(len(self.timon.puerta()["equipos"]), cuantos)

    def test_si_la_puerta_falla_se_entra_igual(self) -> None:
        with mock.patch.object(self.timon.equipo, "equipo_nuevo", side_effect=ErrorEquipo("no va")), self.assertLogs("timon.web", "WARNING"):
            cookie, puerta = self.abrir()
        self.assertIsNone(puerta)
        self.assertEqual(self.fuera("GET", "/api/estado", cookie=cookie)[0], 200)

    def test_olvidar_un_equipo_cierra_sus_sesiones(self) -> None:
        perdido, su_puerta = self.abrir(User_Agent="Mozilla/5.0 (Linux; Android 15) Chrome/140.0 Mobile Safari/537.36")
        este, _ = self.abrir()
        ident = su_puerta.partition("=")[2][:8]
        self.assertEqual(self.manda(perdido, "olvidar", equipo=ident)[0], 409)  # a sí mismo, no
        self.assertEqual(self.manda(este, "olvidar", equipo=ident)[0], 200)
        self.assertEqual([self.fuera("GET", "/api/estado", cookie=c)[0] for c in (perdido, este)], [401, 200])
        self.assertNotIn(ident, [e["id"] for e in self.ver(este)["equipos"]])

    # ------------------------------------------------------------- otras cosas
    def test_una_cookie_rara_no_deja_fuera(self) -> None:
        cookie, _ = self.abrir()
        self.assertEqual(self.fuera("GET", "/api/estado", cookie=f'rara[]="a b,c; {{"x": 1}}; suelta; {cookie}')[0], 200)

    def test_la_lista_de_sesiones_dice_que_navegador(self) -> None:
        cookie, _ = self.abrir()
        self.assertEqual(self.fuera("GET", "/api/sesion", cookie=cookie)[2]["navegador"], "Firefox en Linux")
        self.assertEqual(self.fuera("GET", "/api/sesiones", cookie=cookie)[2]["sesiones"][0]["navegador"], "Firefox en Linux")


class Navegadores(unittest.TestCase):
    def test_se_dicen_como_los_conoce_la_gente(self) -> None:
        for agente, esperado in (
                ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36 Edg/140.0", "Edge en Windows"),
                ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36", "Chrome en Android"),
                ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/604.1", "Safari en un iPhone"),
                ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/140.0 Safari/604.1", "Chrome en un iPhone"),
                ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15", "Safari en un Mac"),
                ("Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0", "Firefox en Linux"),
                ("curl/8.9", "Navegador desconocido"), ("", "Navegador desconocido")):
            self.assertEqual(navegador(agente), esperado)


# Las pruebas de Web ya se ejecutan en su módulo.
for nombre in [n for n in dir(test_web.Web) if n.startswith("test_")]:
    if nombre not in Api.__dict__:
        setattr(Api, nombre, None)


if __name__ == "__main__":
    unittest.main()

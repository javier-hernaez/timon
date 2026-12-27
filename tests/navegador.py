"""La web en un navegador de verdad: Chromium y WebKit (el de los iPhone), en escritorio y en móvil.

No empieza por test_ porque necesita Playwright, que Timón no usa para nada más. Sin instalar nada:

    docker run --rm --ipc=host -v "$PWD:/timon:ro" -w /timon mcr.microsoft.com/playwright/python:v1.65.2-noble \\
      sh -c "pip install -q --break-system-packages playwright==1.65.2 && python3 -m unittest tests.navegador"

Con NAVEGADORES=webkit se prueba solo ese (firefox también vale, en escritorio), y con CAPTURAS=carpeta guarda ahí
cómo estaba la página al fallar.
Trabaja con los datos inventados de la demo: ningún botón llega al equipo.
"""

from __future__ import annotations

import http.server
import os
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock
from urllib.parse import parse_qs

from playwright.sync_api import Page, expect, sync_playwright

from tests.test_acceso import abrir_pase
from timon import demo, demo_puerta

CLAVE = "clave-de-prueba"
CLAVE_CLAUDE = "otra-clave-larga-solo-para-claude"
ZONA = "Europe/Madrid"  # la misma en el servidor y en el navegador: con dos, «mañana» no es el mismo día a medianoche
PAGINAS = ("/", "/apps", "/apps/tienda", "/apps/docs", "/codigo", "/codigo/tienda", "/servidor", "/servidor/contenedores", "/servidor/servicios",
           "/servidor/red", "/seguridad", "/pendientes", "/bitacora", "/claude", "/ajustes", "/no-existe")
# Lo que se puede pulsar o rellenar y no dice qué es.
SIN_NOMBRE = """() => [...document.querySelectorAll("a, button, input:not([hidden]), select, textarea, [role=img]")]
  .filter((e) => !(e.innerText || e.ariaLabel || e.placeholder || e.labels?.length || "").toString().trim() && e.checkVisibility()).map((e) => e.outerHTML.slice(0, 160))"""
# Suma de lo que se mueve la página mientras carga (lo que Chromium llama CLS).
SALTOS = """window.saltos = 0; new PerformanceObserver((lista) => {
  for (const salto of lista.getEntries()) if (!salto.hadRecentInput) window.saltos += salto.value;
}).observe({ type: "layout-shift", buffered: true })"""
# Las medidas y las gráficas tardan más de lo que la página las esperaba antes.
CON_RETRASO = """const pedir = window.fetch;
window.fetch = async (...que) => {
  const respuesta = await pedir(...que);
  if (/\\/api\\/(metricas|consumo)/.test(que[0])) await new Promise((listo) => setTimeout(listo, 900));
  return respuesta;
}"""
# A qué altura de la página está cada cosa que se puede pulsar. Las boyas no cuentan: van con el nivel del agua.
ALTURAS = """() => Object.fromEntries([...document.querySelectorAll("#contenido :is(a, button, input, summary)")].filter((e) => e.checkVisibility() && !e.closest(".agua"))
  .map((e, i) => [`${i} ${(e.ariaLabel || e.innerText || "").trim().slice(0, 40)}`, Math.round(e.getBoundingClientRect().top + scrollY)]))"""
# Animaciones de entrada que no han llegado a empezar: en WebKit dejaban invisible lo que se acababa de abrir.
COLGADAS = """() => document.getAnimations().filter((a) => a.pending && a.effect.target.closest("dialog, .menu, .tostadas")).map((a) => a.animationName)"""

# Un 401 a propósito, y lo que dice WebKit de una petición a medias cuando se cambia de página.
SIN_IMPORTANCIA = re.compile(r"Failed to load resource|due to access control checks")

TIMON: Any = None
SERVIDOR: Any = None
RECEPTORA: Any = None
SECRETO = ""


class AppReceptora(http.server.BaseHTTPRequestHandler):
    """Una app cualquiera que sabe recibir un pase, como la de docs/pases.md."""

    recibidos: list[dict[str, Any]] = []

    def log_message(self, *args: Any) -> None:
        pass

    def do_GET(self) -> None:
        dentro = "sesion=abierta" in self.headers.get("Cookie", "")
        self.contestar(200, f"<!doctype html><title>Otra app</title><h1>{'Dentro' if dentro else 'Pon tu contraseña'}</h1>")

    def do_POST(self) -> None:
        campos = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        datos = abrir_pase(campos["pase"][0], SECRETO)
        self.recibidos.append({**datos, "origen": self.headers.get("Origin"), "ruta": self.path})
        self.contestar(303, "", {"Location": "/", "Set-Cookie": "sesion=abierta; HttpOnly; SameSite=Lax; Path=/"})

    def contestar(self, estado: int, cuerpo: str, cabeceras: dict[str, str] | None = None) -> None:
        self.send_response(estado)
        for clave, valor in {"Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(cuerpo.encode())), **(cabeceras or {})}.items():
            self.send_header(clave, valor)
        self.end_headers()
        self.wfile.write(cuerpo.encode())


def setUpModule() -> None:
    global TIMON, SERVIDOR, RECEPTORA, SECRETO
    temporal = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(temporal.cleanup)
    carpeta = Path(temporal.name)
    os.environ.update(TIMON_CONFIG=str(carpeta / "config"), TIMON_DATOS=str(carpeta / "datos"), TZ=ZONA)
    time.tzset()
    from timon import config, pases, rutas
    from timon.almacen import Almacen
    from timon.demo import EquipoDemo, claude_de_mentira, fuentes_demo
    from timon.nucleo import Timon
    from timon.seguridad import guardar_clave
    from timon.web import servidor

    RECEPTORA = http.server.ThreadingHTTPServer(("127.0.0.1", 0), AppReceptora)
    rutas.preparar()
    guardar_clave(rutas.fichero_clave(), CLAVE)
    guardar_clave(rutas.fichero_clave_claude(), CLAVE_CLAUDE)
    SECRETO = pases.crear_secreto("cuentas")
    almacen = Almacen(rutas.base_de_datos())
    ajustes = config.desde_dict({
        "general": {"github": False, "comprobar_publicos": False, "proyectos": str(carpeta)},
        "claude": {"orden": str(claude_de_mentira(carpeta)), "carpeta": str(carpeta), "aparte": False},
        "app": [{"id": "cuentas", "url": f"http://127.0.0.1:{RECEPTORA.server_address[1]}", "pase": "/api/entrar/timon"}]})
    TIMON = Timon(ajustes, almacen, fuentes=fuentes_demo(almacen), equipo=EquipoDemo())
    SERVIDOR = servidor.crear(TIMON, "127.0.0.1", 0)
    TIMON.iniciar()
    for uno in (SERVIDOR, RECEPTORA):
        threading.Thread(target=uno.serve_forever, daemon=True).start()


def tearDownModule() -> None:
    for uno in (SERVIDOR, RECEPTORA):
        uno.shutdown()
        uno.server_close()
    TIMON.parar()
    TIMON.almacen.cerrar()


class Navegador:
    """Las pruebas, sin motor ni tamaño: los ponen las clases de abajo."""

    motor = "chromium"
    movil = False

    @classmethod
    def setUpClass(cls) -> None:
        cls.base = f"http://127.0.0.1:{SERVIDOR.server_address[1]}"
        cls.playwright = sync_playwright().start()
        cls.navegador = getattr(cls.playwright, cls.motor).launch()
        cls.sesion: Any = None
        contexto = cls.navegador.new_context()
        contexto.request.post(f"{cls.base}/api/entrar", data={"clave": CLAVE}, headers={"X-Timon": "1"})
        cls.sesion = contexto.storage_state()
        contexto.close()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.navegador.close()
        cls.playwright.stop()

    def abrir_navegador(self, sesion: bool = True, **opciones: Any) -> Page:
        pantalla = {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True} if self.movil else {"viewport": {"width": 1280, "height": 800}}
        contexto = self.navegador.new_context(**{**pantalla, "locale": "es-ES", "timezone_id": ZONA,
                                                 "storage_state": self.sesion if sesion else None, **opciones})
        contexto.set_default_timeout(10_000)
        self.addCleanup(contexto.close)
        pagina = contexto.new_page()
        anotar = lambda texto: SIN_IMPORTANCIA.search(texto) or self.errores.append(f"{pagina.url}: {texto}")
        pagina.on("pageerror", lambda error: anotar(str(error)))
        pagina.on("console", lambda mensaje: mensaje.type == "error" and anotar(mensaje.text))
        self.pagina = pagina
        return pagina

    def setUp(self) -> None:
        self.errores: list[str] = []
        # Lo que una prueba deja en el servidor no le puede llegar a la siguiente.
        for tabla in ("silencios", "intentos", "pendientes WHERE titulo = 'Llamar al fontanero'"):
            TIMON.almacen.ejecutar(f"DELETE FROM {tabla}")
        TIMON.almacen.recordar("preferencias", {})
        demo._PUERTA.__init__()
        TIMON.releer_puerta()
        TIMON.recomponer()

    def tearDown(self) -> None:
        errores = list(self.errores)  # antes de la captura, que en WebKit deja el suyo en la consola
        carpeta = os.environ.get("CAPTURAS")
        fallos = getattr(self._outcome, "result", None)
        if carpeta and fallos and any(prueba is self for prueba, _ in [*fallos.failures, *fallos.errors]):
            self.pagina.screenshot(path=f"{carpeta}/{type(self).__name__}-{self._testMethodName}.png")
        self.assertEqual(errores, [], "errores en la consola del navegador")

    def ir(self, ruta: str, **opciones: Any) -> Page:
        pagina = getattr(self, "pagina", None) or self.abrir_navegador(**opciones)
        pagina.goto(self.base + ruta)
        expect(pagina.locator("#contenido h1")).to_be_visible()
        return pagina

    def abierto(self, selector: str) -> Any:
        """Algo recién abierto encima de la página: se ve entero y sin animaciones a medias."""
        cosa = self.pagina.locator(selector)
        expect(cosa).to_be_visible()
        self.pagina.wait_for_timeout(350)
        self.assertEqual(self.pagina.evaluate(COLGADAS), [])
        self.assertEqual(cosa.evaluate("(e) => getComputedStyle(e).opacity"), "1")
        return cosa

    # ------------------------------------------------------------ entrar
    def test_entrar(self) -> None:
        pagina = self.abrir_navegador(sesion=False)
        pagina.goto(f"{self.base}/apps/fotos")
        clave = pagina.locator("#clave")
        clave.fill("no-es-esta")
        clave.press("Enter")
        expect(pagina.locator("#error")).to_have_text("Esa no es la contraseña.")
        expect(clave).to_be_focused()
        clave.fill(CLAVE)
        clave.press("Enter")
        expect(pagina.locator("h1")).to_have_text("Fotos")  # a donde se iba, no al inicio

    def test_primera_contrasena(self) -> None:
        from timon import rutas

        fichero = rutas.fichero_clave()
        guardada = fichero.read_text()
        self.addCleanup(fichero.write_text, guardada)
        fichero.unlink()
        pagina = self.abrir_navegador(sesion=False)
        pagina.goto(self.base)
        campos = pagina.locator("input[type=password]")
        campos.nth(0).fill("una frase larga de las que no se olvidan")
        campos.nth(1).fill("otra distinta")
        pagina.get_by_role("button", name="Crear y entrar").click()
        expect(pagina.locator("#error")).to_have_text("Las dos contraseñas no son iguales.")
        campos.nth(1).fill("una frase larga de las que no se olvidan")
        pagina.get_by_role("button", name="Crear y entrar").click()
        expect(pagina.locator(".indice")).to_be_visible()

    # -------------------------------------------------- llaves de acceso
    def desde_internet(self) -> Page:
        """Una página que entra como por el túnel, en un equipo con un lector de huella de mentira."""
        if self.motor != "chromium":
            self.skipTest("solo Chromium deja poner un dispositivo de mentira")
        antes = TIMON.almacen.consulta("SELECT * FROM sesiones")

        def como_estaba() -> None:
            for tabla in ("llaves", "codigos", "sesiones"):
                TIMON.almacen.ejecutar(f"DELETE FROM {tabla}")
            for fila in antes:
                TIMON.almacen.ejecutar(f"INSERT INTO sesiones ({','.join(fila)}) VALUES ({','.join('?' * len(fila))})", fila.values())

        self.addCleanup(como_estaba)
        # Las llaves no valen para una IP: hay que entrar por un nombre.
        self.base = self.base.replace("127.0.0.1", "localhost")
        pagina = self.abrir_navegador(sesion=False, extra_http_headers={"CF-Connecting-IP": "198.51.100.7"})
        dispositivo = pagina.context.new_cdp_session(pagina)
        dispositivo.send("WebAuthn.enable")
        dispositivo.send("WebAuthn.addVirtualAuthenticator", {"options": {
            "protocol": "ctap2", "transport": "internal", "hasResidentKey": True, "hasUserVerification": True,
            "isUserVerified": True, "automaticPresenceSimulation": True}})
        pagina.goto(f"{self.base}/ajustes#llaves")
        pagina.locator("#clave").fill(CLAVE)
        pagina.locator("#clave").press("Enter")
        expect(pagina.locator("#llaves")).to_be_visible()
        return pagina

    def anadir_llave(self, pagina: Page) -> list[str]:
        pagina.locator("#llaves").get_by_role("button", name="Añadir una llave").click()
        dialogo = self.abierto(".dialogo")
        dialogo.locator("input").fill("Mi portátil")
        dialogo.get_by_role("button", name="Crear la llave").click()
        expect(dialogo.locator(".codigos li")).to_have_count(10)
        codigos = dialogo.locator(".codigos li").all_inner_texts()
        dialogo.get_by_role("button", name="Ya los he guardado").click()
        expect(pagina.locator("#llaves .lista")).to_contain_text("Mi portátil")
        return codigos

    def test_entrar_con_una_llave_de_acceso(self) -> None:
        pagina = self.desde_internet()
        self.anadir_llave(pagina)
        expect(pagina.locator("#llaves")).to_contain_text("Quedan 10 sin usar")
        pagina.get_by_role("button", name="Salir").click()
        expect(pagina.locator("#clave")).to_have_count(0)
        pagina.get_by_role("button", name="Entrar con la llave de acceso").click()
        expect(pagina.locator("#llaves")).to_contain_text("usada")
        # Rato después, para quitarla hay que demostrar otra vez quién se es.
        TIMON.almacen.ejecutar("UPDATE sesiones SET confirmada = 0")
        pagina.locator("#llaves").get_by_role("button", name="Quitar").click()
        pagina.locator(".dialogo").get_by_role("button", name="Quitar").click()
        self.abierto(".dialogo").get_by_role("button", name="Usar la llave").click()
        expect(pagina.locator("#llaves .lista")).to_have_count(0)
        expect(pagina.locator("#llaves").get_by_role("button", name="Añadir una llave")).to_be_visible()

    def test_entrar_sin_la_llave_con_un_codigo(self) -> None:
        pagina = self.desde_internet()
        codigos = self.anadir_llave(pagina)
        pagina.get_by_role("button", name="Salir").click()
        pagina.get_by_role("button", name="Usar la contraseña y un código").click()
        pagina.locator("#clave").fill(CLAVE)
        pagina.get_by_label("Código de recuperación").fill("no-es-este")
        pagina.get_by_role("button", name="Entrar", exact=True).click()
        expect(pagina.locator("#error")).to_have_text("La contraseña o el código no son buenos.")
        pagina.locator("#clave").fill(CLAVE)
        pagina.get_by_label("Código de recuperación").fill(codigos[3])
        pagina.get_by_role("button", name="Entrar", exact=True).click()
        expect(pagina.locator("#llaves")).to_contain_text("Quedan 9 sin usar")

    # ----------------------------------------------------------- páginas
    def sobra(self) -> int:
        """Lo que se sale la página a lo ancho, dando tiempo a que las gráficas se ajusten al tamaño nuevo."""
        for _ in range(15):
            self.pagina.wait_for_timeout(60)
            sobra = self.pagina.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            if sobra <= 0:
                break
        return sobra

    def test_todas_las_paginas(self) -> None:
        """Se pintan, caben a lo ancho en cualquier pantalla y todo lo que se puede pulsar tiene nombre."""
        pagina = self.abrir_navegador()
        anchos = (320, 390, 600, 860) if self.movil else (861, 1000, 1181, 1600)
        for ruta in PAGINAS:
            with self.subTest(ruta):
                self.ir(ruta)
                pagina.wait_for_load_state("networkidle") if ruta == "/" else pagina.wait_for_timeout(150)
                expect(pagina.locator("h1")).to_have_count(1)
                self.assertEqual(pagina.evaluate(SIN_NOMBRE), [])
                for ancho in anchos:
                    pagina.set_viewport_size({"width": ancho, "height": 800})
                    self.assertLessEqual(self.sobra(), 0, f"{ruta} se sale a lo ancho con {ancho} px")

    def test_las_paginas_salen_de_una_vez(self) -> None:
        """Lo que ya se ve no cambia de sitio al llegar la letra, las medidas o el orden de las apps."""
        if self.motor != "chromium" or self.movil:
            self.skipTest("los saltos solo los mide Chromium, y en escritorio")
        pagina = self.abrir_navegador()
        pagina.add_init_script(SALTOS)
        for ruta in PAGINAS:
            with self.subTest(ruta):
                self.ir(ruta)
                pagina.wait_for_timeout(700)
                self.assertLess(pagina.evaluate("window.saltos"), 0.05)

    def test_nada_se_mueve_con_la_red_lenta(self) -> None:
        """Si las medidas y las gráficas llegan tarde, lo que se puede pulsar no cambia de sitio bajo el dedo."""
        pagina = self.abrir_navegador()
        pagina.add_init_script(CON_RETRASO)
        for ruta in ("/", "/apps/tienda", "/servidor", "/servidor/contenedores", "/servidor/servicios", "/servidor/red"):
            with self.subTest(ruta):
                self.ir(ruta)
                antes = pagina.evaluate(ALTURAS)
                self.assertTrue(antes)
                pagina.wait_for_timeout(1200)
                movido = {que: altura - antes[que] for que, altura in pagina.evaluate(ALTURAS).items()
                          if que in antes and abs(altura - antes[que]) > 1}
                self.assertEqual(movido, {})

    def test_cambiar_de_pagina(self) -> None:
        """Al ir a otra se empieza por arriba y con el foco en su título; «atrás» vuelve."""
        pagina = self.ir("/servidor/contenedores")
        pagina.evaluate("scrollTo(0, 400)")
        pagina.locator(".pestanas a, .secciones a").locator("visible=true").filter(has_text="Apps").click()
        expect(pagina.locator("h1")).to_have_text("Apps")
        expect(pagina.locator("h1")).to_be_focused()
        self.assertEqual(pagina.evaluate("scrollY"), 0)
        pagina.go_back()
        expect(pagina.locator(".partes [aria-current]")).to_have_text("Contenedores")
        pagina.goto(f"{self.base}/?app=tienda")  # las direcciones de antes siguen llevando a su sitio
        expect(pagina.locator("h1")).to_have_text("Tienda")

    def test_mas_secciones(self) -> None:
        if not self.movil:
            self.skipTest("en escritorio están todas en la barra")
        pagina = self.ir("/")
        pagina.locator(".pestanas button").click()
        self.abierto("dialog[open]").get_by_role("link", name="Bitácora").click()
        expect(pagina.locator("h1")).to_have_text("Bitácora")
        expect(pagina.locator("dialog[open]")).to_have_count(0)

    # ------------------------------------------------------- abrir apps
    def test_abrir_una_app_con_la_sesion_ya_iniciada(self) -> None:
        pagina = self.ir("/ajustes")
        pagina.get_by_role("button", name="Aquí mismo").click()
        self.ir("/")
        AppReceptora.recibidos.clear()
        pagina.locator(".ficha a", has_text="Cuentas").click()
        expect(pagina.locator("h1")).to_have_text("Dentro")
        self.assertNotIn("pase", pagina.url)
        self.assertEqual([(r["ruta"], r["origen"], r["aud"]) for r in AppReceptora.recibidos],
                         [("/api/entrar/timon", self.base, f"http://127.0.0.1:{RECEPTORA.server_address[1]}")])
        # Volver atrás lleva a Timón, no a la página de paso, que abriría la app otra vez.
        pagina.go_back()
        expect(pagina.locator(".indice")).to_be_visible()
        self.assertEqual(len(AppReceptora.recibidos), 1)

    def test_abrir_una_app_pidiendo_antes_la_contrasena(self) -> None:
        pagina = self.abrir_navegador(sesion=False)
        pagina.goto(f"{self.base}/abrir/cuentas")
        pagina.locator("#clave").fill(CLAVE)
        pagina.locator("#clave").press("Enter")
        expect(pagina.locator("h1")).to_have_text("Dentro")

    def test_en_otra_pestana(self) -> None:
        pagina = self.ir("/")
        with pagina.context.expect_page() as nueva:
            pagina.locator(".ficha a", has_text="Cuentas").click()
        expect(nueva.value.locator("h1")).to_have_text("Dentro")
        self.assertIsNone(nueva.value.evaluate("opener"))
        expect(pagina.locator(".indice")).to_be_visible()

    def test_las_que_solo_estan_en_el_servidor(self) -> None:
        pagina = self.abrir_navegador(extra_http_headers={"X-Forwarded-For": "203.0.113.9"})
        self.ir("/")
        ficha = pagina.locator(".ficha a", has_text="Huerto")
        expect(ficha).to_contain_text("solo en el servidor")
        ficha.click()
        expect(pagina.locator("h1")).to_have_text("Huerto solo se abre en el servidor")
        self.ir("/abrir/boletin")
        expect(pagina.locator("h1")).to_have_text("Boletín no tiene página")
        self.ir("/abrir/no-existe")
        expect(pagina.locator("h1")).to_have_text("Esa app no está")

    # ------------------------------------------------------------ índice
    def menu_de(self, ficha: Any) -> None:
        if self.movil:
            ficha.locator("a").dispatch_event("contextmenu", {"button": 2, "pointerType": "touch"})
        else:
            ficha.locator("a").click(button="right")
        self.abierto("[role=menu]")

    def nombres(self) -> list[str]:
        return self.pagina.locator(".indice .ficha__nombre").all_inner_texts()

    def test_menu_de_una_app(self) -> None:
        pagina = self.ir("/")
        self.menu_de(pagina.locator(".ficha", has_text="Fotos"))
        expect(pagina.locator("[role=menuitem]").first).to_be_focused()
        pagina.keyboard.press("Escape")
        expect(pagina.locator("[role=menu]")).to_have_count(0)
        self.menu_de(pagina.locator(".ficha", has_text="Fotos"))
        pagina.get_by_role("menuitem", name="Quitar del inicio").click()
        expect(pagina.locator(".ficha", has_text="Fotos")).to_have_count(0)
        pagina.get_by_role("button", name="Deshacer").click()
        expect(pagina.locator(".ficha", has_text="Fotos")).to_have_count(1)

    def test_el_menu_va_con_su_boton(self) -> None:
        """Unos píxeles de inercia no lo cierran; perder de vista su botón, sí. Y el botón que lo abre también lo cierra."""
        pagina = self.ir("/servidor/contenedores")
        pagina.evaluate("document.body.style.paddingBottom = '1500px'")
        boton = pagina.locator(".fila--contenedor", has_text="musica-app-1").locator("[aria-haspopup=menu]")
        menu = pagina.locator("[role=menu]")
        boton.evaluate("(e) => e.scrollIntoView({ block: 'center' })")
        boton.click()
        self.abierto("[role=menu]")

        def separacion() -> float:
            return menu.bounding_box()["y"] - boton.bounding_box()["y"]

        antes = separacion()
        for mover in ("scrollBy(0, 30)", "scrollBy(0, -50)"):
            pagina.evaluate(mover)
            pagina.wait_for_timeout(120)
            self.assertAlmostEqual(separacion(), antes, delta=1.5)
        tamano = pagina.viewport_size
        pagina.set_viewport_size({"width": tamano["width"] - 40, "height": tamano["height"] - 60})
        pagina.wait_for_timeout(120)
        self.assertLessEqual(menu.bounding_box()["x"] + menu.bounding_box()["width"], tamano["width"] - 40)
        boton.evaluate("(e) => scrollBy(0, e.getBoundingClientRect().top)")
        expect(menu).to_have_count(0)

        boton.evaluate("(e) => e.scrollIntoView({ block: 'center' })")
        boton.click()
        self.abierto("[role=menu]")
        boton.click()
        expect(menu).to_have_count(0)
        expect(boton).to_be_focused()

    def test_ordenar(self) -> None:
        pagina = self.ir("/")
        antes = self.nombres()
        self.menu_de(pagina.locator(".ficha").first)
        pagina.get_by_role("menuitem", name="Ordenar apps").click()
        una, tercera = (pagina.locator(".ficha").nth(i).bounding_box() for i in (0, 2))
        pagina.mouse.move(una["x"] + una["width"] / 2, una["y"] + 30)
        pagina.mouse.down()
        pagina.mouse.move(tercera["x"] + tercera["width"] / 2, tercera["y"] + 30, steps=8)
        pagina.mouse.up()
        self.assertEqual(self.nombres()[:3], [antes[1], antes[2], antes[0]])
        pagina.locator(".ficha").nth(2).locator(".ficha__enlace").focus()
        pagina.keyboard.press("ArrowLeft")
        pagina.keyboard.press("ArrowLeft")
        expect(pagina.locator(".ficha__nombre").first).to_have_text(antes[0])
        pagina.locator(".ficha__quitar").nth(1).click()
        expect(pagina.locator(".ordenar__fuera")).to_contain_text(antes[1])
        with pagina.expect_response("**/api/preferencias"):
            pagina.locator(".ordenar__fuera button").click()
        pagina.get_by_role("button", name="Listo").click()
        self.ir("/")
        expect(pagina.locator(".ficha__nombre").last).to_have_text(antes[1])
        self.assertEqual(self.nombres(), [antes[0], *antes[2:], antes[1]])

    # ---------------------------------------------------------- buscador
    def buscador(self) -> None:
        if self.movil:
            self.pagina.locator(".buscar").click()
        else:
            self.pagina.keyboard.press("Control+k")
        self.abierto("dialog[open]")
        expect(self.pagina.locator("[role=option]").first).to_be_visible()

    def test_buscar(self) -> None:
        pagina = self.ir("/")
        self.buscador()
        pagina.keyboard.type("tinda")  # con una errata
        expect(pagina.locator("[role=option]").first).to_contain_text("Tienda")
        pagina.keyboard.press("Escape")
        expect(pagina.locator("dialog[open]")).to_have_count(0)
        self.buscador()
        pagina.keyboard.type("contenedores")
        pagina.keyboard.press("Enter")
        expect(pagina.locator(".partes [aria-current]")).to_have_text("Contenedores")
        self.buscador()
        pagina.keyboard.type("Llamar al fontanero mañana")
        pagina.get_by_role("option", name="Apuntar").click()
        expect(pagina.locator(".tostada")).to_have_text("Apuntado: Llamar al fontaneroDeshacer")
        self.ir("/pendientes")
        expect(pagina.locator(".tarea", has_text="Llamar al fontanero")).to_contain_text("mañana")

    # ------------------------------------------------ avisos y pendientes
    def test_silenciar_un_aviso(self) -> None:
        pagina = self.ir("/pendientes")
        aviso = pagina.locator(".aviso", has_text="tienda-worker-1 se ha reiniciado")
        aviso.locator("[aria-haspopup=menu]").click()
        self.abierto("[role=menu]")
        pagina.get_by_role("menuitem", name="Silenciar una hora").click()
        expect(aviso).to_have_count(0)
        self.abierto(".tostada").get_by_role("button", name="Deshacer").click()
        expect(aviso).to_have_count(1)

    def test_completar_un_pendiente(self) -> None:
        pagina = self.ir("/pendientes")
        tarea = pagina.locator(".tarea", has_text="Escribir la guía de despliegue")
        tarea.locator("input").click()
        self.abierto(".tostada").get_by_role("button", name="Deshacer").click()
        expect(tarea.locator("input")).not_to_be_checked()

    def test_lo_apuntado_no_sale_dos_veces(self) -> None:
        titulo = "Renovar el certificado del proveedor de pagos"  # está vencido, así que también es un aviso
        for ruta in ("/apps/tienda", "/pendientes"):
            pagina = self.ir(ruta)
            expect(pagina.locator(".tarea", has_text=titulo)).to_be_visible()
            expect(pagina.get_by_text(titulo)).to_have_count(1)

    # ---------------------------------------------------------- servidor
    def test_la_linea_de_agua_se_ve_sin_bajar(self) -> None:
        """En un portátil, el inicio enseña de una vez las apps, lo pendiente y el servidor."""
        if self.movil:
            self.skipTest("en el móvil va una cosa debajo de otra")
        pagina = self.ir("/")
        pagina.set_viewport_size({"width": 1440, "height": 789})
        expect(pagina.locator(".inicio__pendientes .aviso").first).to_be_visible()
        agua = pagina.locator(".agua").bounding_box()
        self.assertLessEqual(agua["y"] + agua["height"], 800)

    def test_las_filas_no_se_apilan_en_un_portatil(self) -> None:
        if self.movil:
            self.skipTest("en un móvil van apiladas a propósito")
        pagina = self.ir("/apps/tienda")
        for fila, partes in ((".fila--contenedor", (".fila__estado", ".fila__gasto", ".fila__acciones")), (".fila--comprobacion", (".barras",))):
            primera = pagina.locator(fila).first
            nombre = primera.locator(".fila__texto").bounding_box()
            for parte in partes:
                caja = primera.locator(parte).bounding_box()
                self.assertLess(caja["y"], nombre["y"] + nombre["height"], f"{fila} {parte}")
                self.assertGreater(caja["x"], nombre["x"] + nombre["width"] - 1, f"{fila} {parte}")

    # --------------------------------------------------------- seguridad
    def test_cerrar_una_web_y_abrirla(self) -> None:
        pagina = self.ir("/seguridad")
        fila = pagina.locator("#webs .fila", has_text="Fotos")
        fila.get_by_role("button", name="Opciones de Fotos").click()
        self.abierto(".menu").get_by_role("menuitem", name="Cerrar", exact=True).click()
        self.abierto(".dialogo").get_by_role("button", name="Cerrar la web").click()
        expect(fila.get_by_text("Cerrada")).to_be_visible()
        # Está cerrada porque se ha querido: se dice, pero no como un fallo.
        self.ir("/apps")
        expect(pagina.locator(".fila--app", has_text="Fotos").locator(".situacion--aviso")).to_have_text("Cerrada")
        self.ir("/seguridad")
        fila.get_by_role("button", name="Abrir", exact=True).click()
        expect(fila.get_by_text("Cerrada")).to_have_count(0)

    def test_desbloquear_pide_confirmar_quien_eres(self) -> None:
        pagina = self.ir("/seguridad")
        TIMON.almacen.ejecutar("UPDATE sesiones SET confirmada = 0")
        fila = pagina.locator("#vetadas .fila", has_text="203.0.113.84")
        fila.get_by_role("button", name="Desbloquear").click()
        dialogo = self.abierto(".dialogo")
        expect(dialogo).to_contain_text("Vas a dejar pasar otra vez a 203.0.113.84.")
        dialogo.get_by_label("Contraseña").fill(CLAVE)
        dialogo.get_by_role("button", name="Confirmar").click()
        expect(fila).to_have_count(0)

    def test_bloquear_a_mano(self) -> None:
        pagina = self.ir("/seguridad")
        pagina.get_by_text("Bloquear una dirección a mano").click()
        formulario = pagina.locator(".bloquear")
        formulario.get_by_label("Dirección IP").fill("no es una dirección")
        formulario.get_by_role("button").click()
        expect(pagina.locator(".tostada")).to_contain_text("Eso no es una dirección IP")
        formulario.get_by_label("Dirección IP").fill("203.0.113.200")
        formulario.get_by_label("Durante cuánto tiempo").select_option("Para siempre")
        formulario.get_by_role("button").click()
        expect(pagina.locator("#vetadas .fila").first).to_contain_text("La bloqueaste tú. Para siempre.")

    def test_una_emergencia_de_principio_a_fin(self) -> None:
        pagina = self.ir("/seguridad")
        pagina.locator(".cabecera").get_by_role("button", name="Emergencia").click()
        self.abierto(".dialogo").get_by_role("button", name="Cerrar todo").click()
        pasos = pagina.locator(".pasos-emergencia")
        expect(pasos.locator("li")).to_have_count(6)
        pasos.get_by_role("link", name="tus equipos").click()
        expect(pagina.locator("#equipos")).to_be_in_viewport()
        self.ir("/")
        expect(pagina.locator("h1")).to_have_text("Emergencia: todo está cerrado")
        pagina.locator(".aviso", has_text="Emergencia").get_by_role("link", name="Ver seguridad").click()
        pasos.get_by_role("button", name="Abrir todo").click()
        expect(pasos).to_have_count(0)
        expect(pagina.locator(".cabecera").get_by_role("button", name="Emergencia")).to_be_visible()

    def test_repetir_un_simulacro(self) -> None:
        pagina = self.ir("/seguridad#simulacros")
        simulacro = pagina.locator(".simulacro", has_text="Un ataque")
        expect(simulacro).to_contain_text("8 de 8 bien, hace 4\u00a0días")
        simulacro.get_by_text("Ver 8 ejercicios").click()
        expect(simulacro.locator(".ejercicios li")).to_have_count(8)
        simulacro.get_by_role("button", name="Repetir").click()
        self.abierto(".dialogo").get_by_role("button", name="Empezar").click()
        expect(simulacro.get_by_role("status")).to_be_visible()
        expect(simulacro.get_by_role("button", name="En marcha")).to_be_disabled()
        expect(simulacro.get_by_role("status")).to_contain_text("de 8.", timeout=15000)
        with mock.patch.object(demo_puerta, "por_donde_va", return_value=8):  # como si ya hubiera pasado el rato que tarda
            TIMON.releer_puerta()
            expect(simulacro).to_contain_text("8 de 8 bien, hace un momento", timeout=15000)
        expect(simulacro.get_by_role("button", name="Repetir")).to_be_enabled()

    def test_un_simulacro_que_falla_dice_en_que(self) -> None:
        lista = demo_puerta.ejercicios(demo_puerta._EJERCICIOS)
        lista[3] |= {"bien": False, "texto": "el minero ha seguido funcionando 60 s"}
        with mock.patch.object(demo._PUERTA, "_maniobras", return_value={**demo._PUERTA.estado()["maniobras"], "ejercicios": lista}):
            TIMON.releer_puerta()
            simulacro = self.ir("/seguridad").locator(".simulacro", has_text="Un ataque")
            expect(simulacro).to_contain_text("7 de 8 bien")
            # Lo que ha fallado está a la vista; lo demás, plegado.
            expect(simulacro.locator(".ejercicios li").locator("visible=true")).to_have_count(1)
            expect(simulacro.locator(".ejercicios li").first).to_contain_text("El minero ha seguido funcionando 60 s.")

    def test_los_fallos_conocidos(self) -> None:
        fallos = self.ir("/seguridad#fallos").locator("#fallos")
        expect(fallos).to_be_in_viewport()
        expect(fallos).to_contain_text("Hay arreglo y falta ponerlo en 2 de 8 contenedores, mirados hace 4\u00a0días.")
        expect(fallos.locator(".lista .fila")).to_have_count(1)
        expect(fallos.locator(".lista .fila")).to_contain_text("En fotos-db-1 y tienda-db-1. Por ejemplo, openssl 3.5.1: arreglado en la 3.5.4 (CVE-2099-0142).")
        expect(fallos.locator(".situacion--aviso")).to_have_count(0)  # sin nada crítico no se alarma a nadie
        fallos.get_by_role("button", name="Mirar ahora").click()
        expect(self.pagina.locator(".tostada")).to_contain_text("Tarda unos minutos")
        peor = {**demo._PUERTA.revision["imagenes"][0]["peores"][0], "tiene": "v1.25.1", "arreglo": "1.24.13, 1.25.7", "critico": True}
        grave = {**demo._PUERTA.revision["imagenes"][0], "contenedores": ["tienda-db-1"], "criticos": 2, "altos": 0, "peores": [peor]}
        for revision, texto, senales in (({"imagenes": [grave], "sin_mirar": ["no se ha podido mirar redis:8: no hay sitio"]}, "2 críticos, desde", 2),
                                         ({"imagenes": [grave], "sin_mirar": []}, "openssl v1.25.1: arreglado en la 1.25.7", 1),
                                         ({"imagenes": [{**grave, "criticos": 0, "peores": []}], "sin_mirar": []}, "Nada que arreglar en 1 contenedor", 0)):
            with mock.patch.object(demo._PUERTA, "revision", {**demo._PUERTA.revision, **revision}):
                TIMON.releer_puerta()
                self.ir("/seguridad")
                expect(fallos).to_contain_text(texto)
                expect(fallos.locator(".situacion--aviso")).to_have_count(senales)

    def test_lo_que_ya_se_ha_visto_deja_de_avisar(self) -> None:
        demo._PUERTA._suceso("grave", "intruso", "fotos", "Han entrado desde fuera")
        TIMON.releer_puerta()
        pagina = self.ir("/pendientes")
        aviso = pagina.locator(".aviso", has_text="Posible intruso en Fotos")
        aviso.get_by_role("button", name="Visto").click()
        expect(aviso).to_have_count(0)
        demo._PUERTA._suceso("grave", "intruso", "fotos", "Han entrado otra vez")
        TIMON.releer_puerta()
        expect(aviso).to_contain_text("Han entrado otra vez")

    # --------------------------------------------------------- registros
    def test_registros(self) -> None:
        pagina = self.ir("/servidor/contenedores")
        fila = pagina.locator(".fila--contenedor", has_text="tienda-worker-1")
        fila.get_by_role("button", name="Registros").click()
        dialogo = self.abierto("dialog[open]")
        expect(dialogo.locator("time").first).to_be_visible()
        dialogo.get_by_role("button", name="Solo errores").click()
        expect(dialogo.locator(".registros__cuerpo > div").first).to_contain_text("ERROR")
        pagina.keyboard.press("Escape")
        expect(pagina.locator("dialog[open]")).to_have_count(0)

    def test_parar_y_arrancar(self) -> None:
        pagina = self.ir("/servidor/contenedores")
        fila = pagina.locator(".fila--contenedor", has_text="musica-app-1")
        for accion, queda in (("Parar", "Parado"), ("Arrancar", "en marcha")):
            fila.locator("[aria-haspopup=menu]").click()
            pagina.get_by_role("menuitem", name=accion).click()
            pregunta = self.abierto("dialog[open]")
            # Con lo que corta el servicio, Intro no puede ser que sí.
            expect(pregunta.get_by_role("button", name="Cancelar" if accion == "Parar" else accion, exact=True)).to_be_focused()
            pregunta.get_by_role("button", name=accion, exact=True).click()
            expect(fila).to_contain_text(queda)

    def test_ver_un_diff(self) -> None:
        pagina = self.ir("/codigo/tienda")
        pagina.locator("summary", has_text="app/carrito.py").click()
        expect(pagina.locator(".diff__mas").first).to_contain_text("self.envio()")

    # ------------------------------------------------------------ Claude
    def test_pedir_a_claude(self) -> None:
        pagina = self.ir("/apps/docs")
        pagina.locator(".cabecera").get_by_role("button", name="Pedir a Claude").click()
        dialogo = self.abierto("dialog[open]")
        dialogo.locator("textarea").fill("El manual da un 502, mira qué pasa")
        if dialogo.locator("input[type=password]").count():
            dialogo.locator("input[type=password]").fill(CLAVE_CLAUDE)
        dialogo.locator("button[type=submit]").click()
        expect(pagina.locator(".conversacion h2")).to_contain_text("El manual da un 502")
        expect(pagina.locator(".seguir")).to_be_visible(timeout=40_000)
        pagina.locator(".paso--hecho summary").first.click()
        expect(pagina.locator(".paso--hecho pre").first).to_be_visible()

    # ------------------------------------------------------------- marca
    def test_el_icono_es_la_marca(self) -> None:
        pagina = self.ir("/")
        dibujo = pagina.evaluate("async () => (await import('/estaticos/js/iconos.js')).DIBUJO_SIMBOLO")
        self.assertIn(dibujo, pagina.request.get(f"{self.base}/estaticos/iconos/icono.svg").text())


def load_tests(cargador: unittest.TestLoader, _pruebas: Any, _patron: Any) -> unittest.TestSuite:
    todas = unittest.TestSuite()
    for motor in os.environ.get("NAVEGADORES", "chromium webkit").split():
        for movil in (False, True):
            if movil and motor == "firefox":
                continue  # Playwright no imita ahí un móvil entero: no manda eventos de puntero y se cuelga al cambiar de tamaño
            nombre = f"{motor.capitalize()}{'Movil' if movil else 'Escritorio'}"
            clase = type(nombre, (Navegador, unittest.TestCase), {"motor": motor, "movil": movil, "__module__": __name__})
            todas.addTests(cargador.loadTestsFromTestCase(clase))
    return todas


if __name__ == "__main__":
    unittest.main()

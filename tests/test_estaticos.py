"""La web no se compila, así que lo que avisaría un compilador se comprueba aquí:
que lo importado exista, que no sobre nada y que los iconos y ficheros citados estén."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ESTATICOS = Path(__file__).parent.parent / "timon" / "web" / "estaticos"
IMPORTA = re.compile(r'import\s*\{([^}]*)\}\s*from\s*"([^"]+)"', re.S)
EXPORTA = re.compile(r"export\s+(?:async\s+)?(?:function|const|let|class)\s+([\wñáéíóú]+)")


def codigo() -> dict[Path, str]:
    return {f: f.read_text("utf-8") for f in sorted((ESTATICOS / "js").rglob("*.js"))}


class Modulos(unittest.TestCase):
    def test_lo_importado_existe_y_se_usa(self) -> None:
        ficheros = codigo()
        exporta = {f: set(EXPORTA.findall(texto)) for f, texto in ficheros.items()}
        preact = ESTATICOS / "js" / "preact.js"
        exporta[preact] = set(re.findall(r"as (\w+)", ficheros[preact][-2000:])) | set(re.findall(r"[{,](\w+)(?=[,}])", ficheros[preact][-2000:]))
        for fichero, texto in ficheros.items():
            for nombres, origen in IMPORTA.findall(texto):
                destino = (fichero.parent / origen).resolve()
                self.assertIn(destino, ficheros, f"{fichero.name} importa {origen}, que no existe")
                resto = IMPORTA.sub("", texto)
                for nombre in filter(None, (n.strip() for n in nombres.split(","))):
                    with self.subTest(fichero=fichero.name, nombre=nombre):
                        self.assertIn(nombre, exporta[destino], f"{origen} no exporta {nombre}")
                        self.assertTrue(re.search(rf"(?:(?<![\w.])|(?<=\.\.\.)){nombre}(?!\w)", resto), f"{fichero.name} no usa {nombre}")

    def test_lo_exportado_se_usa_fuera(self) -> None:
        ficheros = codigo()
        for fichero, texto in ficheros.items():
            if fichero.name == "preact.js":
                continue
            otros = "\n".join(t for f, t in ficheros.items() if f != fichero)
            for nombre in EXPORTA.findall(texto):
                with self.subTest(fichero=fichero.name, nombre=nombre):
                    self.assertTrue(re.search(rf"(?<!\w){nombre}(?!\w)", otros), f"nadie más usa {nombre}, de {fichero.name}")

    def test_todos_los_modulos_se_cargan(self) -> None:
        """Desde los que pide el HTML se llega a todos: no queda ninguno olvidado."""
        ficheros = codigo()
        vistos: set[Path] = set()
        pendientes = [ESTATICOS / "js" / n for n in ("principal.js", "tema.js", "abrir.js")]
        while pendientes:
            fichero = pendientes.pop()
            if fichero not in vistos:
                vistos.add(fichero)
                pendientes += [(fichero.parent / origen).resolve() for _, origen in IMPORTA.findall(ficheros[fichero])]
        self.assertEqual({f.name for f in ficheros} - {f.name for f in vistos}, set())


class Referencias(unittest.TestCase):
    def test_los_iconos_existen(self) -> None:
        ficheros = codigo()
        trazos = ficheros[ESTATICOS / "js" / "iconos.js"].split("const TRAZOS = {")[1].split("\n};")[0]
        hay = set(re.findall(r"^  ([\wñ]+): \[", trazos, re.M))
        for fichero, texto in ficheros.items():
            usados = re.findall(r'(?:\bIcono\} nombre|\bicono|\botro)="([\wñ]+)"', texto) + re.findall(r'\bicono: "([\wñ]+)"', texto)
            for nombre in usados:
                with self.subTest(fichero=fichero.name, icono=nombre):
                    self.assertIn(nombre, hay)

    def test_los_ficheros_citados_existen(self) -> None:
        for fichero in [ESTATICOS / "index.html", ESTATICOS / "sw.js", ESTATICOS / "manifest.webmanifest",
                        *(ESTATICOS / "css").glob("*.css"), *codigo()]:
            for ruta in re.findall(r"/estaticos/([\w./-]+\.\w+)", fichero.read_text("utf-8")):
                with self.subTest(fichero=fichero.name, ruta=ruta):
                    self.assertTrue((ESTATICOS / ruta).is_file(), f"{fichero.name} cita {ruta}")

    def test_sin_estilos_ni_guiones_en_linea(self) -> None:
        """La política de contenido del servidor los bloquea: en el navegador simplemente no harían nada."""
        for pagina in ESTATICOS.glob("*.html"):
            texto = pagina.read_text("utf-8")
            self.assertIsNone(re.search(r"\sstyle=|\son\w+=|<style|<script(?![^>]*\bsrc=)", texto), pagina.name)


if __name__ == "__main__":
    unittest.main()

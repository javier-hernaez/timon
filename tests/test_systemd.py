"""Pruebas de los servicios de systemd: cuáles son tuyos, cuáles del sistema y qué se hace con los que fallan."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from tests.apoyo import unidad
from timon.fuentes import systemd

CASA = str(Path.home())


class DeQuienEs(unittest.TestCase):
    def test_los_que_pones_tu(self) -> None:
        for fichero in (f"{CASA}/.config/systemd/user/fotos.service", f"{CASA}/.local/share/systemd/user/fotos.service",
                        "/etc/systemd/system/fotos.service", "/usr/local/lib/systemd/system/fotos.service"):
            self.assertTrue(systemd.es_propia("fotos.service", fichero), fichero)

    def test_los_que_trae_el_sistema(self) -> None:
        self.assertFalse(systemd.es_propia("cups.service", "/usr/lib/systemd/system/cups.service"))
        self.assertFalse(systemd.es_propia("snap.cups.cupsd.service", "/etc/systemd/system/snap.cups.cupsd.service"))
        self.assertFalse(systemd.es_propia("borrado.service", None))

    def test_los_del_escritorio(self) -> None:
        de = lambda fichero, usuario=True: systemd.es_del_escritorio(unidad("x.service", fichero=fichero, usuario=usuario))
        self.assertTrue(de("/usr/lib/systemd/user/evolution-calendar-factory.service"))
        self.assertTrue(de("/run/user/1000/systemd/generator.late/app-discord@autostart.service"))
        self.assertTrue(de(None))
        self.assertFalse(de(f"{CASA}/.config/systemd/user/fotos.service"))
        self.assertFalse(de("/run/user/1000/systemd/transient/run-u7.service"))  # una orden lanzada con systemd-run
        self.assertFalse(de("/usr/lib/systemd/system/cups.service", usuario=False))


class Recoger(unittest.TestCase):
    def test_reparte_los_que_fallan(self) -> None:
        conocidas = {
            (True, "fotos.service"): unidad("fotos.service", activo="failed", fichero=f"{CASA}/.config/systemd/user/fotos.service"),
            (True, "ibus.service"): unidad("ibus.service", activo="failed", fichero="/usr/lib/systemd/user/ibus.service"),
            (True, "run-u7.service"): unidad("run-u7.service", activo="failed", fichero="/run/user/1000/systemd/transient/run-u7.service"),
            (False, "cups.service"): unidad("cups.service", usuario=False, activo="failed", fichero="/usr/lib/systemd/system/cups.service"),
            (False, "tunel.service"): unidad("tunel.service", usuario=False, activo="failed", fichero="/etc/systemd/system/tunel.service"),
            (False, "docker.service"): unidad("docker.service", usuario=False, fichero="/usr/lib/systemd/system/docker.service"),
        }
        with (mock.patch.object(systemd, "descubrir_usuario", return_value=["fotos.service"]),
              mock.patch.object(systemd, "temporizadores", return_value={}),
              mock.patch.object(systemd, "mostrar", side_effect=lambda nombres, usuario: [dict(conocidas[usuario, n]) for n in nombres]),
              mock.patch.object(systemd, "fallidas", side_effect=lambda usuario: [n for (u, n), x in conocidas.items()
                                                                                  if u == usuario and x["activo"] == "failed"])):
            datos = systemd.FuenteSystemd([], ["docker.service"]).recoger()
        # Las vigiladas no dicen de quién son: si están ahí es porque importan.
        self.assertEqual({u["nombre"]: u.get("propia") for u in datos["unidades"]},
                         {"fotos.service": None, "docker.service": None, "run-u7.service": False, "cups.service": False, "tunel.service": True})
        self.assertEqual([u["nombre"] for u in datos["del_escritorio"]], ["ibus.service"])


if __name__ == "__main__":
    unittest.main()

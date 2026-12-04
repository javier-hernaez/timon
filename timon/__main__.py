"""Uso:

    python3 -m timon            arranca el panel (por defecto en http://127.0.0.1:8040/)
    python3 -m timon clave      pone o cambia la clave de acceso
    python3 -m timon rutas      dice dónde están la configuración y los datos
    python3 -m timon resumen    imprime en la terminal lo que te toca
    python3 -m timon demo       panel con datos inventados, sin tocar nada real
"""

from __future__ import annotations

import argparse
import getpass
import logging
import os
import signal
import sys
import tempfile
import time
from pathlib import Path

from . import __version__, config, rutas
from .almacen import Almacen
from .seguridad import guardar_clave


def _servir(cfg: config.Config, almacen: Almacen, demo: bool = False) -> int:
    from .nucleo import Timon
    from .web import servidor

    if demo:
        from .demo import fuentes_demo

        timon = Timon(cfg, almacen, fuentes=fuentes_demo(almacen), escuchar_docker=False)
    else:
        timon = Timon(cfg, almacen)
    try:
        http = servidor.crear(timon, cfg.host, cfg.puerto)
    except OSError as error:
        print(f"No puedo escuchar en {cfg.host}:{cfg.puerto}: {error.strerror}", file=sys.stderr)
        return 1
    timon.iniciar()

    def terminar(*_: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, terminar)
    print(f"Timón {__version__} en http://{cfg.host}:{cfg.puerto}/", flush=True)
    try:
        http.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        timon.parar()
        http.server_close()
        almacen.cerrar()
    return 0


def _clave() -> int:
    rutas.preparar()
    print("Clave para entrar en Timón (mínimo 10 caracteres).")
    while True:
        clave = getpass.getpass("Clave: ")
        if len(clave) < 10:
            print("Demasiado corta.")
            continue
        if getpass.getpass("Repítela: ") != clave:
            print("No coinciden.")
            continue
        break
    guardar_clave(rutas.fichero_clave(), clave)
    print(f"Guardada en {rutas.fichero_clave()}")
    return 0


def _resumen(cfg: config.Config, almacen: Almacen) -> int:
    """Una pasada por todas las fuentes y el resultado en texto, para la terminal."""
    from .nucleo import Timon

    timon = Timon(cfg, almacen)
    for fuente in timon.planificador.fuentes:
        timon.planificador._ejecutar(fuente)
    timon.recomponer()
    publico = timon.estado.publico
    print(publico["portada"]["titular"])
    print(publico["portada"]["subtitulo"])
    print()
    marcas = {"critico": "✕", "aviso": "!", "info": "·"}
    for aviso in publico["atencion"]:
        print(f" {marcas[aviso['nivel']]} {aviso['titulo']}")
        if aviso.get("detalle"):
            print(f"   {aviso['detalle']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="timon", description="Panel de mando de tus apps, tu código y tu servidor.")
    parser.add_argument("orden", nargs="?", default="servir", choices=["servir", "clave", "rutas", "resumen", "demo"])
    parser.add_argument("--escuchar", help="host:puerto (sustituye al de la configuración)")
    parser.add_argument("-v", "--detalle", action="store_true", help="registro detallado")
    parser.add_argument("--version", action="version", version=f"Timón {__version__}")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.detalle else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.orden == "clave":
        return _clave()
    if args.orden == "rutas":
        print(f"Configuración: {rutas.fichero_config()}")
        print(f"Datos:         {rutas.carpeta_datos()}")
        return 0
    if args.orden == "demo":
        temporal = Path(tempfile.mkdtemp(prefix="timon-demo-"))
        os.environ["TIMON_CONFIG"] = str(temporal / "config")
        os.environ["TIMON_DATOS"] = str(temporal / "datos")
        rutas.preparar()
        guardar_clave(rutas.fichero_clave(), "timon-demo-1")
        cfg = config.desde_dict({"general": {"escuchar": args.escuchar or "127.0.0.1:8041", "github": False,
                                             "comprobar_publicos": False, "proyectos": str(temporal / "nada")}})
        print("Demo: la clave es timon-demo-1")
        return _servir(cfg, Almacen(rutas.base_de_datos()), demo=True)

    try:
        cfg = config.cargar()
    except config.ErrorConfig as error:
        print(f"Error en la configuración: {error}", file=sys.stderr)
        return 2
    if args.escuchar:
        host, _, puerto = args.escuchar.rpartition(":")
        cfg.host, cfg.puerto = host or cfg.host, int(puerto)
    rutas.preparar()
    config.crear_plantilla()
    almacen = Almacen(rutas.base_de_datos())
    if args.orden == "resumen":
        return _resumen(cfg, almacen)
    if not rutas.fichero_clave().exists():
        print("Aún no hay clave: créala con «python3 -m timon clave» o desde la web abierta en este equipo.")
    time.tzset()
    return _servir(cfg, almacen)


if __name__ == "__main__":
    sys.exit(main())

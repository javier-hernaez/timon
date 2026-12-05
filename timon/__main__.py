"""Uso:

    python3 -m timon            arranca el panel (por defecto en http://127.0.0.1:8040/)
    python3 -m timon clave      pone o cambia la clave de acceso
    python3 -m timon clave-claude   pone la clave aparte para los encargos a Claude
                                    (--generar: la inventa Timón; --quitar: desactiva los encargos)
    python3 -m timon sesiones   lista las sesiones abiertas (--cerrar: las cierra todas)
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
from .seguridad import (
    MINIMO_CLAUDE,
    MINIMO_PANEL,
    GuardiaClaude,
    Sesiones,
    comprobar_clave,
    generar_clave,
    guardar_clave,
    leer_clave,
    problemas_clave,
)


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


def _pedir_clave(minimo: dict[str, int], distinta_de: Path, nombre_otra: str) -> str:
    otra = leer_clave(distinta_de)
    while True:
        clave = getpass.getpass("Clave: ")
        problemas = problemas_clave(clave, minimo)
        if problemas:
            print("No vale: " + "; ".join(problemas) + ".")
            continue
        if otra and comprobar_clave(clave, otra):
            print(f"Tiene que ser distinta de la {nombre_otra}.")
            continue
        if getpass.getpass("Repítela: ") != clave:
            print("No coinciden.")
            continue
        return clave


def _clave() -> int:
    rutas.preparar()
    print(f"Clave para entrar en Timón: al menos {MINIMO_PANEL['largo']} caracteres y difícil de adivinar.")
    clave = _pedir_clave(MINIMO_PANEL, rutas.fichero_clave_claude(), "clave de Claude")
    guardar_clave(rutas.fichero_clave(), clave)
    print(f"Guardada en {rutas.fichero_clave()}")
    if rutas.base_de_datos().exists():
        cerradas = Sesiones(Almacen(rutas.base_de_datos())).cerrar_todas()
        if cerradas:
            print(f"Cerradas {cerradas} sesiones abiertas con la clave anterior.")
    return 0


def _clave_claude(generar: bool, quitar: bool) -> int:
    """La clave de Claude solo se pone aquí, en la terminal: quien solo tenga la web no puede crearla ni cambiarla."""
    rutas.preparar()
    guardia = GuardiaClaude(Almacen(rutas.base_de_datos()), rutas.fichero_clave_claude())
    if quitar:
        rutas.fichero_clave_claude().unlink(missing_ok=True)
        guardia.reiniciar()
        print("Clave de Claude quitada: desde la web ya no se pueden encargar trabajos a Claude.")
        return 0
    if generar:
        clave = generar_clave()
        print("Clave de Claude (cópiala en tu gestor de contraseñas; no se vuelve a mostrar):\n")
        print(f"    {clave}\n")
    else:
        print(f"Clave para encargar trabajos a Claude desde la web: al menos {MINIMO_CLAUDE['largo']} caracteres, "
              "muy difícil de adivinar y distinta de la del panel.")
        print("Consejo: python3 -m timon clave-claude --generar crea una aleatoria.")
        clave = _pedir_clave(MINIMO_CLAUDE, rutas.fichero_clave(), "clave del panel")
    guardar_clave(rutas.fichero_clave_claude(), clave)
    guardia.reiniciar()
    print(f"Guardada en {rutas.fichero_clave_claude()}. Los bloqueos por intentos fallidos se han borrado.")
    return 0


def _sesiones(cerrar: bool) -> int:
    rutas.preparar()
    sesiones = Sesiones(Almacen(rutas.base_de_datos()))
    if cerrar:
        print(f"Cerradas {sesiones.cerrar_todas()} sesiones.")
        return 0
    lista = sesiones.lista()
    if not lista:
        print("No hay sesiones abiertas.")
    for sesion in lista:
        creada = time.strftime("%d-%m-%Y %H:%M", time.localtime(int(sesion["creada"])))  # type: ignore[arg-type]
        usada = time.strftime("%d-%m-%Y %H:%M", time.localtime(int(sesion["usada"] or sesion["creada"])))  # type: ignore[arg-type]
        print(f"- desde {sesion['ip'] or '?'}, abierta el {creada}, usada el {usada}\n  {sesion['agente'] or '(navegador desconocido)'}")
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
    parser.add_argument("orden", nargs="?", default="servir",
                        choices=["servir", "clave", "clave-claude", "sesiones", "rutas", "resumen", "demo"])
    parser.add_argument("--generar", action="store_true", help="clave-claude: crea una clave aleatoria")
    parser.add_argument("--quitar", action="store_true", help="clave-claude: quita la clave (desactiva los encargos)")
    parser.add_argument("--cerrar", action="store_true", help="sesiones: cierra todas las sesiones abiertas")
    parser.add_argument("--escuchar", help="host:puerto (sustituye al de la configuración)")
    parser.add_argument("-v", "--detalle", action="store_true", help="registro detallado")
    parser.add_argument("--version", action="version", version=f"Timón {__version__}")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.detalle else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.orden == "clave":
        return _clave()
    if args.orden == "clave-claude":
        return _clave_claude(args.generar, args.quitar)
    if args.orden == "sesiones":
        return _sesiones(args.cerrar)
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
        guardar_clave(rutas.fichero_clave_claude(), "timon-demo-claude-1")
        cfg = config.desde_dict({"general": {"escuchar": args.escuchar or "127.0.0.1:8041", "github": False,
                                             "comprobar_publicos": False, "proyectos": str(temporal / "nada")}})
        print("Demo: la clave es timon-demo-1 y la de Claude, timon-demo-claude-1")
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

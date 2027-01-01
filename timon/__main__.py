"""Uso:

    python3 -m timon            arranca el panel (por defecto en http://127.0.0.1:8040/)
    python3 -m timon clave      pone o cambia la contraseña del panel (si no se usa la de Centinela)
    python3 -m timon pase APP   crea el secreto para entrar en otra app sin contraseña (docs/pases.md)
                                (--en FICHERO: lo escribe allí; con --variable, como VARIABLE=… de un .env)
    python3 -m timon clave-claude   pone la clave aparte para los encargos a Claude
                                    (--generar: la inventa Timón; --quitar: desactiva los encargos)
    python3 -m timon sesiones   lista las sesiones abiertas (--cerrar: las cierra todas)
    python3 -m timon llaves     lista las llaves de acceso (--codigos: crea códigos de recuperación
                                nuevos; --quitar: las quita todas y vuelve a bastar la contraseña)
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

from . import __version__, config, pases, rutas
from .almacen import Almacen
from .llaves import Llaves
from .seguridad import (
    MINIMO_CLAUDE,
    MINIMO_PANEL,
    Cerradura,
    GuardiaClaude,
    Sesiones,
    comprobar_clave,
    escribir_privado,
    generar_clave,
    guardar_clave,
    leer_clave,
    problemas_clave,
)


def _servir(cfg: config.Config, almacen: Almacen, demo: bool = False) -> int:
    from .nucleo import Timon
    from .web import servidor

    if demo:
        from .demo import EquipoDemo, fuentes_demo

        timon = Timon(cfg, almacen, fuentes=fuentes_demo(almacen), equipo=EquipoDemo())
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


def _clave(cfg: config.Config, generar: bool) -> int:
    rutas.preparar()
    if Cerradura(rutas.fichero_clave(), cfg.clave_centinela, cfg.clave_propia).es_de_centinela:
        print("En Timón se entra con la contraseña de Centinela (clave_de_centinela en timon.toml).\n"
              "Para cambiarla, en la carpeta de Centinela: python3 -m centinela clave\n"
              "Para tener además una de Timón, pon clave_propia = true en timon.toml y repite esta orden.")
        return 0
    if generar:
        clave = generar_clave()
        print(f"Contraseña para entrar en Timón (cópiala en tu gestor de contraseñas; no se vuelve a mostrar):\n\n    {clave}\n")
    else:
        print(f"Contraseña para entrar en Timón: al menos {MINIMO_PANEL['largo']} caracteres y difícil de adivinar.")
        clave = _pedir_clave(MINIMO_PANEL, rutas.fichero_clave_claude(), "clave de Claude")
    guardar_clave(rutas.fichero_clave(), clave)
    print(f"Guardada en {rutas.fichero_clave()}")
    if rutas.base_de_datos().exists():
        cerradas = Sesiones(Almacen(rutas.base_de_datos())).cerrar_todas()
        if cerradas:
            print(f"Cerradas {cerradas} sesiones abiertas con la clave anterior.")
    return 0


def _pase(cfg: config.Config, app: str | None, en: str | None, variable: str | None, nuevo: bool) -> int:
    """Crea (o reutiliza) el secreto que comparten Timón y una app, y lo deja donde la app lo lea."""
    ajuste = next((a for a in cfg.apps if a.id == app), None)
    if not app or not ajuste:
        conocidas = ", ".join(a.id for a in cfg.apps) or "ninguna"
        print(f"Di qué app: python3 -m timon pase APP. En timon.toml están: {conocidas}.", file=sys.stderr)
        return 2
    rutas.preparar()
    habia = pases.secreto(app)
    secreto = habia if habia and not nuevo else pases.crear_secreto(app)
    print(f"Secreto {'de siempre' if secreto == habia else 'nuevo'} de {app} en {pases.fichero(app)}")
    if en:
        destino = Path(en).expanduser()
        try:
            if variable:
                pases.poner_en_env(destino, variable, secreto)
            else:
                escribir_privado(destino, secreto + "\n")
        except (OSError, ValueError) as error:
            print(f"No puedo escribirlo en {destino}: {error}", file=sys.stderr)
            return 1
        print(f"Escrito en {destino}{f' como {variable}' if variable else ''}. Reinicia la app para que lo lea.")
    if not ajuste.pase:
        print(f"Falta decir en timon.toml, en la app {app}, qué ruta acepta el pase: pase = \"/api/entrar/timon\"")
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


def _llaves(quitar: bool, codigos: bool) -> int:
    rutas.preparar()
    llaves = Llaves(Almacen(rutas.base_de_datos()), rutas.fichero_secreto())
    lista = llaves.lista()
    if not lista:
        print("No hay llaves de acceso. Se añaden desde la web, en Ajustes.")
        return 0
    if quitar:
        print(f"Quitadas {llaves.quitar_todas()} llaves. Para entrar en Timón vuelve a bastar la contraseña.")
        return 0
    if codigos:
        print("Códigos de recuperación (los de antes ya no valen y estos no se vuelven a mostrar). Con la contraseña y uno de\n"
              "ellos se entra si pierdes la llave; cada uno vale una vez:\n")
        print("\n".join(f"    {codigo}" for codigo in llaves.codigos_nuevos()))
        return 0
    for llave in lista:
        usada = time.strftime("usada el %d-%m-%Y %H:%M", time.localtime(llave["usada"])) if llave["usada"] else "sin usar"
        print(f"- {llave['nombre']}, para {llave['rp']}, creada el {time.strftime('%d-%m-%Y', time.localtime(llave['creada']))}, {usada}")
    print(f"Códigos de recuperación sin usar: {llaves.codigos_que_quedan()}")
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
    if publico["portada"]["detalle"]:
        print(publico["portada"]["detalle"])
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
                        choices=["servir", "clave", "clave-claude", "llaves", "pase", "sesiones", "rutas", "resumen", "demo"])
    parser.add_argument("app", nargs="?", help="pase: el id de la app en timon.toml")
    parser.add_argument("--en", metavar="FICHERO", help="pase: dónde dejar el secreto para que la app lo lea")
    parser.add_argument("--variable", help="pase: escribirlo en el fichero como VARIABLE=secreto (para un .env)")
    parser.add_argument("--nuevo", action="store_true", help="pase: cambia el secreto por otro")
    parser.add_argument("--generar", action="store_true", help="clave y clave-claude: crea una aleatoria")
    parser.add_argument("--quitar", action="store_true", help="clave-claude: quita la clave (desactiva los encargos); "
                                                              "llaves: quita todas las llaves de acceso")
    parser.add_argument("--codigos", action="store_true", help="llaves: crea códigos de recuperación nuevos")
    parser.add_argument("--cerrar", action="store_true", help="sesiones: cierra todas las sesiones abiertas")
    parser.add_argument("--escuchar", help="host:puerto (sustituye al de la configuración)")
    parser.add_argument("-v", "--detalle", action="store_true", help="registro detallado")
    parser.add_argument("--version", action="version", version=f"Timón {__version__}")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.detalle else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.orden == "clave-claude":
        return _clave_claude(args.generar, args.quitar)
    if args.orden == "sesiones":
        return _sesiones(args.cerrar)
    if args.orden == "llaves":
        return _llaves(args.quitar, args.codigos)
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
        from .demo import claude_de_mentira

        cfg = config.desde_dict({"general": {"escuchar": args.escuchar or "127.0.0.1:8041", "github": False,
                                             "comprobar_publicos": False, "proyectos": str(temporal / "nada")},
                                 "claude": {"orden": str(claude_de_mentira(temporal)), "carpeta": str(temporal), "aparte": False}})
        print("Demo: la clave es timon-demo-1 y la de Claude, timon-demo-claude-1")
        return _servir(cfg, Almacen(rutas.base_de_datos()), demo=True)

    try:
        cfg = config.cargar()
    except config.ErrorConfig as error:
        print(f"Error en la configuración: {error}", file=sys.stderr)
        return 2
    if args.orden == "clave":
        return _clave(cfg, args.generar)
    if args.orden == "pase":
        return _pase(cfg, args.app, args.en, args.variable, args.nuevo)
    if args.escuchar:
        host, _, puerto = args.escuchar.rpartition(":")
        cfg.host, cfg.puerto = host or cfg.host, int(puerto)
    rutas.preparar()
    config.crear_plantilla()
    almacen = Almacen(rutas.base_de_datos())
    if args.orden == "resumen":
        return _resumen(cfg, almacen)
    if not Cerradura(rutas.fichero_clave(), cfg.clave_centinela, cfg.clave_propia).puesta:
        print("Aún no hay contraseña: créala con «python3 -m timon clave» o desde la web abierta en este equipo.")
    time.tzset()
    return _servir(cfg, almacen)


if __name__ == "__main__":
    sys.exit(main())

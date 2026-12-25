"""«Lo que te toca»: convierte el estado de todo en una lista corta y ordenada de avisos.

Cada aviso tiene un id estable (para poder silenciarlo), una huella (si cambia,
el silencio «hasta que cambie» se levanta), un nivel y las acciones que tienen
sentido desde el panel.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from .config import Config
from .textos import fecha_corta, hace, lista_y, n
from .util import duracion

NIVELES = {"critico": 0, "aviso": 1, "info": 2}
CATEGORIAS = ["caida", "servidor", "copias", "github", "despliegue", "codigo", "pendiente", "docker", "timon"]


@dataclass
class Contexto:
    config: Config
    apps: list[dict[str, Any]]
    fuentes: dict[str, dict[str, Any]]
    pendientes: list[dict[str, Any]] = field(default_factory=list)
    despliegues: dict[str, dict[str, Any]] = field(default_factory=dict)
    ahora: float = field(default_factory=time.time)

    def datos(self, fuente: str) -> dict[str, Any] | None:
        return (self.fuentes.get(fuente) or {}).get("datos")

    def error(self, fuente: str) -> str | None:
        return (self.fuentes.get(fuente) or {}).get("error")

    def app_de_repo(self, repo: str) -> dict[str, Any] | None:
        return next((a for a in self.apps if a.get("repo") == repo), None)

    def app_de_contenedor(self, nombre: str) -> dict[str, Any] | None:
        return next((a for a in self.apps if nombre in a.get("contenedores", [])), None)

    def app(self, ident: str | None) -> dict[str, Any] | None:
        return next((a for a in self.apps if a["id"] == ident or a.get("centinela") == ident), None)


def _aviso(ident: str, nivel: str, categoria: str, titulo: str, *, app: str | None = None,
           detalle: str | None = None, desde: float | None = None, huella: str | None = None,
           acciones: list[dict[str, Any]] | None = None, enlace: str | None = None) -> dict[str, Any]:
    return {"id": ident, "nivel": nivel, "categoria": categoria, "titulo": titulo, "app": app,
            "detalle": detalle, "desde": desde, "huella": huella or titulo, "acciones": acciones or [],
            "enlace": enlace}


def _nombre(ctx: Contexto, ident: str | None, por_defecto: str) -> str:
    app = ctx.app(ident)
    return app["nombre"] if app else por_defecto


# ------------------------------------------------------------------ caídas
def _contenedores(ctx: Contexto) -> list[dict[str, Any]]:
    avisos: list[dict[str, Any]] = []
    datos = ctx.datos("docker")
    if ctx.error("docker"):
        return [_aviso("docker:error", "critico", "caida", "Docker no responde", detalle=ctx.error("docker"),
                       acciones=[{"tipo": "registros", "unidad": "docker.service", "usuario": False}])]
    if not datos:
        return avisos
    sueltos = []
    for c in datos["contenedores"]:
        app = ctx.app_de_contenedor(c["nombre"])
        app_id = app["id"] if app else None
        acciones = [{"tipo": "registros", "contenedor": c["nombre"]}]
        if not c["proyecto"] and c["estado"] != "running":
            sueltos.append(c)
            continue
        if c["una_vez"]:
            continue
        if c["estado"] in ("exited", "dead", "created") and (c["politica"] != "no" or app):
            motivo = "lo mató el sistema por falta de memoria" if c["oom"] else (
                f"terminó con código {c['codigo_salida']}" if c["codigo_salida"] else "está parado")
            avisos.append(_aviso(
                f"contenedor:{c['nombre']}", "critico", "caida", f"{c['nombre']} está parado", app=app_id,
                detalle=f"{motivo.capitalize()} {hace(c['terminado'], ctx.ahora)}.", desde=c["terminado"],
                huella=f"{c['estado']}:{c['terminado']}",
                acciones=acciones + [{"tipo": "contenedor", "accion": "arrancar", "contenedor": c["nombre"]}]))
        elif c["estado"] == "restarting":
            avisos.append(_aviso(
                f"contenedor:{c['nombre']}", "critico", "caida", f"{c['nombre']} se reinicia sin parar", app=app_id,
                detalle=f"Lleva {n(c['reinicios'], 'reinicio')}. Mira los registros para ver por qué falla al arrancar.",
                desde=c["iniciado"], acciones=acciones))
        elif c["salud"] == "unhealthy":
            avisos.append(_aviso(
                f"contenedor:{c['nombre']}", "critico", "caida", f"{c['nombre']} no pasa su comprobación de salud",
                app=app_id, detalle=c.get("salud_detalle") or "La comprobación de salud del contenedor falla.",
                desde=c["iniciado"], acciones=acciones + [
                    {"tipo": "contenedor", "accion": "reiniciar", "contenedor": c["nombre"]}]))
        elif c["estado"] == "running" and c["reinicios"] and c["iniciado"] and ctx.ahora - c["iniciado"] < 86400:
            avisos.append(_aviso(
                f"reinicios:{c['nombre']}", "aviso", "caida", f"{c['nombre']} se ha reiniciado solo", app=app_id,
                detalle=f"{n(c['reinicios'], 'reinicio')} desde que se creó; el último {hace(c['iniciado'], ctx.ahora)}.",
                desde=c["iniciado"], huella=str(c["reinicios"]), acciones=acciones))
    if sueltos:
        nombres = [c["nombre"] for c in sueltos]
        avisos.append(_aviso(
            "docker:sueltos", "info", "docker", f"{n(len(sueltos), 'contenedor parado', 'contenedores parados')} sin proyecto",
            detalle="Restos de pruebas o de órdenes sueltas: " + (
                lista_y(nombres) if len(nombres) <= 6 else ", ".join(nombres[:5]) + f" y {len(nombres) - 5} más") + ".",
            huella=",".join(sorted(nombres)), acciones=[{"tipo": "ir", "vista": "servicios", "etiqueta": "Revisar"}]))
    return avisos


def _consumo(ctx: Contexto) -> list[dict[str, Any]]:
    """Contenedores a punto de que el sistema los mate por pasarse de su memoria."""
    avisos = []
    for nombre, c in ((ctx.datos("consumo") or {}).get("contenedores") or {}).items():
        if not c["limite"] or c["memoria"] < 0.9 * c["limite"]:
            continue
        app = ctx.app_de_contenedor(nombre)
        avisos.append(_aviso(
            f"memoria:{nombre}", "aviso", "docker", f"{nombre} está casi sin memoria", app=app["id"] if app else None,
            detalle=f"Usa más del 90 % de los {c['limite'] / 1024**2:.0f} MB que tiene de límite; si llega al final, "
            "el sistema lo mata.", acciones=[{"tipo": "registros", "contenedor": nombre},
                                             {"tipo": "ir", "vista": "servidor", "etiqueta": "Ver consumo"}]))
    return avisos


def _imagenes(ctx: Contexto) -> list[dict[str, Any]]:
    contenedores = {c["nombre"]: c for c in (ctx.datos("docker") or {}).get("contenedores", [])}
    avisos, a_mano = [], []
    for imagen in (ctx.datos("imagenes") or {}).get("imagenes") or []:
        viejos = [contenedores[v] for v in imagen["viejos"] if v in contenedores]
        propios = [c["nombre"] for c in viejos if not c["watchtower"]]
        solos = [c["nombre"] for c in viejos if c["watchtower"]]
        if propios:
            a_mano.append((imagen, propios))
        # Lo normal es que Watchtower la aplique en minutos. Si pasa un día, es que no lo está haciendo.
        if solos and ctx.ahora - imagen["desde"] > 86400:
            app = ctx.app_de_contenedor(solos[0])
            avisos.append(_aviso(
                f"imagen:{imagen['imagen']}", "aviso", "despliegue", f"Watchtower no está actualizando {lista_y(solos)}",
                app=app["id"] if app else None, desde=imagen["desde"], huella=str(imagen["desde"]),
                detalle=f"Hay una imagen nueva de {imagen['imagen'].partition('@')[0]} desde {hace(imagen['desde'], ctx.ahora)} y sigue con la "
                "anterior. Mira los registros de Watchtower."))
    if a_mano:
        avisos.append(_aviso(
            "docker:imagenes", "info", "docker",
            f"{n(len(a_mano), 'imagen', 'imágenes')} con versión nueva", desde=min(i["desde"] for i, _ in a_mano),
            detalle="; ".join(f"{i['imagen'].partition('@')[0]} ({lista_y(nombres)})" for i, nombres in a_mano[:4])
            + ("…" if len(a_mano) > 4 else "."),
            huella=",".join(f"{i['imagen']}:{i['desde']}" for i, _ in a_mano),
            acciones=[{"tipo": "ir", "vista": "servicios", "etiqueta": "Ver contenedores"}]))
    return avisos


def _centinela(ctx: Contexto, docker: list[dict[str, Any]]) -> list[dict[str, Any]]:
    avisos: list[dict[str, Any]] = []
    if ctx.error("centinela"):
        return [_aviso("centinela:error", "aviso", "timon", "No se puede leer Centinela", detalle=ctx.error("centinela"))]
    datos = ctx.datos("centinela")
    if not datos:
        return avisos
    if datos.get("ultima_ronda") and ctx.ahora - datos["ultima_ronda"] > 300:
        avisos.append(_aviso(
            "centinela:parado", "critico", "caida", "Centinela ha dejado de comprobar",
            detalle=f"Su última comprobación es de {hace(datos['ultima_ronda'], ctx.ahora)}; mientras tanto nadie vigila las apps.",
            desde=datos["ultima_ronda"], acciones=[
                {"tipo": "registros", "unidad": "centinela.service", "usuario": True},
                {"tipo": "unidad", "accion": "reiniciar", "unidad": "centinela.service"}]))
        return avisos
    for c in datos["comprobaciones"]:
        app = ctx.app(c["app"])
        app_id = app["id"] if app else c["app"]
        nombre_app = app["nombre"] if app else c["app"]
        acciones: list[dict[str, Any]] = [{"tipo": "app", "app": app_id}]
        if app and app.get("contenedores"):
            principal = next((x for x in app["contenedores"] if "app" in x), app["contenedores"][0])
            acciones.append({"tipo": "registros", "contenedor": principal})
        if c["incidente"]:
            relacionados = [d for d in docker if d["app"] == app_id and d["categoria"] == "caida"]
            detalle = c["incidente"]["detalle"] or c["detalle"]
            if relacionados:
                detalle += ". " + " ".join(d["titulo"] + "." for d in relacionados)
                for d in relacionados:
                    acciones.extend(a for a in d["acciones"] if a not in acciones)
                    docker.remove(d)
            avisos.append(_aviso(
                f"centinela:{c['clave']}", "critico", "caida", f"{nombre_app}: falla «{c['nombre']}»", app=app_id,
                detalle=f"{detalle} desde {hace(c['incidente']['inicio'], ctx.ahora)}.",
                desde=c["incidente"]["inicio"], huella=str(c["incidente"]["id"]), acciones=acciones,
                enlace=ctx.config.centinela_url))
        elif not c["ok"]:
            avisos.append(_aviso(
                f"centinela:{c['clave']}", "aviso", "caida", f"{nombre_app}: «{c['nombre']}» acaba de fallar", app=app_id,
                detalle=f"{c['detalle']}. Centinela lo confirmará en la próxima ronda.", desde=c["ts"],
                huella=f"fallo:{c['ts']}", acciones=acciones))
    return avisos


def _systemd(ctx: Contexto) -> list[dict[str, Any]]:
    avisos: list[dict[str, Any]] = []
    datos = ctx.datos("systemd")
    if not datos:
        return avisos
    por_nombre = {(u["usuario"], u["nombre"]): u for u in datos["unidades"]}
    vistos = set()
    for usuario, lista in ((True, datos["fallidas_usuario"]), (False, datos["fallidas_sistema"])):
        for nombre in lista:
            unidad = por_nombre.get((usuario, nombre)) or {}
            vistos.add((usuario, nombre))
            acciones: list[dict[str, Any]] = [{"tipo": "registros", "unidad": nombre, "usuario": usuario}]
            if usuario:
                acciones.append({"tipo": "unidad", "accion": "reiniciar", "unidad": nombre})
            app = next((a for a in ctx.apps if nombre in a["unidades"]), None)
            avisos.append(_aviso(
                f"unidad:{nombre}", "critico", "caida", f"{nombre} ha fallado", app=app["id"] if app else None,
                detalle=(unidad.get("descripcion") or "") + (" (servicio del sistema; reiniciarlo pide sudo)." if not usuario else "."),
                desde=unidad.get("desde"), huella=str(unidad.get("desde")), acciones=acciones))
    for unidad in datos["unidades"]:
        clave = (unidad["usuario"], unidad["nombre"])
        if clave in vistos:
            continue
        app = next((a for a in ctx.apps if unidad["nombre"] in a["unidades"]), None)
        app_id = app["id"] if app else None
        es_timer = unidad["nombre"].endswith(".timer")
        if (unidad["activo"] == "inactive" and unidad.get("habilitada") == "enabled"
                and unidad.get("tipo") not in ("oneshot",) and not unidad.get("programada")):
            avisos.append(_aviso(
                f"unidad:{unidad['nombre']}", "critico" if not es_timer else "aviso", "caida",
                f"{unidad['nombre']} está parado" if not es_timer else f"La tarea {unidad['nombre']} está desactivada",
                app=app_id, detalle=unidad.get("descripcion"), desde=unidad.get("desde"),
                acciones=[{"tipo": "registros", "unidad": unidad["nombre"], "usuario": unidad["usuario"]}] + (
                    [{"tipo": "unidad", "accion": "arrancar", "unidad": unidad["nombre"]}] if unidad["usuario"] else [])))
        if es_timer and unidad.get("ultimo_resultado") not in (None, "success"):
            servicio = unidad.get("activa") or unidad["nombre"]
            avisos.append(_aviso(
                f"tarea:{unidad['nombre']}", "critico", "caida", f"La última ejecución de {servicio} falló",
                app=app_id, detalle=f"Resultado: {unidad['ultimo_resultado']}, código {unidad.get('ultimo_codigo')}.",
                desde=unidad.get("ultima"), huella=str(unidad.get("ultima")),
                acciones=[{"tipo": "registros", "unidad": servicio, "usuario": unidad["usuario"]}]))
    return avisos


def _publicos(ctx: Contexto, centinela: list[dict[str, Any]]) -> list[dict[str, Any]]:
    avisos: list[dict[str, Any]] = []
    datos = ctx.datos("publicos")
    if not datos:
        return avisos
    caidas = {a["app"] for a in centinela if a["nivel"] == "critico"}
    for app_id, sondeo in datos["sondeos"].items():
        v4, v6 = sondeo["ipv4"], sondeo["ipv6"]
        nombre = _nombre(ctx, app_id, app_id)
        if v4["estado"] == "bloqueado":
            avisos.append(_aviso(
                f"publico:{app_id}:bloqueo", "aviso", "caida", f"{nombre}: el operador la bloquea por IPv4",
                app=app_id, detalle="Quien entre por IPv4 ve una página de bloqueo con un certificado falso. Suele ser un "
                "bloqueo temporal a IP de Cloudflare en días de partido; tu servidor está bien."
                + (" Por IPv6 funciona." if v6["estado"] == "ok" else ""),
                desde=sondeo["ts"], huella="bloqueo", enlace=sondeo["url"]))
        elif app_id in caidas:
            continue
        elif v4["estado"] in ("error", "certificado") and v6["estado"] == "ok":
            avisos.append(_aviso(
                f"publico:{app_id}:ipv4", "aviso", "caida", f"{nombre} no responde por IPv4", app=app_id,
                detalle=f"{v4['detalle']}. Por IPv6 sí responde.", desde=sondeo["ts"], huella=v4["estado"],
                enlace=sondeo["url"]))
        elif v4["estado"] in ("error", "certificado") and v6["estado"] in ("error", "certificado", "sin_dns"):
            avisos.append(_aviso(
                f"publico:{app_id}", "critico", "caida", f"{nombre} no responde desde internet", app=app_id,
                detalle=v4["detalle"] + ".", desde=sondeo["ts"], huella=v4["estado"], enlace=sondeo["url"]))
    return avisos


# --------------------------------------------------------------- servidor
def _servidor(ctx: Contexto) -> list[dict[str, Any]]:
    avisos: list[dict[str, Any]] = []
    datos = ctx.datos("sistema")
    if not datos:
        return avisos
    umbral = ctx.config.avisos
    for disco in datos["discos"]:
        if disco["uso"] >= max(95, umbral.disco):
            nivel = "critico"
        elif disco["uso"] >= umbral.disco:
            nivel = "aviso"
        else:
            continue
        avisos.append(_aviso(
            f"disco:{disco['punto']}", nivel, "servidor", f"El disco {disco['punto']} está al {disco['uso']:.0f} %",
            detalle=f"Quedan {_bytes(disco['libre'])} libres.", huella=f"{nivel}",
            acciones=[{"tipo": "ir", "vista": "servidor", "etiqueta": "Ver espacio"}]))
    if datos.get("temperatura") and datos["temperatura"] >= umbral.temperatura:
        avisos.append(_aviso(
            "temperatura", "aviso", "servidor", f"La CPU está a {datos['temperatura']:.0f} °C",
            detalle="Mira si algo está tirando de la CPU o si el equipo respira bien.", huella="caliente"))
    memoria = datos.get("memoria") or {}
    if memoria.get("uso") and memoria["uso"] >= 92:
        avisos.append(_aviso("memoria", "aviso", "servidor", f"La memoria está al {memoria['uso']:.0f} %",
                             detalle="Con tan poco margen el sistema puede empezar a matar procesos.", huella="llena"))
    red = datos.get("red") or {}
    if red and not red.get("inalambrica") and red.get("velocidad") and red["velocidad"] < 1000:
        avisos.append(_aviso(
            "red:velocidad", "aviso", "servidor", f"La red va a {red['velocidad']} Mb/s",
            detalle=f"La tarjeta {red['interfaz']} admite más. Suele ser el cable o el puerto del router.",
            huella=str(red["velocidad"])))
    if red.get("caidas_hoy"):
        avisos.append(_aviso(
            "red:caidas", "aviso", "servidor", f"La red se ha cortado {n(red['caidas_hoy'], 'vez', 'veces')} hoy",
            detalle=f"El enlace de {red['interfaz']} se cayó y volvió. Si se repite, revisa el cable.",
            huella=str(red["caidas_hoy"])))
    encendidos = datos.get("encendidos") or []
    if encendidos:
        actual = encendidos[-1]
        if actual.get("corte") and ctx.ahora - actual["inicio"] < 2 * 86400:
            apagado = actual.get("apagado") or 0
            fin_anterior = actual["inicio"] - apagado
            if apagado < 180:
                detalle = (f"Se cortó {fecha_corta(fin_anterior, ctx.ahora)} y arrancó de nuevo "
                           f"{duracion(apagado)} después. Mira si alguna app se quedó a medias.")
            else:
                detalle = (f"Se cortó {fecha_corta(fin_anterior, ctx.ahora)} y estuvo apagado {duracion(apagado)}. "
                           "Si fue un corte de luz y no volvió solo, revisa en la BIOS que se encienda al volver la corriente.")
            avisos.append(_aviso(
                f"arranque:{actual['id']}", "aviso", "servidor", "El servidor se apagó de golpe",
                detalle=detalle,
                desde=actual["inicio"], acciones=[{"tipo": "ir", "vista": "servidor", "etiqueta": "Ver encendidos"}]))
    disco_docker = ctx.datos("docker_disco")
    if disco_docker:
        recuperable = (disco_docker["imagenes"]["recuperable"] + disco_docker["cache"]["recuperable"]
                       + disco_docker["contenedores"]["recuperable"])
        uso_disco = max((d["uso"] for d in datos["discos"]), default=0)
        # Con el disco holgado, unos GB de imágenes guardadas no son un problema.
        if recuperable > 30 * 1024**3 or (recuperable > 5 * 1024**3 and uso_disco >= 60):
            avisos.append(_aviso(
                "docker:espacio", "info", "docker", f"Docker puede liberar {_bytes(recuperable)}",
                detalle=f"{n(disco_docker['imagenes']['sin_usar'], 'imagen', 'imágenes')} sin usar por ningún contenedor "
                f"y {_bytes(disco_docker['cache']['recuperable'])} de caché de compilación. Ojo: algunas son "
                "herramientas que solo se usan de vez en cuando.",
                huella=str(round(recuperable / 1024**3)), acciones=[{"tipo": "ir", "vista": "servidor", "etiqueta": "Ver espacio"}]))
    return avisos


def _bytes(valor: float) -> str:
    for unidad in ("B", "KB", "MB", "GB", "TB"):
        if valor < 1024 or unidad == "TB":
            texto = f"{valor:.1f}" if unidad in ("GB", "TB") and valor < 100 else f"{valor:.0f}"
            return f"{texto.replace('.', ',')} {unidad}"
        valor /= 1024
    return ""


# ------------------------------------------------------------------- copias
def _copias(ctx: Contexto) -> list[dict[str, Any]]:
    datos = ctx.datos("copias")
    if not datos:
        return []
    avisos = []
    ultima, prueba = datos.get("ultima"), datos.get("prueba")
    if not ultima:
        avisos.append(_aviso("copias:ninguna", "aviso", "copias", "No hay ninguna copia registrada"))
    elif ultima["resultado"] != "ok":
        avisos.append(_aviso("copias:fallo", "critico", "copias", "La última copia de seguridad falló",
                             detalle=f"Fue {fecha_corta(ultima['ts'], ctx.ahora)}.", desde=ultima["ts"],
                             huella=str(ultima["ts"]), acciones=[{"tipo": "registros", "unidad": "copias.service", "usuario": True}]))
    elif ctx.ahora - ultima["ts"] > 36 * 3600:
        avisos.append(_aviso("copias:vieja", "critico", "copias", f"La última copia es de {hace(ultima['ts'], ctx.ahora)}",
                             detalle="Debería hacerse cada noche. Mira si la tarea programada sigue activa.",
                             desde=ultima["ts"], huella=str(ultima["ts"]),
                             acciones=[{"tipo": "registros", "unidad": "copias.service", "usuario": True}]))
    if prueba and prueba["resultado"] != "ok":
        avisos.append(_aviso("copias:prueba", "critico", "copias", "La prueba de restauración falló",
                             desde=prueba["ts"], huella=str(prueba["ts"])))
    elif prueba and ctx.ahora - prueba["ts"] > 40 * 86400:
        avisos.append(_aviso("copias:prueba", "aviso", "copias",
                             f"Hace {duracion(ctx.ahora - prueba['ts'])} que no se prueba a restaurar",
                             detalle="Una copia que no se ha probado a restaurar no es de fiar.", huella=str(prueba["ts"])))
    return avisos


# ------------------------------------------------------------------- código
def _git(ctx: Contexto) -> list[dict[str, Any]]:
    avisos: list[dict[str, Any]] = []
    datos = ctx.datos("git")
    if not datos:
        return avisos
    horas = ctx.config.avisos.cambios_horas
    for repo in datos["repos"]:
        nombre = repo["nombre"]
        app = ctx.app_de_repo(nombre)
        app_id = app["id"] if app else None
        ver = [{"tipo": "repo", "repo": nombre}]
        if repo.get("error"):
            avisos.append(_aviso(f"repo:{nombre}:error", "aviso", "codigo", f"No se puede leer el repo {nombre}",
                                 app=app_id, detalle=repo["error"]))
            continue
        cambios = repo["cambios"]
        if repo.get("operacion"):
            avisos.append(_aviso(f"repo:{nombre}:operacion", "aviso", "codigo", f"{nombre}: {repo['operacion']}",
                                 app=app_id, detalle="Termínala o abórtala antes de seguir trabajando.", acciones=ver))
        if cambios["total"]:
            antiguo = cambios.get("desde")
            viejo = antiguo and ctx.ahora - antiguo > horas * 3600
            partes = []
            if cambios["conflictos"]:
                partes.append(n(cambios["conflictos"], "con conflicto", "con conflicto"))
            if cambios["preparados"]:
                partes.append(n(cambios["preparados"], "preparado", "preparados"))
            if cambios["nuevos"]:
                partes.append(n(cambios["nuevos"], "nuevo", "nuevos"))
            detalle = (lista_y(partes).capitalize() + ". " if partes else "")
            detalle += f"El cambio más antiguo es de {hace(antiguo, ctx.ahora)}." if antiguo else ""
            if repo.get("rama"):
                detalle += f" Rama {repo['rama']}."
            avisos.append(_aviso(
                f"repo:{nombre}:cambios", "aviso" if viejo or cambios["conflictos"] else "info", "codigo",
                f"{nombre}: {n(cambios['total'], 'fichero', 'ficheros')} sin commitear", app=app_id,
                detalle=detalle.strip(), desde=antiguo, huella=str(cambios["total"]), acciones=ver))
        if repo["delante"]:
            ultimo = repo["commits_sin_subir"][0] if repo["commits_sin_subir"] else None
            avisos.append(_aviso(
                f"repo:{nombre}:sin_subir", "aviso", "codigo",
                f"{nombre}: {n(repo['delante'], 'commit', 'commits')} sin subir", app=app_id,
                detalle=f"En {repo['rama']}" + (f"; el último, «{ultimo['asunto']}»." if ultimo else "."),
                desde=repo["commits_sin_subir"][-1]["ts"] if repo["commits_sin_subir"] else None,
                huella=repo.get("oid"), acciones=ver))
        if repo.get("sin_subir"):
            avisos.append(_aviso(
                f"repo:{nombre}:rama_local", "aviso", "codigo", f"{nombre}: la rama {repo['rama']} solo existe aquí",
                app=app_id, detalle="No tiene rama en el remoto. Súbela con git push -u origin " + repo["rama"] + ".",
                huella=repo.get("rama"), acciones=ver))
        if repo.get("sin_remoto"):
            avisos.append(_aviso(
                f"repo:{nombre}:sin_remoto", "info", "codigo", f"{nombre} no está en GitHub", app=app_id,
                detalle="El repo no tiene remoto: todo su historial está solo en este equipo.", acciones=ver))
        if repo["detras"]:
            avisos.append(_aviso(
                f"repo:{nombre}:por_bajar", "info", "codigo", f"{nombre}: {n(repo['detras'], 'commit', 'commits')} por bajar",
                app=app_id, detalle=f"El remoto de {repo['rama']} va por delante de tu copia.", huella=repo.get("upstream"),
                acciones=ver))
        otras = [r for r in repo["ramas"] if not r["actual"] and r["delante"]]
        if otras:
            avisos.append(_aviso(
                f"repo:{nombre}:otras_ramas", "info", "codigo", f"{nombre}: {n(len(otras), 'rama', 'ramas')} con commits sin subir",
                app=app_id, detalle=lista_y([f"{r['nombre']} (+{r['delante']})" for r in otras[:5]]) + ".",
                huella=",".join(f"{r['nombre']}:{r['delante']}" for r in otras), acciones=ver))
        huerfanas = [r["nombre"] for r in repo["ramas"] if r["desaparecida"]]
        if huerfanas:
            avisos.append(_aviso(
                f"repo:{nombre}:huerfanas", "info", "codigo",
                f"{nombre}: {n(len(huerfanas), 'rama local', 'ramas locales')} sin remoto",
                app=app_id, detalle=f"Su rama en GitHub ya no existe (normalmente porque se fusionó): {lista_y(huerfanas[:5])}.",
                huella=",".join(huerfanas), acciones=ver))
        if repo["stash"]:
            avisos.append(_aviso(
                f"repo:{nombre}:stash", "info", "codigo", f"{nombre}: {n(repo['stash'], 'cambio guardado', 'cambios guardados')} en stash",
                app=app_id, detalle="Trabajo apartado con git stash que quizá ya no necesites.",
                huella=str(repo["stash"]), acciones=ver))
        if repo.get("sin_publicar"):
            avisos.append(_aviso(
                f"repo:{nombre}:sin_publicar", "info", "despliegue",
                f"{nombre}: {n(repo['sin_publicar'], 'commit', 'commits')} en develop sin publicar",
                app=app_id, detalle=f"develop va por delante de {repo['principal']}.", huella=str(repo["sin_publicar"]),
                acciones=ver))
        if repo["worktrees"]:
            avisos.append(_aviso(
                f"repo:{nombre}:worktrees", "info", "codigo", f"{nombre}: {n(len(repo['worktrees']), 'worktree', 'worktrees')} además del principal",
                app=app_id, detalle=lista_y([w.get("rama") or w["ruta"] for w in repo["worktrees"][:4]]) + ".",
                huella=",".join(w["ruta"] for w in repo["worktrees"]), acciones=ver))
    return avisos


def _despliegues(ctx: Contexto) -> list[dict[str, Any]]:
    avisos = []
    compose = ctx.datos("compose") or {}
    for proyecto, info in (compose.get("proyectos") or {}).items():
        app = next((a for a in ctx.apps if a.get("docker") == proyecto), None)
        nombre = app["nombre"] if app else proyecto
        if info["desfasados"]:
            avisos.append(_aviso(
                f"compose:{proyecto}", "aviso", "despliegue", f"{nombre}: cambios del compose sin aplicar",
                app=app["id"] if app else None,
                detalle=f"El docker-compose.yml ha cambiado y {lista_y(info['desfasados'])} sigue con la configuración "
                "anterior (Watchtower solo cambia la imagen).",
                huella=",".join(info["desfasados"]),
                acciones=[{"tipo": "copiar", "texto": f"cd {info['carpeta']} && docker compose up -d",
                           "etiqueta": "Copiar orden"}]))
    for app_id, info in ctx.despliegues.items():
        if info.get("pendientes"):
            nombre = _nombre(ctx, app_id, app_id)
            avisos.append(_aviso(
                f"despliegue:{app_id}", "aviso" if info.get("viejo") else "info", "despliegue",
                f"{nombre}: {n(info['pendientes'], 'commit', 'commits')} de {info['rama']} sin desplegar", app=app_id,
                detalle=f"El contenedor lleva {info['revision'][:7]}. Si el CI publicó la imagen, Watchtower debería "
                "haberla aplicado; si no, mira el CI.", huella=f"{info['revision']}:{info['destino']}",
                acciones=[{"tipo": "app", "app": app_id}]))
    return avisos


def _github(ctx: Contexto) -> list[dict[str, Any]]:
    avisos: list[dict[str, Any]] = []
    if ctx.error("github"):
        return [_aviso("github:error", "aviso", "timon", "No se puede consultar GitHub", detalle=ctx.error("github"),
                       acciones=[{"tipo": "copiar", "texto": "gh auth login", "etiqueta": "Copiar orden"}])]
    datos = ctx.datos("github")
    if not datos:
        return avisos
    for repo in datos["repos"]:
        if repo.get("error") or repo.get("archivado"):
            continue
        slug = repo["slug"]
        local = next((a for a in ctx.apps if a.get("repo") and _slug_app(ctx, a) == slug), None)
        app_id = local["id"] if local else None
        nombre = local["nombre"] if local else slug.split("/")[1]
        for clave, rama, nivel in (("ci_principal", repo["principal"], "critico"), ("ci_develop", "develop", "aviso")):
            ci = repo.get(clave)
            if ci and ci["estado"] == "fallo":
                nombres = [f["nombre"] for f in ci["fallos"] if f.get("nombre")]
                avisos.append(_aviso(
                    f"ci:{slug}:{rama}", nivel, "github", f"{nombre}: CI en rojo en {rama}", app=app_id,
                    detalle=("Falla " + lista_y(nombres[:4]) + ".") if nombres else "Algún paso del CI ha fallado.",
                    huella=ci["sha"], enlace=(ci["fallos"][0].get("url") if ci["fallos"] else f"{repo['url']}/actions")))
        prs = repo["prs"]
        humanos = [p for p in prs if not p["dependabot"] and not p["borrador"]]
        robots = [p for p in prs if p["dependabot"]]
        if humanos:
            detalle = lista_y([f"#{p['numero']} {p['titulo']}" for p in humanos[:3]])
            avisos.append(_aviso(
                f"prs:{slug}", "aviso", "github", f"{nombre}: {n(len(humanos), 'PR abierto', 'PR abiertos')}", app=app_id,
                detalle=detalle + ("…" if len(humanos) > 3 else "."), huella=",".join(str(p["numero"]) for p in humanos),
                enlace=f"{repo['url']}/pulls"))
        if robots:
            rojos = sum(1 for p in robots if p["ci"] == "fallo")
            avisos.append(_aviso(
                f"dependabot:{slug}", "info", "github",
                f"{nombre}: {n(len(robots), 'actualización', 'actualizaciones')} de Dependabot", app=app_id,
                detalle=(f"{n(rojos, 'tiene', 'tienen')} el CI en rojo. " if rojos else "") + "Revisa y fusiona las que pasen.",
                huella=",".join(str(p["numero"]) for p in robots),
                enlace=f"{repo['url']}/pulls?q=is%3Apr+is%3Aopen+author%3Aapp%2Fdependabot"))
    notificaciones = datos.get("notificaciones") or []
    if notificaciones:
        avisos.append(_aviso(
            "github:notificaciones", "info", "github",
            f"{n(len(notificaciones), 'notificación', 'notificaciones')} sin leer en GitHub",
            detalle=lista_y([x["titulo"] for x in notificaciones[:3] if x.get("titulo")]) + ".",
            huella=",".join(sorted(str(x["id"]) for x in notificaciones)), enlace="https://github.com/notifications"))
    return avisos


def _slug_app(ctx: Contexto, app: dict[str, Any]) -> str | None:
    datos = ctx.datos("git") or {}
    repo = next((r for r in datos.get("repos", []) if r["nombre"] == app.get("repo")), None)
    return repo.get("github") if repo else None


# --------------------------------------------------------------- pendientes
def _pendientes(ctx: Contexto) -> list[dict[str, Any]]:
    hoy = date.fromtimestamp(ctx.ahora).isoformat()
    avisos = []
    for tarea in ctx.pendientes:
        if not tarea.get("vence") or tarea.get("hecho"):
            continue
        if tarea["vence"] < hoy:
            nivel, titulo = "aviso", f"Vencido: {tarea['titulo']}"
        elif tarea["vence"] == hoy:
            nivel, titulo = "info", f"Para hoy: {tarea['titulo']}"
        else:
            continue
        avisos.append(_aviso(
            f"pendiente:{tarea['id']}", nivel, "pendiente", titulo, app=tarea.get("app"),
            detalle=tarea.get("notas") or None, huella=tarea["vence"],
            acciones=[{"tipo": "completar", "pendiente": tarea["id"]}]))
    return avisos


def _fuentes(ctx: Contexto) -> list[dict[str, Any]]:
    avisos = []
    nombres = {"sistema": "el estado del servidor", "systemd": "los servicios de systemd", "git": "los repos",
               "copias": "las copias", "publicos": "los accesos públicos", "compose": "los docker-compose",
               "docker_disco": "el espacio de Docker", "puertos": "los puertos",
               "consumo": "el consumo de los contenedores", "imagenes": "las versiones de las imágenes"}
    for fuente, texto in nombres.items():
        error = ctx.error(fuente)
        if error:
            avisos.append(_aviso(f"fuente:{fuente}", "aviso", "timon", f"No se pueden leer {texto}", detalle=error))
    return avisos


def calcular(ctx: Contexto) -> list[dict[str, Any]]:
    docker = _contenedores(ctx)
    centinela = _centinela(ctx, docker)
    avisos = (centinela + docker + _systemd(ctx) + _publicos(ctx, centinela) + _servidor(ctx) + _copias(ctx)
              + _consumo(ctx) + _imagenes(ctx)
              + _git(ctx) + _despliegues(ctx) + _github(ctx) + _pendientes(ctx) + _fuentes(ctx))
    vistos, unicos = set(), []
    for aviso in avisos:
        if aviso["id"] not in vistos:
            vistos.add(aviso["id"])
            unicos.append(aviso)
    unicos.sort(key=lambda a: (NIVELES[a["nivel"]], CATEGORIAS.index(a["categoria"]), -(a["desde"] or 0)))
    return unicos


def frase(avisos: list[dict[str, Any]], apps: list[dict[str, Any]]) -> dict[str, str]:
    """Titular y subtítulo de la portada, en una frase que se lea de corrido."""
    criticos = [a for a in avisos if a["nivel"] == "critico"]
    resto = [a for a in avisos if a["nivel"] != "critico"]
    if criticos:
        apps_caidas = {a["app"] for a in criticos if a["categoria"] == "caida" and a["app"]}
        if len(criticos) == 1:
            titular = criticos[0]["titulo"] + "."
        elif len(apps_caidas) == 1 and all(a["app"] in apps_caidas for a in criticos):
            nombre = next((x["nombre"] for x in apps if x["id"] in apps_caidas), "Una app")
            titular = f"{nombre} tiene {n(len(criticos), 'problema', 'problemas')}."
        else:
            titular = f"Hay {n(len(criticos), 'problema', 'problemas')} ahora mismo."
        tono = "critico"
    elif any(a["nivel"] == "aviso" for a in resto):
        titular, tono = "Todo funciona.", "aviso"
    else:
        titular, tono = "Todo en orden.", "ok"

    partes = []
    cuenta = lambda categoria, nivel=None: [a for a in resto if a["categoria"] == categoria and (not nivel or a["nivel"] == nivel)]
    sin_commitear = [a for a in resto if a["id"].endswith(":cambios")]
    sin_subir = [a for a in resto if a["id"].endswith(":sin_subir")]
    if sin_commitear:
        partes.append(f"{n(len(sin_commitear), 'repo', 'repos')} con cambios sin commitear")
    if sin_subir:
        partes.append(f"{n(len(sin_subir), 'repo', 'repos')} con commits sin subir")
    prs = [a for a in cuenta("github") if a["id"].startswith(("prs:", "dependabot:"))]
    if prs:
        partes.append(f"{n(len(prs), 'repo', 'repos')} con PR esperando")
    despliegue = cuenta("despliegue", "aviso")
    if despliegue:
        partes.append(n(len(despliegue), "despliegue pendiente", "despliegues pendientes"))
    vencidos = [a for a in cuenta("pendiente") if a["nivel"] == "aviso"]
    if vencidos:
        partes.append(n(len(vencidos), "pendiente vencido", "pendientes vencidos"))
    if len(criticos) == 1 and criticos[0].get("detalle"):
        subtitulo = criticos[0]["detalle"] + (f" Además, tienes {lista_y(partes)}." if partes else "")
    elif len(criticos) > 1:
        subtitulo = lista_y([a["titulo"] for a in criticos[:3]]) + ("…" if len(criticos) > 3 else ".")
    elif partes:
        subtitulo = ("Además, tienes " if criticos else "Tienes ") + lista_y(partes) + "."
    elif tono == "ok":
        subtitulo = "Nada caído, nada sin commitear, nada esperando."
    else:
        subtitulo = "Nada caído; abajo tienes lo que queda por revisar."
    return {"titular": titular, "subtitulo": subtitulo, "tono": tono}

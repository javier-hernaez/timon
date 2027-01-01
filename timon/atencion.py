"""«Lo que te toca»: convierte el estado de todo en una lista corta y ordenada de avisos.

Cada aviso tiene un id estable (para poder silenciarlo), una huella (si cambia,
el silencio «hasta que cambie» se levanta), un nivel y las acciones que tienen
sentido desde el panel.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .config import Config
from .textos import fecha_corta, hace, lista_y, mayuscula, n
from .util import FIJO, duracion

NIVELES = {"critico": 0, "aviso": 1, "info": 2}
# Una actualización para el contenedor unos segundos antes de poner el nuevo: si vuelve en este rato, no es una caída.
GRACIA = 60
OLVIDO = 14 * 86400  # sin usar un worktree este tiempo, se da por olvidado
CATEGORIAS = ["seguridad", "caida", "servidor", "copias", "github", "despliegue", "codigo", "pendiente", "docker", "timon"]


@dataclass
class Contexto:
    config: Config
    apps: list[dict[str, Any]]
    fuentes: dict[str, dict[str, Any]]
    pendientes: list[dict[str, Any]] = field(default_factory=list)
    despliegues: dict[str, dict[str, Any]] = field(default_factory=dict)
    clave_debil: bool = False  # se entra con la de Centinela y es corta o fácil de adivinar
    sin_llave: bool = False  # sale a internet y para entrar basta la contraseña
    ahora: float = field(default_factory=time.time)

    def datos(self, fuente: str) -> dict[str, Any] | None:
        return (self.fuentes.get(fuente) or {}).get("datos")

    def error(self, fuente: str) -> str | None:
        return (self.fuentes.get(fuente) or {}).get("error")

    def app_de_repo(self, repo: str) -> dict[str, Any] | None:
        return next((a for a in self.apps if a.get("repo") == repo), None)

    def app_de_contenedor(self, nombre: str) -> dict[str, Any] | None:
        return next((a for a in self.apps if nombre in a.get("contenedores", [])), None)

    def app_de_dominio(self, dominio: str) -> dict[str, Any] | None:
        return next((a for a in self.apps if urlsplit(a.get("url") or "").hostname == dominio), None)

    def app(self, ident: str | None) -> dict[str, Any] | None:
        return next((a for a in self.apps if a["id"] == ident or a.get("centinela") == ident), None)


def _aviso(ident: str, nivel: str, categoria: str, titulo: str, *, app: str | None = None,
           detalle: str | None = None, desde: float | None = None, huella: str | None = None,
           acciones: list[dict[str, Any]] | None = None, enlace: str | None = None,
           no_responde: bool = False) -> dict[str, Any]:
    return {"id": ident, "nivel": nivel, "categoria": categoria, "titulo": titulo, "app": app,
            "detalle": detalle, "desde": desde, "huella": huella or titulo, "acciones": acciones or [],
            "enlace": enlace, "no_responde": no_responde}


def _frases(partes: list[str | None]) -> str | None:
    """Une varias frases, cada una con su punto final; None si no queda ninguna."""
    return " ".join(p if p[-1] in ".…!?" else p + "." for p in partes if p) or None


def _nombre(ctx: Contexto, ident: str | None, por_defecto: str) -> str:
    app = ctx.app(ident)
    return app["nombre"] if app else por_defecto


# --------------------------------------------------------------- seguridad
# Lo que la puerta cuenta como suceso y Timón ya enseña de otra forma mientras dura.
_CON_ESTADO = {"ataque", "corte", "congelar", "emergencia", "fin"}
_SUCESOS = {
    "intruso": "Posible intruso en {}", "entrada": "Entrada sospechosa en {}", "conocida": "Un ataque viene de una red desde la que entras tú",
    "expulsion": "{}: sesiones cerradas por seguridad", "claves": "Ha cambiado quién puede entrar en el servidor",
    "arranque": "Ha cambiado algo que arranca solo en el servidor",
    "contenedor": "Un contenedor tiene permisos de más", "programas": "Han cambiado programas dentro de {}",
    "minero": "Corría algo que no debería en el servidor", "cebo": "Alguien ha buscado claves en el servidor",
    "ssh": "Han entrado por SSH desde fuera de casa", "sudo": "Alguien ha fallado la contraseña de administrador",
    "cortado": "El cortafuegos ha parado a un contenedor",
    "simulacro": "La puerta no ha parado el ataque de prueba de cada día", "maniobras": "El simulacro de ataque ha fallado",
    "revision": "La revisión de la semana ha encontrado algo",
}
_DONDE = {"maniobras": "#simulacros", "revision": "#fallos"}  # lo demás se ve en lo último que ha pasado
# Lo que ya se entiende con su propio texto lo lleva de título; debajo va qué hacer.
_QUE_HACER = {"puerto": "Si no has sido tú, en Servidor se ve qué programa es"}
_GUARDIAS = (
    ("vigia", "rompeolas-vigia.service", "Nadie vigila la puerta de las webs",
     "Los bloqueos que había siguen valiendo, pero a quien ataque ahora no se le cierra."),
    ("dentro", "rompeolas-dentro.service", "Nadie vigila el servidor por dentro",
     "Si alguien se colara, no saltaría ningún aviso ni se cortaría nada solo."),
)


def _ver_seguridad(parte: str = "") -> dict[str, Any]:
    return {"tipo": "ir", "vista": f"seguridad{parte}", "etiqueta": "Ver seguridad"}


def _puerta(ctx: Contexto) -> list[dict[str, Any]]:
    """Lo que cuenta la puerta de las webs: qué está cerrado, quién ha dejado de vigilar y lo que haya visto raro."""
    datos = ctx.datos("puerta")
    if not datos:
        return []
    avisos = []
    emergencia, todas = datos["emergencia"], datos["todas"]
    if emergencia:
        fallos = emergencia["fallos"]
        avisos.append(_aviso(
            "puerta:emergencia", "critico", "seguridad", "Emergencia: todo está cerrado", desde=emergencia["desde"],
            huella=f"{emergencia['desde']}:{len(fallos)}", detalle=_frases([
                f"Desde {fecha_corta(emergencia['desde'], ctx.ahora)}", f"No se ha podido hacer todo: {'; '.join(fallos)}" if fallos else None,
                "En Seguridad está lo que queda por hacer antes de volver a abrir"]), acciones=[_ver_seguridad()]))
    elif todas["cortadas"]:
        avisos.append(_aviso("puerta:cerradas", "aviso", "seguridad", "Todas las webs están cerradas",
                             detalle="No contestan a nadie hasta que se abran en Seguridad.", acciones=[_ver_seguridad()]))
    if todas["ataque"]:
        avisos.append(_modo_ataque("todas las webs", "todas", todas["ataque"], None))
    for web in datos["webs"]:
        app = ctx.app_de_dominio(web["dominio"])
        app_id = app["id"] if app else None
        nombre = app["nombre"] if app else web["nombre"]
        if web["cortada"] and not emergencia and not todas["cortadas"]:
            avisos.append(_aviso(f"puerta:cerrada:{web['id']}", "aviso", "seguridad", f"{nombre} está cerrada", app=app_id,
                                 detalle="No contesta a nadie hasta que se abra en Seguridad.", acciones=[_ver_seguridad()]))
        if web["congelada"]:
            avisos.append(_aviso(f"puerta:congelada:{web['id']}", "aviso", "seguridad", f"{nombre} está congelada", app=app_id,
                                 detalle="Sus programas están parados tal como estaban, para poder mirarlos. Se ponen en marcha en Seguridad.",
                                 acciones=[_ver_seguridad()]))
        if web["ataque"]:
            avisos.append(_modo_ataque(nombre, web["id"], web["ataque"], app_id))
    # Al encender el equipo, la última señal de los guardias es de antes de apagarlo.
    encendido = (ctx.datos("sistema") or {}).get("arranque") or 0
    if ctx.ahora - encendido > 180:
        for quien, unidad, titulo, detalle in _GUARDIAS:
            if not datos["vivos"][quien]:
                avisos.append(_aviso(
                    f"unidad:{unidad}", "critico", "seguridad", titulo, detalle=detalle, desde=datos["latidos"][quien] or None, acciones=[
                        {"tipo": "registros", "unidad": unidad, "usuario": True}, {"tipo": "unidad", "accion": "reiniciar", "unidad": unidad}]))
    if datos.get("cortafuegos") is False:
        avisos.append(_aviso(
            "puerta:cortafuegos", "aviso", "seguridad", "El servidor no tiene cortafuegos",
            detalle="Quien tomara una app podría llegar al resto del servidor y a los demás aparatos de casa. Se pone con una orden en la "
                    "terminal; si no la confirmas, a los cinco minutos se deshace sola.",
            acciones=[{"tipo": "copiar", "texto": f"sudo {ctx.config.rompeolas}/deploy/servidor.sh --aplicar", "etiqueta": "Copiar orden"}]))
    return avisos + _sucesos(ctx, datos)


def _modo_ataque(nombre: str, ident: str, ataque: dict[str, Any], app: str | None) -> dict[str, Any]:
    return _aviso(f"puerta:ataque:{ident}", "aviso", "seguridad", f"Modo ataque en {nombre}", app=app, desde=ataque["desde"],
                  huella=str(ataque["desde"]), acciones=[_ver_seguridad()], detalle=_frases([
                      mayuscula(ataque["motivo"]),
                      "Hasta que pase solo entran los equipos conocidos y quien ya tenía la sesión abierta"]))


def _ya_ha_salido_bien(suceso: dict[str, Any], datos: dict[str, Any]) -> bool:
    """Los simulacros y la revisión se repiten: que uno fallara deja de ser noticia cuando el siguiente sale bien."""
    ultimo = datos.get(suceso["clase"]) if suceso["clase"] in ("simulacro", "maniobras", "revision") else None
    if not ultimo or ultimo["momento"] <= suceso["momento"]:
        return False
    return not (ultimo.get("falla") or ultimo.get("en_marcha") or ultimo.get("sin_mirar")
                or any(not e["bien"] for e in ultimo.get("ejercicios", ())) or any(i["criticos"] for i in ultimo.get("imagenes", ())))


def _sucesos(ctx: Contexto, datos: dict[str, Any]) -> list[dict[str, Any]]:
    """Lo que ha visto por su cuenta, junto por clase y web. Lo grave se queda una semana o hasta que se marque como visto."""
    grupos: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for s in datos["sucesos"]:
        dura = {"grave": 7 * 86400, "aviso": 86400}.get(s["gravedad"], 0)
        if not s["quien"] and s["clase"] not in _CON_ESTADO and ctx.ahora - s["momento"] < dura and not _ya_ha_salido_bien(s, datos):
            grupos.setdefault((s["clase"], s["web"]), []).append(s)
    avisos = []
    for (clase, ident), lista in grupos.items():
        web = next((w for w in datos["webs"] if w["id"] == ident), None)
        app = ctx.app_de_dominio(web["dominio"]) if web else None
        nombre = app["nombre"] if app else web["nombre"] if web else "una app"
        ultimo = max(lista, key=lambda s: s["id"])
        titulo, detalle = _SUCESOS.get(clase, "La puerta de las webs ha visto algo raro").format(nombre), ultimo["texto"]
        if clase in _QUE_HACER:
            titulo, detalle = detalle, _QUE_HACER[clase]
        avisos.append(_aviso(
            f"puerta:{clase}:{ident}", "critico" if any(s["gravedad"] == "grave" for s in lista) else "aviso", "seguridad",
            titulo, app=app["id"] if app else None,
            detalle=_frases([detalle, f"Ha pasado {n(len(lista), 'vez', 'veces')}" if len(lista) > 1 else None]),
            desde=ultimo["momento"], huella=str(ultimo["id"]), acciones=[_ver_seguridad(_DONDE.get(clase, "#sucesos")), {"tipo": "visto"}]))
    return avisos


def cerradas(ctx: Contexto) -> dict[str, str]:
    """Las apps que no responden porque se ha querido así, y si están cerradas o congeladas."""
    datos = ctx.datos("puerta") or {"webs": []}
    como = {}
    for web in datos["webs"]:
        app = ctx.app_de_dominio(web["dominio"])
        if app and (web["cortada"] or datos["todas"]["cortadas"] and not web["mando"]):
            como[app["id"]] = "cerrada"
        elif app and web["congelada"]:
            como[app["id"]] = "congelada"
    return como


def _sin_lo_cerrado(ctx: Contexto, avisos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Quita las caídas de lo que se ha cerrado en Seguridad: ya hay un aviso que lo dice."""
    a_proposito, paradas = cerradas(ctx), (ctx.datos("puerta") or {}).get("parado", [])
    esperadas = {f"{clase}:{nombre}" for nombre in paradas for clase in ("contenedor", "unidad")}
    if "centinela.service" in paradas:
        esperadas.add("centinela:parado")
    return [a for a in avisos if a["categoria"] != "caida" or a["app"] not in a_proposito and a["id"] not in esperadas]


# ------------------------------------------------------------------ caídas
def _la_tira_el_simulacro(ctx: Contexto, c: dict[str, Any]) -> bool:
    """El simulacro de ataque tira la puerta para ver que vuelve sola: ese reinicio no es una caída."""
    raiz, simulacro = ctx.config.rompeolas, (ctx.datos("puerta") or {}).get("maniobras")
    if not (raiz and simulacro and c["carpeta"] and Path(c["carpeta"]).is_relative_to(raiz)):
        return False
    return 0 <= c["iniciado"] - simulacro["momento"] <= (simulacro.get("dura") or 3600)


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
            if c["terminado"] and ctx.ahora - c["terminado"] < GRACIA:
                continue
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
        elif (c["estado"] == "running" and c["reinicios"] and c["iniciado"] and ctx.ahora - c["iniciado"] < 86400
              and not _la_tira_el_simulacro(ctx, c)):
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
            huella=",".join(sorted(nombres)), acciones=[{"tipo": "ir", "vista": "servidor/contenedores", "etiqueta": "Revisar"}]))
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
            detalle=f"Usa más del 90{FIJO}% de los {c['limite'] / 1024**2:.0f}{FIJO}MB que tiene de límite; si llega al final, "
            "el sistema lo mata.", acciones=[{"tipo": "registros", "contenedor": nombre},
                                             {"tipo": "ir", "vista": "servidor/contenedores", "etiqueta": "Ver consumo"}]))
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
            acciones=[{"tipo": "ir", "vista": "servidor/contenedores", "etiqueta": "Ver contenedores"}]))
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
    # Una web que no contesta es que la app no responde; un contenedor o una tarea, que algo suyo falla.
    webs = {f"{ident}/{c.get('nombre')}" for ident, a in (datos.get("apps") or {}).items()
            for c in a["comprobaciones"] if c.get("tipo") == "http"}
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
                enlace=ctx.config.centinela_url, no_responde=c["clave"] in webs))
        elif not c["ok"] and datos["ultima_ronda"] - c["ts"] < 300:
            # Si las demás siguen y esta se ha quedado atrás, ya no cuenta: se ha quitado o está en mantenimiento.
            avisos.append(_aviso(
                f"centinela:{c['clave']}", "aviso", "caida", f"{nombre_app}: «{c['nombre']}» acaba de fallar", app=app_id,
                detalle=f"{c['detalle']}. Centinela lo confirmará en la próxima ronda.", desde=c["ts"],
                huella=f"fallo:{c['ts']}", acciones=acciones))
    return avisos


_RESULTADOS = {
    "oom-kill": "lo cerró el sistema por falta de memoria", "signal": "se cerró de golpe", "core-dump": "se cerró de golpe",
    "timeout": "tardó demasiado en responder", "watchdog": "dejó de dar señales de vida",
    "start-limit-hit": "falló demasiadas veces seguidas y systemd dejó de intentarlo",
    "resources": "no pudo arrancar por falta de recursos",
}


def _motivo(resultado: str | None, codigo: int | None) -> str:
    """Por qué falló un servicio, dicho en cristiano a partir del resultado que da systemd."""
    texto = _RESULTADOS.get(resultado or "")
    return texto or ("terminó con error" + (f" (código {codigo})" if codigo else ""))


def _systemd(ctx: Contexto) -> list[dict[str, Any]]:
    avisos: list[dict[str, Any]] = []
    datos = ctx.datos("systemd")
    if not datos:
        return avisos
    fallidas = {(u["usuario"], u["nombre"]) for u in datos["unidades"] if u["activo"] == "failed"}
    for unidad in datos["unidades"]:
        nombre, usuario = unidad["nombre"], unidad["usuario"]
        app = next((a for a in ctx.apps if nombre in a["unidades"]), None)
        app_id = app["id"] if app else None
        es_timer = nombre.endswith(".timer")
        acciones: list[dict[str, Any]] = [{"tipo": "registros", "unidad": nombre, "usuario": usuario}]
        if unidad["activo"] == "failed":
            # Uno de un paquete del sistema que nadie ha pedido vigilar merece un vistazo, no una alarma.
            importa = app or unidad.get("propia", True)
            motivo = _motivo(unidad.get("resultado"), unidad.get("codigo")).capitalize()
            detalle = [unidad.get("descripcion"), f"{motivo} {hace(unidad.get('desde'), ctx.ahora)}".strip(),
                       None if usuario else "Es del sistema: reiniciarlo pide sudo"]
            avisos.append(_aviso(
                f"unidad:{nombre}", "critico" if importa else "aviso", "caida" if importa else "servidor",
                f"{nombre} ha fallado", app=app_id, detalle=_frases(detalle), desde=unidad.get("desde"),
                huella=str(unidad.get("desde")),
                acciones=acciones + ([{"tipo": "unidad", "accion": "reiniciar", "unidad": nombre}] if usuario else [])))
            continue
        if (unidad["activo"] == "inactive" and unidad.get("habilitada") == "enabled"
                and unidad.get("tipo") not in ("oneshot",) and not unidad.get("programada")):
            avisos.append(_aviso(
                f"unidad:{nombre}", "critico" if not es_timer else "aviso", "caida",
                f"{nombre} está parado" if not es_timer else f"La tarea {nombre} está desactivada",
                app=app_id, detalle=_frases([unidad.get("descripcion")]), desde=unidad.get("desde"),
                acciones=acciones + ([{"tipo": "unidad", "accion": "arrancar", "unidad": nombre}] if usuario else [])))
        servicio = unidad.get("activa") or nombre
        if es_timer and unidad.get("ultimo_resultado") not in (None, "success") and (usuario, servicio) not in fallidas:
            motivo = _motivo(unidad["ultimo_resultado"], unidad.get("ultimo_codigo")).capitalize()
            avisos.append(_aviso(
                f"tarea:{nombre}", "critico", "caida", f"La última ejecución de {servicio} falló",
                app=app_id, detalle=_frases([f"{motivo} {hace(unidad.get('ultima'), ctx.ahora)}".strip()]),
                desde=unidad.get("ultima"), huella=str(unidad.get("ultima")),
                acciones=[{"tipo": "registros", "unidad": servicio, "usuario": usuario}]))
    if datos.get("del_escritorio"):
        avisos.append(_escritorio(datos["del_escritorio"], ctx.ahora))
    return avisos


def _escritorio(unidades: list[dict[str, Any]], ahora: float) -> dict[str, Any]:
    """Servicios de la sesión de escritorio que fallaron: todos en un solo aviso, y de los que pueden esperar."""
    uno = len(unidades) == 1
    lo = "lo" if uno else "los"
    nombres = sorted(u["nombre"].rsplit(".", 1)[0] for u in unidades)
    ultimo = max((u.get("desde") or 0) for u in unidades) or None
    sin_memoria = all(u.get("resultado") == "oom-kill" for u in unidades)
    return _aviso(
        "escritorio:fallidos", "info", "servidor",
        f"{n(len(unidades), 'servicio')} del escritorio {'falló' if uno else 'fallaron'}", desde=ultimo,
        detalle=_frases([
            f"El sistema {lo} cerró por falta de memoria {hace(ultimo, ahora)}".strip() if sin_memoria else None,
            f"No {'es' if uno else 'son'} de ninguna app: "
            + (lista_y(nombres) if len(nombres) <= 5 else ", ".join(nombres[:4]) + f" y {len(nombres) - 4} más"),
            f"Si no {lo} echas en falta, esta orden {lo} quita de la lista"]),
        huella=",".join(nombres),
        acciones=[{"tipo": "copiar", "texto": "systemctl --user reset-failed", "etiqueta": "Copiar orden"}])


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
                detalle=v4["detalle"] + ".", desde=sondeo["ts"], huella=v4["estado"], enlace=sondeo["url"],
                no_responde=True))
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
            f"disco:{disco['punto']}", nivel, "servidor", f"El disco {disco['punto']} está al {disco['uso']:.0f}{FIJO}%",
            detalle=f"Quedan {_bytes(disco['libre'])} libres.", huella=f"{nivel}",
            acciones=[{"tipo": "ir", "vista": "servidor#espacio", "etiqueta": "Ver espacio"}]))
    if datos.get("temperatura") and datos["temperatura"] >= umbral.temperatura:
        avisos.append(_aviso(
            "temperatura", "aviso", "servidor", f"La CPU está a {datos['temperatura']:.0f}{FIJO}°C",
            detalle="Mira si algo está tirando de la CPU o si el equipo respira bien.", huella="caliente"))
    memoria = datos.get("memoria") or {}
    if memoria.get("uso") and memoria["uso"] >= 92:
        avisos.append(_aviso("memoria", "aviso", "servidor", f"La memoria está al {memoria['uso']:.0f}{FIJO}%",
                             detalle="Con tan poco margen el sistema puede empezar a matar procesos.", huella="llena"))
    red = datos.get("red") or {}
    if red and not red.get("inalambrica") and red.get("velocidad") and red["velocidad"] < 1000:
        avisos.append(_aviso(
            "red:velocidad", "aviso", "servidor", f"La red va a {red['velocidad']}{FIJO}Mb/s",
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
                desde=actual["inicio"], acciones=[{"tipo": "ir", "vista": "servidor#encendidos", "etiqueta": "Ver encendidos"}]))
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
                huella=str(round(recuperable / 1024**3)), acciones=[{"tipo": "ir", "vista": "servidor#espacio", "etiqueta": "Ver espacio"}]))
    return avisos


def _bytes(valor: float) -> str:
    for unidad in ("B", "KB", "MB", "GB", "TB"):
        if valor < 1024 or unidad == "TB":
            texto = f"{valor:.1f}" if unidad in ("GB", "TB") and valor < 100 else f"{valor:.0f}"
            return f"{texto.replace('.', ',')}{FIJO}{unidad}"
        valor /= 1024
    return ""


# ------------------------------------------------------------------- copias
SIN_PROBAR = "Una copia que no se ha probado a restaurar no es de fiar."


def _copias(ctx: Contexto) -> list[dict[str, Any]]:
    datos = ctx.datos("copias")
    if not datos:
        return []
    avisos = []
    ultima, prueba = datos.get("ultima"), datos.get("prueba")
    if not ultima:
        avisos.append(_aviso("copias:ninguna", "aviso", "copias", "No hay ninguna copia registrada"))
    elif ultima["resultado"] != "ok":
        # Con lo que haya querido contar el programa que las hace: por qué no ha salido y si al menos hay una en el equipo.
        cuenta = ultima.get("detalles") or {}
        con_avisos, aqui = ultima["resultado"] == "aviso", cuenta.get("En este equipo")
        avisos.append(_aviso("copias:fallo", "aviso" if con_avisos else "critico", "copias",
                             "La última copia de seguridad tiene avisos" if con_avisos else "La copia de seguridad no llega a la nube" if aqui else "La última copia de seguridad falló",
                             detalle=_frases([mayuscula(str(cuenta.get("Avisos" if con_avisos else "Motivo") or "")), "En este equipo sí está hecha" if aqui and not con_avisos else None,
                                              f"Fue {fecha_corta(ultima['ts'], ctx.ahora)}"]), desde=ultima["ts"],
                             huella=str(ultima["ts"]), acciones=[{"tipo": "registros", "unidad": "copias.service", "usuario": True}]))
    elif ctx.ahora - ultima["ts"] > 36 * 3600:
        avisos.append(_aviso("copias:vieja", "critico", "copias", f"La última copia es de {hace(ultima['ts'], ctx.ahora)}",
                             detalle="Debería hacerse cada noche. Mira si la tarea programada sigue activa.",
                             desde=ultima["ts"], huella=str(ultima["ts"]),
                             acciones=[{"tipo": "registros", "unidad": "copias.service", "usuario": True}]))
    if prueba and prueba["resultado"] != "ok":
        ejercicios = prueba.get("ejercicios") or []
        mal = [f"{e['nombre']}: {e['texto']}" for e in ejercicios if not e["bien"]]
        avisos.append(_aviso("copias:prueba", "critico", "copias", "El simulacro de restauración ha fallado",
                             detalle=_frases([*mal[:2], f"Y {n(len(mal) - 2, 'fallo más', 'fallos más')}" if len(mal) > 2 else None]),
                             desde=prueba["ts"], huella=str(prueba["ts"]), acciones=[_ver_seguridad("#simulacros")] if ejercicios else []))
    elif prueba and ctx.ahora - prueba["ts"] > 40 * 86400:
        avisos.append(_aviso("copias:prueba", "aviso", "copias",
                             f"Hace {duracion(ctx.ahora - prueba['ts'])} que no se prueba a restaurar",
                             detalle=SIN_PROBAR, huella=str(prueba["ts"])))
    elif not prueba and ultima and not datos.get("en_marcha"):
        avisos.append(_aviso("copias:prueba", "aviso", "copias", "Nunca se ha probado a restaurar una copia", detalle=SIN_PROBAR, huella="nunca"))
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
        # Tener worktrees es normal; lo que hay que recordar son los que se quedaron olvidados.
        olvidados = [w for w in repo["worktrees"] if w.get("prunable") or ctx.ahora - (w.get("ts") or ctx.ahora) > OLVIDO]
        if olvidados:
            uno = len(olvidados) == 1
            avisos.append(_aviso(
                f"repo:{nombre}:worktrees", "info", "codigo",
                f"{nombre}: {n(len(olvidados), 'worktree olvidado', 'worktrees olvidados')}", app=app_id,
                detalle=_frases([lista_y([w.get("rama") or w["ruta"] for w in olvidados[:4]])
                                 + ": sin tocar desde hace más de dos semanas", f"Si ya no {'lo' if uno else 'los'} necesitas, quíta{'lo' if uno else 'los'} con "
                                 "git worktree remove"]),
                huella=",".join(w["ruta"] for w in olvidados), acciones=ver))
    return avisos


def _compose(ctx: Contexto) -> list[dict[str, Any]]:
    avisos = []
    perdidos: dict[str, list[str]] = {}
    carpetas = {proyecto: info["carpeta"] for proyecto, info in ((ctx.datos("compose") or {}).get("proyectos") or {}).items()}
    for c in (ctx.datos("docker") or {}).get("contenedores", []):
        if c.get("perdido"):
            perdidos.setdefault(c["proyecto"], []).append(c["nombre"])
            carpetas.setdefault(c["proyecto"], c["carpeta"])
    for proyecto, carpeta in carpetas.items():
        info = ((ctx.datos("compose") or {}).get("proyectos") or {}).get(proyecto) or {}
        desfasados, faltan, sin_dueno = info.get("desfasados") or [], info.get("faltan") or [], perdidos.get(proyecto) or []
        if not desfasados and not faltan and not sin_dueno:
            continue
        app = next((a for a in ctx.apps if a.get("docker") == proyecto), None)
        nombre = app["nombre"] if app else proyecto
        detalle = []
        if faltan:
            detalle.append(f"{lista_y(faltan)} {'está' if len(faltan) == 1 else 'están'} en el docker-compose.yml y no "
                           f"{'tiene contenedor' if len(faltan) == 1 else 'tienen contenedor'}: se ha borrado o no se ha llegado a crear")
        if desfasados:
            detalle.append(f"El docker-compose.yml ha cambiado y {lista_y(desfasados)} "
                           f"{'sigue' if len(desfasados) == 1 else 'siguen'} con la configuración "
                           "anterior (Watchtower solo cambia la imagen)")
        if sin_dueno:
            uno = len(sin_dueno) == 1
            lo = "lo" if uno else "los"
            detalle += [f"{lista_y(sin_dueno)} {'funciona' if uno else 'funcionan'}, pero Compose ya no {lo} reconoce y "
                        "«docker compose up» fallará",
                        f"Esta orden {lo} quita y {lo} crea de nuevo; los volúmenes no se tocan"]
        orden = f"cd {carpeta} && " + (f"docker rm -f {' '.join(sin_dueno)} && " if sin_dueno else "") + "docker compose up -d"
        avisos.append(_aviso(
            f"compose:{proyecto}", "critico" if faltan else "aviso", "despliegue",
            f"{nombre}: {'falta' if len(faltan) == 1 else 'faltan'} {lista_y(faltan)}" if faltan
            else f"{nombre}: cambios del compose sin aplicar" if desfasados
            else f"{nombre}: Compose ha perdido {n(len(sin_dueno), 'contenedor', 'contenedores')}",
            app=app["id"] if app else None, detalle=_frases(detalle), huella=",".join(faltan + desfasados + sin_dueno),
            acciones=[{"tipo": "copiar", "texto": orden, "etiqueta": "Copiar orden"}]))
    return avisos


def _despliegues(ctx: Contexto) -> list[dict[str, Any]]:
    avisos = []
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
                    detalle=(("Falla " if len(nombres) == 1 else "Fallan ") + lista_y(nombres[:4]) + ".") if nombres
                    else "Algún paso del CI ha fallado.",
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


def _acceso(ctx: Contexto) -> list[dict[str, Any]]:
    avisos = []
    if ctx.sin_llave:
        avisos.append(_aviso("timon:llave", "aviso", "timon", "Timón se abre solo con la contraseña",
                             detalle="Quien la consiga entra en todas tus apps. Añade en Ajustes una llave de acceso: se "
                                     "entra con la cara, la huella o el PIN, y la contraseña sola deja de valer desde internet.",
                             acciones=[{"tipo": "ir", "vista": "ajustes#llaves", "etiqueta": "Añadir una llave"}]))
    if ctx.clave_debil:
        avisos.append(_aviso("timon:clave", "aviso", "timon", "La contraseña de Centinela es débil",
                             detalle="Ahora abre también Timón y, desde aquí, todas tus apps. Cámbiala por una de al menos "
                                     "16 caracteres, difícil de adivinar. En la terminal: python3 -m centinela clave."))
    return avisos


def _fuentes(ctx: Contexto) -> list[dict[str, Any]]:
    avisos = []
    nombres = {"sistema": "el estado del servidor", "systemd": "los servicios de systemd", "git": "los repos",
               "copias": "las copias", "publicos": "los accesos públicos", "compose": "los docker-compose",
               "docker_disco": "el espacio de Docker", "puertos": "los puertos",
               "consumo": "el consumo de los contenedores", "imagenes": "las versiones de las imágenes",
               "puerta": "la puerta de las webs"}
    for fuente, texto in nombres.items():
        error = ctx.error(fuente)
        if error:
            pueden = "puede" if texto.startswith(("el ", "la ")) else "pueden"
            avisos.append(_aviso(f"fuente:{fuente}", "aviso", "timon", f"No se {pueden} leer {texto}", detalle=error))
    return avisos


def calcular(ctx: Contexto) -> list[dict[str, Any]]:
    docker = _contenedores(ctx)
    centinela = _centinela(ctx, docker)
    # La puerta, la primera: si lo que se ha parado es uno de sus guardias, importa más lo que deja de hacer que su nombre.
    avisos = (_puerta(ctx) + _sin_lo_cerrado(ctx, centinela + docker + _systemd(ctx) + _publicos(ctx, centinela))
              + _servidor(ctx) + _copias(ctx) + _consumo(ctx) + _imagenes(ctx)
              + _git(ctx) + _compose(ctx) + _despliegues(ctx) + _github(ctx) + _pendientes(ctx) + _acceso(ctx) + _fuentes(ctx))
    vistos, unicos = set(), []
    for aviso in avisos:
        if aviso["id"] not in vistos:
            vistos.add(aviso["id"])
            unicos.append(aviso)
    unicos.sort(key=lambda a: (NIVELES[a["nivel"]], CATEGORIAS.index(a["categoria"]), -(a["desde"] or 0)))
    return unicos


def frase(avisos: list[dict[str, Any]], apps: list[dict[str, Any]]) -> dict[str, Any]:
    """Lo primero que se lee al entrar, en pocas palabras: qué falla o que todo funciona.

    Lo que está a medias (commits, PR, copias por probar…) no sale aquí: eso no es que algo vaya mal.
    """
    criticos = [a for a in avisos if a["nivel"] == "critico"]
    if not criticos:
        return {"titular": "Todo funciona", "detalle": None, "tono": "ok"}
    emergencia = next((a for a in criticos if a["id"] == "puerta:emergencia"), None)
    if emergencia:
        return {"titular": emergencia["titulo"], "detalle": emergencia["detalle"], "tono": "critico"}
    nombres = {a["id"]: a["nombre"] for a in apps}
    caidas: dict[str, bool] = {}  # cada app con fallos y si es que no responde
    for aviso in criticos:
        if aviso["categoria"] == "caida" and aviso["app"] in nombres:
            caidas[aviso["app"]] = caidas.get(aviso["app"], False) or bool(aviso.get("no_responde"))
    solo_apps = all(a["categoria"] == "caida" and a["app"] in caidas for a in criticos)
    cuales = lista_y([nombres[i] for i in caidas]) if len(caidas) <= 3 else n(len(caidas), "app")
    if solo_apps and all(caidas.values()):
        titular = f"{cuales} no {'responde' if len(caidas) == 1 else 'responden'}"
    elif len(criticos) == 1:
        titular = criticos[0]["titulo"]
    elif solo_apps:
        titular = f"{'Falla' if len(caidas) == 1 else 'Fallan'} {cuales}"
    else:
        titular = f"Hay {n(len(criticos), 'problema')}"
    if len(criticos) == 1:
        detalle = criticos[0].get("detalle")
    else:
        detalle = "; ".join(a["titulo"] for a in criticos[:3]) + (f" y {len(criticos) - 3} más." if len(criticos) > 3 else ".")
    # Las demás, sin contar ninguna de las que ya tienen algo: una app con el CI en rojo no es «otra».
    con_algo = {a["app"] for a in criticos} & nombres.keys()
    otras = sum(1 for a in apps if a.get("comprobaciones") and a["id"] not in con_algo)
    if con_algo and otras:
        resto = "La otra funciona." if otras == 1 else f"Las otras {otras} funcionan."
        if detalle and detalle[-1] not in ".…!?":  # lo que dice un programa al fallar no suele traer punto
            detalle += "."
        detalle = f"{detalle} {resto}" if detalle else resto
    return {"titular": titular, "detalle": detalle, "tono": "critico"}

"""Bitácora: detecta lo que ha pasado comparando cada lectura con la anterior.

Para no repetir eventos al reiniciar Timón, el último estado resumido de cada
fuente se guarda en la base de datos. La primera vez solo se guarda, sin anotar.
"""

from __future__ import annotations

import time
from typing import Any, Callable

from .textos import cuantos_bien, lista_y, n
from .util import duracion

Evento = dict[str, Any]
Resolutores = dict[str, Callable[[str], Any]]


def _centinela(datos: dict[str, Any]) -> dict[str, Any]:
    return {c["clave"]: {"inc": (c["incidente"] or {}).get("id"), "inicio": (c["incidente"] or {}).get("inicio"),
                         "detalle": (c["incidente"] or {}).get("detalle") or c["detalle"], "app": c["app"],
                         "nombre": c["nombre"]}
            for c in datos["comprobaciones"]}


def _comparar_centinela(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    eventos = []
    for clave, actual in ahora.items():
        previo = antes.get(clave) or {}
        app = r["nombre"](actual["app"])
        if actual["inc"] and actual["inc"] != previo.get("inc"):
            eventos.append({"nivel": "critico", "tipo": "caida", "app": actual["app"],
                            "texto": f"{app}: falla «{actual['nombre']}»", "detalle": {"error": actual["detalle"]}})
        elif previo.get("inc") and not actual["inc"]:
            duro = f" tras {duracion(time.time() - previo['inicio'])}" if previo.get("inicio") else ""
            eventos.append({"nivel": "ok", "tipo": "recuperada", "app": actual["app"],
                            "texto": f"{app}: «{actual['nombre']}» vuelve a funcionar{duro}"})
    return eventos


# Actualizar un contenedor es pararlo, quitarlo y crear otro con su nombre: lo que vuelve antes de esto no es una caída.
GRACIA = 60
# Uno que se reinicia sin parar se anota una vez, y no otra hasta que aguante este rato en pie.
ESTABLE = 600

# Qué se cuenta de los contenedores: nivel, tipo, texto si es uno y si son varios.
_CONTENEDORES: dict[str, tuple[str, str, str, str]] = {
    "creado": ("info", "contenedor", "Se ha creado {}", "Se han creado {}"),
    "eliminado": ("info", "contenedor", "Se ha eliminado {}", "Se han eliminado {}"),
    "actualizado": ("ok", "despliegue", "{} se ha actualizado", "{} se han actualizado"),
    "recreado": ("info", "contenedor", "{} se ha vuelto a crear", "{} se han vuelto a crear"),
    "reiniciado": ("aviso", "contenedor", "{} se ha reiniciado", "{} se han reiniciado"),
    "terminado": ("info", "contenedor", "{} ha terminado", "{} han terminado"),
    "parado": ("critico", "contenedor", "{} se ha parado", "{} se han parado"),
    "bucle": ("critico", "contenedor", "{} se reinicia sin parar", "{} se reinician sin parar"),
    "vuelve": ("ok", "contenedor", "{} vuelve a estar en marcha", "{} vuelven a estar en marcha"),
    "enfermo": ("critico", "contenedor", "{} no pasa su comprobación de salud", "{} no pasan su comprobación de salud"),
    "sano": ("ok", "contenedor", "{} vuelve a estar sano", "{} vuelven a estar sanos"),
}


def _docker(datos: dict[str, Any]) -> dict[str, Any]:
    return {c["nombre"]: {"id": c["id"], "estado": c["estado"], "salud": c["salud"], "iniciado": c["iniciado"],
                          "imagen": c["imagen_id"], "revision": c["revision"], "codigo": c["codigo_salida"],
                          "proyecto": c["proyecto"], "fijo": c["politica"] in ("always", "unless-stopped"),
                          "suelto": not c["proyecto"] and c["politica"] == "no"}
            for c in datos["contenedores"] if not c.get("una_vez")}


def _seguir(previo: dict[str, Any], actual: dict[str, Any], ahora: float) -> list[tuple[str, float]]:
    """Lo que se puede dar por hecho de un contenedor desde la lectura anterior, con su hora.

    Lo que todavía puede quedar en nada se apunta en su resumen y se decide más adelante: `nuevo` y `espera` son desde
    cuándo; `era`, cómo estaba antes de pararse; `caido`, que ya se ha contado que no funciona.
    """
    en_pie, falta = actual["estado"] in ("running", "paused"), actual["estado"] == "falta"
    estaba_en_pie = previo["estado"] in ("running", "paused")
    caido = previo.get("caido", False)
    if "reiniciado" in previo:
        actual["reiniciado"] = previo["reiniciado"]

    if "nuevo" in previo:
        if falta or ahora - previo["nuevo"] < GRACIA:
            actual["nuevo"] = previo["nuevo"]
            return []
        if en_pie or not actual["codigo"]:
            return [("creado", previo["nuevo"])]
        actual["caido"] = True
        return [("creado", previo["nuevo"]), ("bucle" if actual["estado"] == "restarting" else "parado", ahora)]

    if en_pie:
        if caido:  # hasta que no aguanta un rato no se da por arreglado
            if ahora - (actual["iniciado"] or ahora) < GRACIA:
                actual["caido"] = True
                return []
            return [("vuelve", actual["iniciado"])]
        if not estaba_en_pie and not previo.get("era"):  # estaba parado de antes y lo han arrancado
            return [("vuelve", actual["iniciado"] or ahora)]
        era = previo.get("era") or previo
        if actual["imagen"] != era["imagen"]:
            return [("actualizado", actual["iniciado"] or ahora)]
        if era.get("id") and actual["id"] != era["id"]:
            return [("recreado", actual["iniciado"] or ahora)]
        if actual["iniciado"] != era["iniciado"]:
            anterior, actual["reiniciado"] = previo.get("reiniciado", 0), ahora
            return [("reiniciado", actual["iniciado"] or ahora)] if ahora - anterior > ESTABLE else []
        salud_previa = previo["salud"] if estaba_en_pie else None
        if actual["salud"] == "unhealthy" and salud_previa != "unhealthy":
            return [("enfermo", ahora)]
        return [("sano", ahora)] if actual["salud"] == "healthy" and salud_previa == "unhealthy" else []

    espera, era = previo.get("espera"), previo.get("era")
    if espera is None and (estaba_en_pie or (falta and previo["estado"] != "falta")):
        espera, era = ahora, {k: previo.get(k) for k in ("id", "imagen", "iniciado")}
    if espera is not None and ahora - espera < GRACIA:
        actual.update({"espera": espera, "era": era, "caido": caido})
        return []
    actual["caido"] = caido or espera is not None
    if espera is None or (caido and not falta):
        return []
    if falta:
        return [("eliminado", espera)]
    if actual["estado"] == "restarting":
        return [("bucle", espera)]
    return [("parado" if actual["fijo"] or actual["codigo"] else "terminado", espera)]


def _comparar_docker(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    """Cuenta lo que ha pasado, no cada paso: de una actualización sale una línea, no parar, quitar y crear.

    Los contenedores sueltos que no son de ninguna app (pruebas, órdenes a mano) no se anotan, ni tampoco lo que aparece y
    desaparece en un minuto. Los de un mismo proyecto se cuentan juntos cuando ya no queda ninguno a medias.
    """
    momento = time.time()
    for nombre, previo in antes.items():
        if nombre not in ahora and not previo.get("suelto", not previo["proyecto"]):
            ahora[nombre] = {**{k: previo.get(k) for k in ("id", "salud", "iniciado", "imagen", "revision", "codigo", "proyecto")},
                             "fijo": previo.get("fijo", True), "suelto": False, "estado": "falta"}
    juntos: dict[str, dict[str, list[tuple[str, float]]]] = {}  # qué ha pasado -> proyecto -> contenedores y cuándo
    for nombre, actual in list(ahora.items()):
        previo = antes.get(nombre)
        if actual["suelto"] and not r["contenedor"](nombre):
            continue
        if not previo:
            actual["nuevo"] = momento
            continue
        actual["hechos"] = [*previo.get("hechos", []), *_seguir(previo, actual, momento)]
        if actual["estado"] == "falta" and "nuevo" in actual:
            del ahora[nombre]
    a_medias = {c["proyecto"] for c in ahora.values() if "nuevo" in c or "espera" in c}
    for nombre, actual in list(ahora.items()):
        if actual["proyecto"] and actual["proyecto"] in a_medias:
            continue
        for que, cuando in actual.pop("hechos", []):
            juntos.setdefault(que, {}).setdefault(actual["proyecto"] or nombre, []).append((nombre, cuando))
            if que == "eliminado":
                ahora.pop(nombre, None)
    eventos = []
    for que, proyectos in juntos.items():
        grupos = list(proyectos.items()) if len(proyectos) < 3 else [(None, [c for lista in proyectos.values() for c in lista])]
        for proyecto, lista in grupos:
            eventos.append(_evento_contenedores(que, proyecto, lista, antes, ahora, r))
    return sorted(eventos, key=lambda e: e["ts"])


def _evento_contenedores(que: str, proyecto: str | None, lista: list[tuple[str, float]], antes: dict[str, Any],
                         ahora: dict[str, Any], r: Resolutores) -> Evento:
    nivel, tipo, uno, varios = _CONTENEDORES[que]
    nombres = sorted(nombre for nombre, _ in lista)
    de = {nombre: ahora.get(nombre) or antes[nombre] for nombre in nombres}
    app = (r["contenedor"](nombres[0]) or r["proyecto"](proyecto)) if proyecto else None
    texto = (uno if len(nombres) == 1 else varios).format(
        lista_y(nombres) if len(nombres) <= 4 else n(len(nombres), "contenedor", "contenedores"))
    detalle: dict[str, Any] = {"contenedores": nombres} if len(nombres) > 4 else {}
    revisiones = {c["revision"] for c in de.values()}
    if que == "actualizado" and len(revisiones) == 1 and (revision := revisiones.pop()):
        texto += f" ({revision[:7]})"
        detalle |= {"revision": revision, "anterior": (antes.get(nombres[0]) or {}).get("revision")}
    if que == "parado" and len(nombres) == 1 and de[nombres[0]]["codigo"]:
        texto += f" (código {de[nombres[0]]['codigo']})"
    return {"nivel": nivel, "tipo": tipo, "app": app, "texto": texto, "detalle": detalle or None,
            "ts": max(cuando for _, cuando in lista)}


def _systemd(datos: dict[str, Any]) -> dict[str, Any]:
    return {f"{'u' if u['usuario'] else 's'}:{u['nombre']}": {
        "activo": u["activo"], "ultima": u.get("ultima"), "resultado": u.get("ultimo_resultado"), "usuario": u["usuario"],
        "lanza": u.get("activa"), "propia": u.get("propia", True)} for u in datos["unidades"]}


def _comparar_systemd(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    app_de = r["unidad"]
    eventos = []
    for clave, actual in ahora.items():
        previo = antes.get(clave) or {}
        nombre = clave[2:]
        # Las que no se vigilan solo aparecen aquí cuando fallan.
        if not previo and actual["activo"] != "failed":
            continue
        app = app_de(nombre)
        if actual["activo"] == "failed" and previo.get("activo") != "failed":
            eventos.append({"nivel": "critico" if app or actual["propia"] else "aviso", "tipo": "servicio", "app": app,
                            "texto": f"{nombre} ha fallado"})
        elif previo.get("activo") == "failed" and actual["activo"] == "active":
            eventos.append({"nivel": "ok", "tipo": "servicio", "app": app, "texto": f"{nombre} vuelve a funcionar"})
        elif (actual["usuario"] and nombre.endswith(".service") and previo.get("activo") == "active"
              and actual["activo"] == "inactive"):
            eventos.append({"nivel": "aviso", "tipo": "servicio", "app": app, "texto": f"{nombre} se ha parado"})
        if nombre.endswith(".timer") and actual["usuario"] and actual.get("ultima") and actual["ultima"] != previo.get("ultima"):
            # Si el servicio que lanza está fallado, eso ya se cuenta por su lado.
            servicio = ahora.get(f"{clave[:2]}{actual['lanza']}") or {}
            if actual.get("resultado") not in (None, "success") and servicio.get("activo") != "failed":
                eventos.append({"nivel": "critico", "tipo": "tarea", "app": app,
                                "texto": f"La tarea {nombre} se ejecutó y falló"})
    return eventos


def _git(datos: dict[str, Any]) -> dict[str, Any]:
    return {r["nombre"]: {"oid": r.get("oid"), "rama": r.get("rama"), "delante": r.get("delante", 0),
                          "recientes": [(c["sha"], c["asunto"]) for c in r.get("recientes", [])[:12]],
                          "remotas": r.get("remotas") or {}}
            for r in datos["repos"] if not r.get("error")}


def _comparar_git(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    app_de = r["repo"]
    eventos = []
    for nombre, actual in ahora.items():
        previo = antes.get(nombre)
        if not previo:
            continue
        app = app_de(nombre)
        if actual["rama"] != previo["rama"] and actual["rama"]:
            eventos.append({"nivel": "info", "tipo": "codigo", "app": app,
                            "texto": f"{nombre}: ahora en la rama {actual['rama']}"})
        elif actual["oid"] and actual["oid"] != previo["oid"]:
            shas = [sha for sha, _ in actual["recientes"]]
            nuevos = shas.index(previo["oid"]) if previo["oid"] in shas else None
            asunto = actual["recientes"][0][1] if actual["recientes"] else ""
            if nuevos:
                texto = f"{nombre}: {n(nuevos, 'commit nuevo', 'commits nuevos')} en {actual['rama']}"
            else:
                texto = f"{nombre}: la rama {actual['rama']} ha cambiado"
            eventos.append({"nivel": "info", "tipo": "codigo", "app": app, "texto": texto,
                            "detalle": {"asunto": asunto, "sha": actual["oid"]}})
        if previo["delante"] and not actual["delante"] and actual["rama"] == previo["rama"]:
            eventos.append({"nivel": "ok", "tipo": "codigo", "app": app,
                            "texto": f"{nombre}: commits subidos a {actual['rama']}"})
        for remota, oid in actual["remotas"].items():
            anterior = previo["remotas"].get(remota)
            if anterior and anterior != oid and remota.endswith(("/main", "/master")):
                eventos.append({"nivel": "info", "tipo": "codigo", "app": app,
                                "texto": f"{nombre}: {remota.split('/', 1)[1]} ha avanzado en GitHub"})
    return eventos


def _github(datos: dict[str, Any]) -> dict[str, Any]:
    return {r["slug"]: {"ci": (r.get("ci_principal") or {}).get("estado"), "principal": r.get("principal"),
                        "prs": {str(p["numero"]): p["titulo"] for p in r.get("prs", [])}}
            for r in datos["repos"] if not r.get("error")}


def _comparar_github(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    eventos = []
    for slug, actual in ahora.items():
        previo = antes.get(slug)
        if not previo:
            continue
        app = r["slug"](slug)
        nombre = r["nombre"](app) if app else slug.split("/")[1]
        if actual["ci"] == "fallo" and previo["ci"] != "fallo":
            eventos.append({"nivel": "critico", "tipo": "ci", "app": app,
                            "texto": f"{nombre}: el CI de {actual['principal']} ha fallado"})
        elif previo["ci"] == "fallo" and actual["ci"] == "ok":
            eventos.append({"nivel": "ok", "tipo": "ci", "app": app,
                            "texto": f"{nombre}: el CI de {actual['principal']} vuelve a estar en verde"})
        nuevos = [f"#{k} {v}" for k, v in actual["prs"].items() if k not in previo["prs"]]
        cerrados = [f"#{k}" for k in previo["prs"] if k not in actual["prs"]]
        if nuevos:
            eventos.append({"nivel": "info", "tipo": "pr", "app": app,
                            "texto": f"{nombre}: {n(len(nuevos), 'PR nuevo', 'PR nuevos')}", "detalle": {"prs": nuevos}})
        if cerrados:
            eventos.append({"nivel": "info", "tipo": "pr", "app": app,
                            "texto": f"{nombre}: se {'ha' if len(cerrados) == 1 else 'han'} cerrado {lista_y(cerrados)}"})
    return eventos


def _copias(datos: dict[str, Any]) -> dict[str, Any]:
    ultima = datos.get("ultima") or {}
    prueba = datos.get("prueba") or {}
    return {"ts": ultima.get("ts"), "resultado": ultima.get("resultado"), "detalles": ultima.get("detalles"),
            "prueba": prueba.get("ts"), "prueba_resultado": prueba.get("resultado"), "ejercicios": prueba.get("ejercicios") or []}


def _comparar_copias(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    eventos = []
    if ahora["ts"] and ahora["ts"] != antes.get("ts"):
        detalles = ahora.get("detalles") or {}
        if ahora["resultado"] == "ok":
            extra = lista_y([v for k, v in detalles.items() if k in ("Nuevo esta vez", "Duración") and isinstance(v, str)])
            eventos.append({"nivel": "ok", "tipo": "copia", "app": "copias",
                            "texto": "Copia de seguridad hecha" + (f": {extra}" if extra else ""), "detalle": detalles})
        elif ahora["resultado"] == "aviso":
            eventos.append({"nivel": "aviso", "tipo": "copia", "app": "copias", "texto": f"Copia de seguridad hecha, con avisos: {detalles.get('Avisos', 'mira su registro')}"})
        elif detalles.get("En este equipo"):
            eventos.append({"nivel": "critico", "tipo": "copia", "app": "copias", "texto": "La copia de seguridad se ha quedado en este equipo: no ha llegado a la nube"})
        else:
            eventos.append({"nivel": "critico", "tipo": "copia", "app": "copias", "texto": "La copia de seguridad falló"})
    if ahora["prueba"] and ahora["prueba"] != antes.get("prueba"):
        ok = ahora["prueba_resultado"] == "ok"
        eventos.append({"nivel": "ok" if ok else "critico", "tipo": "copia", "app": "copias",
                        "texto": f"Simulacro de restauración: {cuantos_bien(ahora['ejercicios'])}" if ahora["ejercicios"]
                        else "Prueba de restauración superada" if ok else "La prueba de restauración falló"})
    ahora["ejercicios"] = []  # solo hacen falta para contarlo
    return eventos


def _sistema(datos: dict[str, Any]) -> dict[str, Any]:
    encendidos = datos.get("encendidos") or []
    actual = encendidos[-1] if encendidos else {}
    return {"arranque": actual.get("id"), "apagado": actual.get("apagado"), "corte": actual.get("corte")}


def _comparar_sistema(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    if ahora["arranque"] and antes.get("arranque") and ahora["arranque"] != antes["arranque"]:
        apagado = f" tras {duracion(ahora['apagado'])} apagado" if ahora.get("apagado") else ""
        return [{"nivel": "aviso" if ahora.get("corte") else "info", "tipo": "arranque", "app": None,
                 "texto": ("El servidor arrancó después de apagarse de golpe" if ahora.get("corte")
                           else "El servidor se ha reiniciado") + apagado}]
    return []


def _publicos(datos: dict[str, Any]) -> dict[str, Any]:
    return {app: {"v4": s["ipv4"]["estado"], "v6": s["ipv6"]["estado"]} for app, s in datos["sondeos"].items()}


def _comparar_publicos(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    nombres = r["nombre"]
    eventos = []
    for app, actual in ahora.items():
        previo = antes.get(app)
        if not previo:
            continue
        if actual["v4"] == "bloqueado" and previo["v4"] != "bloqueado":
            eventos.append({"nivel": "aviso", "tipo": "publico", "app": app,
                            "texto": f"{nombres(app)}: el operador empieza a bloquearla por IPv4"})
        elif previo["v4"] == "bloqueado" and actual["v4"] == "ok":
            eventos.append({"nivel": "ok", "tipo": "publico", "app": app,
                            "texto": f"{nombres(app)}: se acabó el bloqueo por IPv4"})
    return eventos


def _compose(datos: dict[str, Any]) -> dict[str, Any]:
    return {p: sorted(info["desfasados"]) + [f"falta {s}" for s in info.get("faltan") or []] for p, info in datos["proyectos"].items()}


def _comparar_compose(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    app_de = r["proyecto"]
    eventos = []
    for proyecto, actual in ahora.items():
        if (anterior := antes.get(proyecto)) is None:
            continue
        for servicio in actual:
            if servicio.startswith("falta ") and servicio not in anterior:
                eventos.append({"nivel": "critico", "tipo": "despliegue", "app": app_de(proyecto),
                                "texto": f"{proyecto}: {servicio}, que está en el docker-compose.yml"})
        for servicio in anterior:
            if servicio.startswith("falta ") and servicio not in actual:
                eventos.append({"nivel": "ok", "tipo": "despliegue", "app": app_de(proyecto),
                                "texto": f"{proyecto}: ya no {servicio}"})
        desfasados, previo = ([s for s in x if not s.startswith("falta ")] for x in (actual, anterior))
        if desfasados and not previo:
            eventos.append({"nivel": "aviso", "tipo": "despliegue", "app": app_de(proyecto),
                            "texto": f"{proyecto}: el docker-compose.yml ha cambiado y falta aplicarlo"})
        elif previo and not desfasados:
            eventos.append({"nivel": "ok", "tipo": "despliegue", "app": app_de(proyecto),
                            "texto": f"{proyecto}: compose aplicado"})
    return eventos


def _puerta(datos: dict[str, Any]) -> dict[str, Any]:
    """Lo que ha hecho la puerta por su cuenta. Lo que se le manda desde Timón ya se apunta al mandarlo, con quién ha sido."""
    # Los apuntes no son noticia, menos el de cómo ha ido un simulacro.
    sucesos = [s for s in datos["sucesos"] if (s["gravedad"] != "apunte" or s["clase"] == "maniobras") and s["quien"] != "timon"]
    dominios = {w["id"]: w["dominio"] for w in datos["webs"]}
    return {"ultimo": max((s["id"] for s in datos["sucesos"]), default=0), "sucesos": [
        {"id": s["id"], "ts": s["momento"], "nivel": {"grave": "critico", "apunte": "ok"}.get(s["gravedad"], "aviso"), "dominio": dominios.get(s["web"]),
         "texto": s["texto"]} for s in reversed(sucesos)]}


def _comparar_puerta(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    nuevos = [s for s in ahora["sucesos"] if s["id"] > antes["ultimo"]]
    ahora["sucesos"] = []  # basta recordar por dónde se va
    return [{"nivel": s["nivel"], "tipo": "seguridad", "app": r["dominio"](s["dominio"]), "texto": s["texto"], "ts": s["ts"]}
            for s in nuevos]


DETECTORES: dict[str, tuple[Callable[[dict[str, Any]], dict[str, Any]], Callable[..., list[Evento]]]] = {
    "centinela": (_centinela, _comparar_centinela),
    "docker": (_docker, _comparar_docker),
    "systemd": (_systemd, _comparar_systemd),
    "git": (_git, _comparar_git),
    "github": (_github, _comparar_github),
    "copias": (_copias, _comparar_copias),
    "sistema": (_sistema, _comparar_sistema),
    "publicos": (_publicos, _comparar_publicos),
    "compose": (_compose, _comparar_compose),
    "puerta": (_puerta, _comparar_puerta),
}


def detectar(fuente: str, antes: dict[str, Any] | None, datos: dict[str, Any],
             resolver: dict[str, Callable[[str], Any]]) -> tuple[dict[str, Any], list[Evento]]:
    """Devuelve el nuevo resumen de la fuente y los eventos desde el anterior."""
    if fuente not in DETECTORES:
        return {}, []
    resumir, comparar = DETECTORES[fuente]
    resumen = resumir(datos)
    if antes is None:
        return resumen, []
    completos: Resolutores = {clave: resolver.get(clave, _nada) for clave in
                              ("nombre", "contenedor", "unidad", "repo", "slug", "proyecto", "dominio")}
    completos["nombre"] = resolver.get("nombre", lambda x: x)
    return resumen, comparar(antes, resumen, completos)


def _nada(_valor: str) -> None:
    return None

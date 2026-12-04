"""Bitácora: detecta lo que ha pasado comparando cada lectura con la anterior.

Para no repetir eventos al reiniciar Timón, el último estado resumido de cada
fuente se guarda en la base de datos. La primera vez solo se guarda, sin anotar.
"""

from __future__ import annotations

import time
from typing import Any, Callable

from .textos import lista_y, n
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


def _docker(datos: dict[str, Any]) -> dict[str, Any]:
    return {c["nombre"]: {"estado": c["estado"], "salud": c["salud"], "iniciado": c["iniciado"],
                          "imagen": c["imagen_id"], "revision": c["revision"], "codigo": c["codigo_salida"],
                          "proyecto": c["proyecto"]}
            for c in datos["contenedores"] if not c.get("una_vez")}


def _comparar_docker(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    app_de = r["contenedor"]
    eventos = []
    for nombre, actual in ahora.items():
        previo = antes.get(nombre)
        app = app_de(nombre)
        if not previo:
            if actual["proyecto"]:
                eventos.append({"nivel": "info", "tipo": "contenedor", "app": app, "texto": f"Se ha creado {nombre}"})
            continue
        if actual["imagen"] != previo["imagen"]:
            version = f" ({actual['revision'][:7]})" if actual.get("revision") else ""
            eventos.append({"nivel": "ok", "tipo": "despliegue", "app": app,
                            "texto": f"{nombre} se ha actualizado a una imagen nueva{version}",
                            "detalle": {"revision": actual.get("revision"), "anterior": previo.get("revision")}})
        elif previo["estado"] == "running" and actual["estado"] != "running":
            # Un contenedor suelto (pruebas, órdenes a mano) que termina no es una caída.
            eventos.append({"nivel": "critico" if actual["proyecto"] else "info", "tipo": "contenedor", "app": app,
                            "texto": f"{nombre} se ha parado" + (f" (código {actual['codigo']})" if actual["codigo"] else "")})
        elif previo["estado"] != "running" and actual["estado"] == "running":
            eventos.append({"nivel": "ok", "tipo": "contenedor", "app": app, "texto": f"{nombre} vuelve a estar en marcha"})
        elif actual["estado"] == "running" and actual["iniciado"] != previo["iniciado"]:
            eventos.append({"nivel": "aviso", "tipo": "contenedor", "app": app, "texto": f"{nombre} se ha reiniciado"})
        if actual["salud"] == "unhealthy" and previo["salud"] != "unhealthy":
            eventos.append({"nivel": "critico", "tipo": "contenedor", "app": app,
                            "texto": f"{nombre} no pasa su comprobación de salud"})
        elif previo["salud"] == "unhealthy" and actual["salud"] == "healthy":
            eventos.append({"nivel": "ok", "tipo": "contenedor", "app": app, "texto": f"{nombre} vuelve a estar sano"})
    for nombre, previo in antes.items():
        if nombre not in ahora and previo.get("proyecto"):
            eventos.append({"nivel": "info", "tipo": "contenedor", "app": app_de(nombre), "texto": f"Se ha eliminado {nombre}"})
    return eventos


def _systemd(datos: dict[str, Any]) -> dict[str, Any]:
    return {f"{'u' if u['usuario'] else 's'}:{u['nombre']}": {"activo": u["activo"], "ultima": u.get("ultima"),
                                                             "resultado": u.get("ultimo_resultado"), "usuario": u["usuario"]}
            for u in datos["unidades"]}


def _comparar_systemd(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    app_de = r["unidad"]
    eventos = []
    for clave, actual in ahora.items():
        previo = antes.get(clave)
        nombre = clave[2:]
        if not previo:
            continue
        app = app_de(nombre)
        if actual["activo"] == "failed" and previo["activo"] != "failed":
            eventos.append({"nivel": "critico", "tipo": "servicio", "app": app, "texto": f"{nombre} ha fallado"})
        elif previo["activo"] == "failed" and actual["activo"] == "active":
            eventos.append({"nivel": "ok", "tipo": "servicio", "app": app, "texto": f"{nombre} vuelve a funcionar"})
        elif (actual["usuario"] and nombre.endswith(".service") and previo["activo"] == "active"
              and actual["activo"] == "inactive"):
            eventos.append({"nivel": "aviso", "tipo": "servicio", "app": app, "texto": f"{nombre} se ha parado"})
        if nombre.endswith(".timer") and actual["usuario"] and actual.get("ultima") and actual["ultima"] != previo.get("ultima"):
            if actual.get("resultado") not in (None, "success"):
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
            "prueba": prueba.get("ts"), "prueba_resultado": prueba.get("resultado")}


def _comparar_copias(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    eventos = []
    if ahora["ts"] and ahora["ts"] != antes.get("ts"):
        detalles = ahora.get("detalles") or {}
        if ahora["resultado"] == "ok":
            extra = lista_y([v for k, v in detalles.items() if k in ("Nuevo esta vez", "Duración") and isinstance(v, str)])
            eventos.append({"nivel": "ok", "tipo": "copia", "app": "copias",
                            "texto": "Copia de seguridad hecha" + (f": {extra}" if extra else ""), "detalle": detalles})
        else:
            eventos.append({"nivel": "critico", "tipo": "copia", "app": "copias", "texto": "La copia de seguridad falló"})
    if ahora["prueba"] and ahora["prueba"] != antes.get("prueba"):
        ok = ahora["prueba_resultado"] == "ok"
        eventos.append({"nivel": "ok" if ok else "critico", "tipo": "copia", "app": "copias",
                        "texto": "Prueba de restauración superada" if ok else "La prueba de restauración falló"})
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
    return {p: sorted(info["desfasados"]) for p, info in datos["proyectos"].items()}


def _comparar_compose(antes: dict[str, Any], ahora: dict[str, Any], r: Resolutores) -> list[Evento]:
    app_de = r["proyecto"]
    eventos = []
    for proyecto, desfasados in ahora.items():
        previo = antes.get(proyecto)
        if previo is None:
            continue
        if desfasados and not previo:
            eventos.append({"nivel": "aviso", "tipo": "despliegue", "app": app_de(proyecto),
                            "texto": f"{proyecto}: el docker-compose.yml ha cambiado y falta aplicarlo"})
        elif previo and not desfasados:
            eventos.append({"nivel": "ok", "tipo": "despliegue", "app": app_de(proyecto),
                            "texto": f"{proyecto}: compose aplicado"})
    return eventos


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
                              ("nombre", "contenedor", "unidad", "repo", "slug", "proyecto")}
    completos["nombre"] = resolver.get("nombre", lambda x: x)
    return resumen, comparar(antes, resumen, completos)


def _nada(_valor: str) -> None:
    return None

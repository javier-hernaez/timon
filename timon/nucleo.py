"""El corazón de Timón: lanza las fuentes, guarda su estado y calcula lo derivado.

- Cada fuente se ejecuta en su propio ritmo en un grupo de hilos; nunca dos
  veces a la vez la misma.
- Tras cada lectura se recalculan las apps, «lo que te toca» y la bitácora, y
  se avisa a los navegadores conectados (SSE) solo si algo visible ha cambiado.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from . import atencion, bitacora, catalogo, pases, rutas
from .almacen import Almacen
from .claude import Claude, ErrorEncargo
from .config import Config
from .equipo import Equipo, ErrorEquipo
from .fuentes import Fuente
from .fuentes import git as fgit
from .fuentes.centinela import FuenteCentinela, leer_apps
from .fuentes.docker import ClienteDocker, FuenteCompose, FuenteConsumo, FuenteDiscoDocker, FuenteDocker
from .fuentes.github import FuenteGitHub
from .fuentes.iconos import FuenteIconos
from .fuentes.imagenes import FuenteImagenes
from .fuentes.puerta import FuentePuerta, Puerta
from .fuentes.sistema import FuenteSistema, memoria
from .fuentes.systemd import FuenteSystemd
from .fuentes.varias import FuenteCopias, FuentePublicos, FuentePuertos
from .pendientes import Pendientes

log = logging.getLogger("timon")

# Claves que cambian en cada lectura sin que cambie nada que importe.
VOLATILES = {"ts", "ms", "generado", "fuentes", "ultima_ronda", "ultimo_fetch", "duracion", "version"}


def _sin_volatiles(valor: Any) -> Any:
    if isinstance(valor, dict):
        return {k: _sin_volatiles(v) for k, v in valor.items() if k not in VOLATILES}
    if isinstance(valor, list):
        return [_sin_volatiles(v) for v in valor]
    return valor


class Estado:
    """Último resultado de cada fuente, protegido para hilos, con aviso a quien espere."""

    def __init__(self) -> None:
        self._condicion = threading.Condition()
        self.fuentes: dict[str, dict[str, Any]] = {}
        self.version = 0
        self.publico: dict[str, Any] = {}
        self.cuerpo: bytes = b"{}"
        self._huella = ""
        self.mensajes: deque[tuple[int, str, Any]] = deque(maxlen=300)
        self._secuencia = 0

    def poner_fuente(self, nombre: str, datos: Any = None, error: str | None = None, duracion: float = 0) -> None:
        with self._condicion:
            previo = self.fuentes.get(nombre) or {}
            self.fuentes[nombre] = {
                "datos": datos if error is None else previo.get("datos"),
                "error": error,
                "ts": time.time(),
                "duracion": round(duracion, 3),
            }

    def instantanea(self) -> dict[str, dict[str, Any]]:
        with self._condicion:
            return dict(self.fuentes)

    def publicar(self, publico: dict[str, Any]) -> bool:
        """Guarda el estado visible; devuelve True si ha cambiado algo que importe."""
        huella = hashlib.sha256(json.dumps(_sin_volatiles(publico), sort_keys=True, default=str).encode()).hexdigest()
        with self._condicion:
            cambiado = huella != self._huella
            if cambiado:
                self._huella = huella
                self.version += 1
            publico["version"] = self.version
            self.publico = publico
            self.cuerpo = json.dumps(publico, ensure_ascii=False, separators=(",", ":"), default=str).encode()
            if cambiado:
                self._emitir_sin_cerrojo("estado", {"version": self.version})
            return cambiado

    def emitir(self, tipo: str, datos: Any) -> None:
        with self._condicion:
            self._emitir_sin_cerrojo(tipo, datos)

    def _emitir_sin_cerrojo(self, tipo: str, datos: Any) -> None:
        self._secuencia += 1
        self.mensajes.append((self._secuencia, tipo, datos))
        self._condicion.notify_all()

    def esperar(self, desde: int, timeout: float) -> list[tuple[int, str, Any]]:
        with self._condicion:
            if not any(s > desde for s, _, _ in self.mensajes):
                self._condicion.wait(timeout)
            return [m for m in self.mensajes if m[0] > desde]

    @property
    def secuencia(self) -> int:
        with self._condicion:
            return self._secuencia


# Ninguna fuente tarda tanto: si pasa, es que se ha quedado colgada.
ATASCO = 15 * 60
SIN_VUELTAS = 60


class Planificador:
    def __init__(self, fuentes: list[Fuente], estado: Estado, al_terminar: Callable[[str], None]) -> None:
        self.fuentes = {f.nombre: f for f in fuentes}
        self.estado = estado
        self.al_terminar = al_terminar
        self._proxima = {f.nombre: time.time() + f.retraso_inicial for f in fuentes}
        self._en_marcha: dict[str, float] = {}  # nombre y cuándo empezó
        self._vuelta: float | None = None
        self._cerrojo = threading.Lock()
        self._parar = threading.Event()
        self._despertar = threading.Event()
        self._hilos = ThreadPoolExecutor(max_workers=6, thread_name_prefix="fuente")

    def iniciar(self) -> None:
        threading.Thread(target=self._bucle, name="planificador", daemon=True).start()

    def parar(self) -> None:
        self._parar.set()
        self._despertar.set()
        self._hilos.shutdown(wait=False, cancel_futures=True)

    def forzar(self, *nombres: str) -> None:
        with self._cerrojo:
            for nombre in nombres or self.fuentes:
                if nombre in self._proxima:
                    self._proxima[nombre] = 0
        self._despertar.set()

    def problemas(self) -> list[str]:
        """Por qué los datos del panel pueden estar parados sin que ninguna fuente haya dado error."""
        ahora = time.monotonic()
        with self._cerrojo:
            colgadas = [n for n, desde in self._en_marcha.items() if ahora - desde > ATASCO]
            parado = self._vuelta is not None and ahora - self._vuelta > SIN_VUELTAS
        return (["el planificador no avanza"] if parado else []) + [f"la fuente {n} no termina" for n in colgadas]

    def _bucle(self) -> None:
        while not self._parar.is_set():
            self._vuelta = time.monotonic()
            ahora = time.time()
            with self._cerrojo:
                listas = [n for n, t in self._proxima.items() if t <= ahora and n not in self._en_marcha]
                for nombre in listas:
                    self._en_marcha[nombre] = time.monotonic()
            for nombre in listas:
                self._hilos.submit(self._ejecutar, nombre)
            self._despertar.wait(0.5)
            self._despertar.clear()

    def _ejecutar(self, nombre: str) -> None:
        fuente = self.fuentes[nombre]
        inicio = time.monotonic()
        try:
            datos = fuente.recoger()
            self.estado.poner_fuente(nombre, datos, None, time.monotonic() - inicio)
        except Exception as error:  # una fuente rota no puede tumbar las demás
            if self._parar.is_set():
                return
            log.warning("fuente %s: %s", nombre, error)
            self.estado.poner_fuente(nombre, None, str(error) or error.__class__.__name__, time.monotonic() - inicio)
        finally:
            with self._cerrojo:
                self._en_marcha.pop(nombre, None)
                self._proxima[nombre] = time.time() + fuente.intervalo
        try:
            self.al_terminar(nombre)
        except Exception:
            log.exception("al procesar %s", nombre)


def _copias_en_corto(copias: dict[str, Any]) -> dict[str, Any] | None:
    """Sin lo que se probó en el simulacro uno a uno, que es largo y solo lo quiere la página de seguridad."""
    prueba = copias.get("prueba")
    return {**copias, "prueba": prueba and {k: v for k, v in prueba.items() if k != "ejercicios"}} if copias else None


class Timon:
    """Junta configuración, base de datos, fuentes y estado. La web habla con esto."""

    def __init__(self, config: Config, almacen: Almacen, *, fuentes: list[Fuente] | None = None,
                 equipo: Equipo | None = None) -> None:
        self.config = config
        self.almacen = almacen
        self.estado = Estado()
        self.pendientes = Pendientes(almacen)
        self.docker = ClienteDocker(config.docker)
        self.equipo = equipo or Equipo(self.docker, Puerta(config.rompeolas) if config.rompeolas else None)
        self.apps: list[dict[str, Any]] = []
        self.unidades_permitidas: set[str] = set()
        self._recalcular = threading.Lock()
        self._problemas: list[str] = []
        self._despliegues_cache: dict[tuple[str, str, str], int] = {}
        self._parar = threading.Event()
        self._escuchar_docker = fuentes is None
        self.iconos = FuenteIconos(lambda: self.apps, rutas.carpeta_iconos())
        self.planificador = Planificador(fuentes if fuentes is not None else self._fuentes(), self.estado,
                                         self._al_terminar)
        self.claude = Claude(config, almacen, self.estado.emitir, self.contexto_claude)

    # ------------------------------------------------------------ montaje
    def _fuentes(self) -> list[Fuente]:
        c = self.config
        fuentes: list[Fuente] = [
            FuenteSistema(c.discos, c.interfaz_red, self.almacen),
            FuenteDocker(self.docker),
            FuenteConsumo(self.docker, self.almacen, lambda: memoria()["total"]),
            FuenteCompose(self.docker),
            FuenteDiscoDocker(self.docker),
            FuenteSystemd(c.unidades_usuario, self._unidades_sistema()),
            fgit.FuenteGit(c.proyectos, c.repos_extra, c.fetch_minutos),
            FuentePuertos(),
            self.iconos,
        ]
        if c.centinela_db and c.centinela_db.exists():
            fuentes.append(FuenteCentinela(c.centinela_db, c.centinela_apps))
        if c.copias and (c.copias / "estado.json").exists():
            fuentes.append(FuenteCopias(c.copias))
        if c.github:
            fuentes.append(FuenteGitHub(self._slugs))
        if c.imagenes:
            fuentes.append(FuenteImagenes(self.docker, self.almacen))
        if c.publicos:
            fuentes.append(FuentePublicos(self._urls_publicas))
        if c.rompeolas:
            fuentes.append(FuentePuerta(self.equipo.leer_puerta))
        return fuentes

    def _unidades_sistema(self) -> list[str]:
        unidades = set(self.config.unidades_sistema)
        for app in leer_apps(self.config.centinela_apps).values():
            for comprobacion in app["comprobaciones"]:
                if comprobacion.get("tipo") == "systemd" and not comprobacion.get("usuario") and comprobacion.get("unidad"):
                    unidades.add(comprobacion["unidad"])
        return sorted(unidades)

    def _slugs(self) -> list[str]:
        datos = self.estado.instantanea().get("git", {}).get("datos") or {}
        return [r["github"] for r in datos.get("repos", []) if r.get("github")]

    def _urls_publicas(self) -> dict[str, str]:
        return {a["id"]: a.get("comprobacion_publica") or a["url"] for a in self.apps
                if a.get("url", "") and a["url"].startswith("https://")}

    def iniciar(self) -> None:
        self.planificador.iniciar()
        if self._escuchar_docker:
            threading.Thread(target=self.docker.escuchar, args=(self._evento_docker, self._parar),
                             name="eventos-docker", daemon=True).start()
        threading.Thread(target=self._mantenimiento, name="mantenimiento", daemon=True).start()
        self.claude.iniciar()
        self.almacen.anotar("info", "timon", "Timón ha arrancado")

    def problemas(self) -> list[str]:
        """Lo que va mal en el propio Timón. Se apunta en el registro cuando cambia, no en cada consulta."""
        problemas = self.planificador.problemas()
        if self.claude.parado:
            problemas.append("la cola de encargos a Claude no se atiende")
        if problemas != self._problemas:
            self._problemas = problemas
            log.warning("salud: %s", "; ".join(problemas) or "todo vuelve a ir bien")
        return problemas

    def parar(self) -> None:
        self._parar.set()
        self.planificador.parar()
        self.claude.parar()
        with self._recalcular:  # si una fuente está guardando lo suyo, termina antes de que se cierre la base de datos
            pass

    def _evento_docker(self, evento: dict[str, Any]) -> None:
        if evento.get("Action", "").split(":")[0] in ("start", "die", "stop", "restart", "destroy", "create",
                                                      "health_status", "oom", "kill", "pause", "unpause"):
            self.planificador.forzar("docker")

    def _mantenimiento(self) -> None:
        while not self._parar.wait(3600):
            try:
                self.almacen.limpiar()
            except Exception:
                log.exception("limpieza")

    # ------------------------------------------------------------- derivados
    def _al_terminar(self, fuente: str) -> None:
        with self._recalcular:
            if self._parar.is_set():
                return
            instantanea = self.estado.instantanea()
            self._bitacora(fuente, instantanea)
            self._componer(instantanea)
            if fuente == "sistema":
                self.estado.emitir("metricas", self.metricas_vivas())

    def _resolutores(self) -> dict[str, Callable[[str], Any]]:
        apps = self.apps

        def nombre(ident: str) -> str:
            app = next((a for a in apps if a["id"] == ident or a.get("centinela") == ident), None)
            return app["nombre"] if app else ident

        def contenedor(nombre_: str) -> str | None:
            return next((a["id"] for a in apps if nombre_ in a["contenedores"]), None)

        def unidad(nombre_: str) -> str | None:
            return next((a["id"] for a in apps if nombre_ in a["unidades"]), None)

        def repo(nombre_: str) -> str | None:
            return next((a["id"] for a in apps if a.get("repo") == nombre_), None)

        def slug(slug_: str) -> str | None:
            datos = (self.estado.instantanea().get("git") or {}).get("datos") or {}
            local = next((r["nombre"] for r in datos.get("repos", []) if r.get("github") == slug_), None)
            return repo(local) if local else None

        def proyecto(nombre_: str) -> str | None:
            return next((a["id"] for a in apps if a.get("docker") == nombre_), None)

        def dominio(nombre_: str | None) -> str | None:
            return next((a["id"] for a in apps if nombre_ and urlsplit(a.get("url") or "").hostname == nombre_), None)

        return {"nombre": nombre, "contenedor": contenedor, "unidad": unidad, "repo": repo, "slug": slug,
                "proyecto": proyecto, "dominio": dominio}

    def _bitacora(self, fuente: str, instantanea: dict[str, dict[str, Any]]) -> None:
        entrada = instantanea.get(fuente) or {}
        if entrada.get("error") or not entrada.get("datos"):
            return
        clave = f"bitacora:{fuente}"
        anterior = self.almacen.recuerdo(clave)
        resumen, eventos = bitacora.detectar(fuente, anterior, entrada["datos"], self._resolutores())
        if resumen:
            self.almacen.recordar(clave, resumen)
        for evento in eventos:
            guardado = self.almacen.anotar(evento["nivel"], evento["tipo"], evento["texto"], evento.get("app"),
                                           evento.get("detalle"), evento.get("ts"))
            self.estado.emitir("bitacora", guardado)

    def _despliegues(self, instantanea: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """¿Qué commit lleva cada app desplegada y cuántos le faltan de la rama principal?"""
        docker = (instantanea.get("docker") or {}).get("datos") or {}
        repos = {r["nombre"]: r for r in ((instantanea.get("git") or {}).get("datos") or {}).get("repos", [])}
        resultado = {}
        for app in self.apps:
            repo = repos.get(app.get("repo") or "")
            if not repo or repo.get("error") or not repo.get("principal"):
                continue
            revisiones = {c["revision"] for c in docker.get("contenedores", [])
                          if c["nombre"] in app["contenedores"] and c.get("revision") and c["estado"] == "running"}
            if len(revisiones) != 1:
                continue
            revision = revisiones.pop()
            destino = f"origin/{repo['principal']}"
            oid_destino = (repo.get("remotas") or {}).get(destino)
            if not oid_destino:
                continue
            ruta = Path(repo["ruta"])
            clave = (str(ruta), revision, oid_destino)
            if clave not in self._despliegues_cache:
                try:
                    if not fgit.contiene(ruta, revision):
                        continue
                    self._despliegues_cache[clave] = fgit.commits_entre(ruta, revision, destino)
                except Exception:
                    continue
            pendientes = self._despliegues_cache[clave]
            ultimo = next((c["ts"] for c in repo.get("recientes", [])), None)
            resultado[app["id"]] = {
                "revision": revision, "destino": oid_destino, "rama": repo["principal"], "pendientes": pendientes,
                # Damos una hora al CI para publicar la imagen antes de avisar en serio.
                "viejo": bool(pendientes) and (ultimo is None or time.time() - ultimo > 3600),
            }
        return resultado

    def _componer(self, instantanea: dict[str, dict[str, Any]]) -> None:
        datos = lambda nombre: (instantanea.get(nombre) or {}).get("datos") or {}
        centinela = datos("centinela")
        self.apps = catalogo.construir(
            self.config,
            centinela.get("apps") or leer_apps(self.config.centinela_apps),
            datos("docker").get("contenedores", []),
            datos("git").get("repos", []),
            datos("systemd").get("unidades", []),
        )
        self.unidades_permitidas = {u["nombre"] for u in datos("systemd").get("unidades", []) if u["usuario"]}
        despliegues = self._despliegues(instantanea)
        abiertos = self.pendientes.abiertos()
        contexto = atencion.Contexto(self.config, self.apps, instantanea, abiertos, despliegues,
                                     clave_debil=bool(self.almacen.recuerdo("clave_debil")),
                                     sin_llave=bool(self.config.dominios)
                                     and not self.almacen.uno("SELECT 1 AS si FROM llaves LIMIT 1"))
        todos = atencion.calcular(contexto)
        silencios = self._silencios()
        visibles, silenciados = [], []
        for aviso in todos:
            silencio = silencios.get(aviso["id"])
            if silencio and (silencio["huella"] is None or silencio["huella"] == aviso["huella"]):
                aviso["silenciado_hasta"] = silencio["hasta"]
                silenciados.append(aviso)
            else:
                visibles.append(aviso)
        self._estado_apps(visibles, centinela, despliegues, datos("docker"), datos("git"), datos("github"), datos("publicos"),
                          atencion.cerradas(contexto))
        sistema = datos("sistema")
        publico = {
            "generado": time.time(),
            "equipo": sistema.get("nombre_equipo"),
            "portada": atencion.frase(visibles, self.apps),
            "atencion": visibles,
            "silenciados": silenciados,
            "apps": self.apps,
            "repos": datos("git").get("repos", []),
            "github": datos("github") or None,
            "contenedores": datos("docker").get("contenedores", []),
            "compose": datos("compose").get("proyectos", {}),
            "unidades": datos("systemd").get("unidades", []),
            "comprobaciones": centinela.get("comprobaciones", []),
            "incidentes": centinela.get("incidentes", []),
            "barras_app": centinela.get("barras_app", {}),
            "disponibilidad": centinela.get("disponibilidad_7d", {}),
            "publicos": datos("publicos").get("sondeos", {}),
            "copias": _copias_en_corto(datos("copias")),
            "encendidos": sistema.get("encendidos", []),
            "red": {k: v for k, v in (sistema.get("red") or {}).items() if k not in ("rx", "tx", "bajada", "subida")},
            "imagenes": datos("imagenes").get("imagenes", []),
            "docker_disco": datos("docker_disco") or None,
            "puertos": self._puertos(datos("puertos").get("puertos", []), datos("docker"), datos("systemd")),
            "despliegues": despliegues,
            "pendientes": {"abiertos": len(abiertos),
                           "vencidos": sum(1 for p in abiertos if p.get("vence") and p["vence"] < time.strftime("%Y-%m-%d"))},
            "centinela_url": self.config.centinela_url,
            "avisos_unidades": self.config.avisos_unidades,
            "fuentes": {n: {"ts": f["ts"], "error": f["error"], "duracion": f["duracion"]} for n, f in instantanea.items()},
        }
        self.estado.publicar(publico)

    def _estado_apps(self, avisos: list[dict[str, Any]], centinela: dict[str, Any], despliegues: dict[str, Any],
                     docker: dict[str, Any], git: dict[str, Any], github: dict[str, Any], publicos: dict[str, Any],
                     cerradas: dict[str, str]) -> None:
        por_app: dict[str, list[dict[str, Any]]] = {}
        for aviso in avisos:
            if aviso.get("app"):
                por_app.setdefault(aviso["app"], []).append(aviso)
        contenedores = {c["nombre"]: c for c in docker.get("contenedores", [])}
        repos = {r["nombre"]: r for r in git.get("repos", [])}
        github_repos = {r["slug"]: r for r in (github.get("repos") or [])}
        comprobaciones = centinela.get("comprobaciones", [])
        for app in self.apps:
            propios = por_app.get(app["id"], [])
            caidas = [a for a in propios if a["categoria"] == "caida" and a["nivel"] == "critico"]
            app["estado"] = "caido" if caidas else ("aviso" if any(a["categoria"] == "caida" for a in propios) else "ok")
            app["problema"] = cerradas.get(app["id"]) or (
                None if not caidas else "no responde" if any(a["no_responde"] for a in caidas) else "con fallos")
            lista = [c for c in comprobaciones if c["app"] == (app.get("centinela") or app["id"])]
            mios = [contenedores[n] for n in app["contenedores"] if n in contenedores]
            if app["id"] in cerradas:
                app["estado"] = "cerrada"
            elif not lista and not mios and not app["unidades"]:
                app["estado"] = "sin_vigilar"
            app["avisos"] = len(propios)
            app["comprobaciones"] = len(lista)
            app["en_marcha"] = sum(1 for c in mios if c["estado"] == "running")
            app["total_contenedores"] = len(mios)
            repo = repos.get(app.get("repo") or "")
            app["git"] = {
                "rama": repo.get("rama"), "cambios": repo["cambios"]["total"], "delante": repo.get("delante", 0),
                "detras": repo.get("detras", 0), "github": repo.get("github"),
            } if repo and not repo.get("error") else None
            remoto = github_repos.get((repo or {}).get("github") or "")
            app["github"] = {
                "url": remoto["url"], "prs": len(remoto["prs"]),
                "ci": (remoto.get("ci_principal") or {}).get("estado"),
            } if remoto and not remoto.get("error") else None
            app["despliegue"] = despliegues.get(app["id"])
            app["barras"] = (centinela.get("barras_app") or {}).get(app.get("centinela") or "")
            app["disponibilidad"] = (centinela.get("disponibilidad_7d") or {}).get(app.get("centinela") or "")
            app["publico"] = (publicos.get("sondeos") or {}).get(app["id"])
            icono = self.iconos.indice.get(app["id"])
            app["icono"] = {"url": f"/iconos/{app['id']}?v={icono['version']}", "forma": icono["forma"]} if icono else None
            # Lo que necesita el índice: si se puede abrir, y si para eso hay que estar en el propio equipo.
            app["se_abre"] = bool(app.get("url") or (app.get("local") and app["grupo"] != "Infraestructura"))
            app["es_timon"] = catalogo.es_el_panel(app, self.config)
            app["solo_aqui"] = not app.get("url") and catalogo.es_de_este_equipo(app.get("local"))
            app["con_pase"] = bool(app.get("pase") and pases.secreto(app["id"]))

    def _silencios(self) -> dict[str, dict[str, Any]]:
        ahora = int(time.time())
        filas = self.almacen.consulta("SELECT * FROM silencios WHERE hasta IS NULL OR hasta > ?", (ahora,))
        return {f["clave"]: f for f in filas}

    def _puertos(self, puertos: list[dict[str, Any]], docker: dict[str, Any],
                 systemd: dict[str, Any]) -> list[dict[str, Any]]:
        conocidos = {22: "SSH", 53: "DNS del sistema", 631: "Impresión (CUPS)", 5432: "PostgreSQL", 3306: "MySQL",
                     6379: "Redis", 80: "HTTP", 443: "HTTPS"}
        por_pid = {u["pid"]: u["nombre"] for u in systemd.get("unidades", []) if u.get("pid")}
        publicados: dict[int, str] = {}
        for contenedor in docker.get("contenedores", []):
            for p in contenedor["puertos"]:
                publicados[p["publico"]] = contenedor["nombre"]
        locales: dict[int, str] = {}
        for app in self.apps:
            for url in (app.get("local"),):
                if url and url.rsplit(":", 1)[-1].isdigit():
                    locales[int(url.rsplit(":", 1)[-1])] = app["nombre"]
        resultado, vistos = [], set()
        for p in puertos:
            if (p["puerto"], p["ambito"]) in vistos:
                continue
            vistos.add((p["puerto"], p["ambito"]))
            unidad = por_pid.get(p.get("pid"))
            app = locales.get(p["puerto"]) or next((a["nombre"] for a in self.apps if unidad and unidad in a["unidades"]), None)
            resultado.append({**p, "contenedor": publicados.get(p["puerto"]), "app": app, "unidad": unidad,
                              "conocido": conocidos.get(p["puerto"])})
        return resultado

    # ------------------------------------------------------------- consultas
    def recomponer(self) -> None:
        with self._recalcular:
            self._componer(self.estado.instantanea())

    @property
    def con_puerta(self) -> bool:
        return "puerta" in self.planificador.fuentes

    def puerta(self) -> dict[str, Any]:
        """Lo último que se sabe de la puerta de las webs; vacío si no hay o aún no se ha leído."""
        return (self.estado.instantanea().get("puerta") or {}).get("datos") or {}

    def simulacros(self) -> dict[str, Any]:
        """Los dos, contados igual: el de un ataque, que lo hace la puerta, y el de restaurar la copia. None si aún no se ha hecho ninguno."""
        ataque = self.puerta().get("maniobras")
        copias = (self.estado.instantanea().get("copias") or {}).get("datos") or {}
        prueba, en_marcha = copias.get("prueba") or {}, copias.get("en_marcha")
        return {
            "ataque": ataque and {
                "momento": ataque["momento"], "dura": ataque["dura"], "ejercicios": ataque["ejercicios"],
                "en_marcha": {"hechos": len(ataque["ejercicios"]), "total": ataque["total"], "ahora": ""} if ataque["en_marcha"] else None},
            "copia": {"momento": prueba.get("ts"), "dura": prueba.get("dura"), "ejercicios": prueba.get("ejercicios") or [],
                      "en_marcha": en_marcha} if prueba.get("ejercicios") or en_marcha else None,
        }

    def releer_puerta(self) -> None:
        """Ahora, sin esperar a su turno. Y otra vez después, por si había una lectura a medias con lo de antes."""
        self.estado.poner_fuente("puerta", self.equipo.leer_puerta())
        self._al_terminar("puerta")
        self.planificador.forzar("puerta")

    def anotar_clave_debil(self, debil: bool) -> None:
        if debil != bool(self.almacen.recuerdo("clave_debil")):
            self.almacen.recordar("clave_debil", debil)
            self.recomponer()

    def metricas_vivas(self) -> dict[str, Any]:
        sistema = (self.estado.instantanea().get("sistema") or {}).get("datos") or {}
        red = sistema.get("red") or {}
        return {
            "ts": time.time(),
            "revisado": ((self.estado.instantanea().get("centinela") or {}).get("datos") or {}).get("ultima_ronda"),
            "cpu": sistema.get("cpu"),
            "carga": sistema.get("carga"),
            "nucleos": sistema.get("nucleos"),
            "memoria": sistema.get("memoria"),
            "discos": sistema.get("discos"),
            "temperatura": sistema.get("temperatura"),
            "arranque": sistema.get("arranque"),
            "bajada": red.get("bajada"),
            "subida": red.get("subida"),
            "contenedores": self._consumo(),
        }

    def icono(self, app: str) -> tuple[bytes, str, str] | None:
        """El icono guardado de una app: contenido, tipo y versión."""
        leido = self.iconos.leer(app)
        return (*leido, self.iconos.indice[app]["version"]) if leido else None

    def _consumo(self) -> dict[str, Any]:
        datos = (self.estado.instantanea().get("consumo") or {}).get("datos") or {}
        return datos.get("contenedores", {})

    def contexto_claude(self, datos: dict[str, Any]) -> dict[str, Any]:
        """Lo que Timón sabe del aviso, la app o el repo de un encargo, escrito para Claude."""
        publico = self.estado.publico or {}
        aviso = None
        if datos.get("aviso"):
            aviso = next((a for a in publico.get("atencion", []) if a["id"] == datos["aviso"]), None)
            if not aviso:
                raise ErrorEncargo("Ese aviso ya no está: puede que se haya arreglado solo.")
        app_id = (aviso or {}).get("app") or datos.get("app")
        app = next((a for a in self.apps if a["id"] == app_id), None)
        if datos.get("app") and not app:
            raise ErrorEncargo("No conozco esa app.")
        repo = self.repo(datos["repo"]) if datos.get("repo") else None
        if datos.get("repo") and not repo:
            raise ErrorEncargo("No conozco ese repo.")
        if not repo and app and app.get("repo"):
            repo = self.repo(app["repo"])
        lineas: list[str] = []
        if aviso:
            nivel = {"critico": "problema", "aviso": "aviso", "info": "información"}.get(aviso["nivel"], aviso["nivel"])
            lineas.append(f"Timón muestra este {nivel}: {aviso['titulo']}")
            if aviso.get("detalle"):
                lineas.append(aviso["detalle"])
            if aviso.get("enlace"):
                lineas.append(f"Enlace: {aviso['enlace']}")
        if app:
            lineas.append(f"App: {app['nombre']} (id «{app['id']}» en Timón)")
            for clave, texto in (("url", "Dirección pública"), ("local", "Dirección local"), ("docker", "Proyecto de Compose")):
                if app.get(clave):
                    lineas.append(f"- {texto}: {app[clave]}")
            if app.get("contenedores"):
                lineas.append(f"- Contenedores: {', '.join(app['contenedores'])}")
            if app.get("unidades"):
                lineas.append(f"- Servicios systemd: {', '.join(app['unidades'])}")
        if repo:
            lineas.append(f"Repo: {repo['ruta']} (rama {repo.get('rama') or '?'})")
        return {"titulo": aviso["titulo"] if aviso else None, "texto": "\n".join(lineas) or None, "app": app["id"] if app else None,
                "aviso": aviso["id"] if aviso else None}

    def repo(self, nombre: str) -> dict[str, Any] | None:
        datos = (self.estado.instantanea().get("git") or {}).get("datos") or {}
        return next((r for r in datos.get("repos", []) if r["nombre"] == nombre), None)

    def contenedor(self, nombre: str) -> dict[str, Any] | None:
        datos = (self.estado.instantanea().get("docker") or {}).get("datos") or {}
        return next((c for c in datos.get("contenedores", []) if c["nombre"] == nombre), None)

    def fetch(self, nombre: str | None = None) -> dict[str, str | None]:
        """Trae de GitHub un repo, o todos los que tengan remoto. Devuelve el error de cada uno."""
        datos = (self.estado.instantanea().get("git") or {}).get("datos") or {}
        repos = [r for r in datos.get("repos", []) if (r["nombre"] == nombre if nombre else r.get("remoto"))]

        def uno(repo: dict[str, Any]) -> str | None:
            try:
                self.equipo.traer(Path(repo["ruta"]))
            except ErrorEquipo as error:
                return str(error)
            return None

        with ThreadPoolExecutor(max_workers=4) as hilos:
            errores = dict(zip([r["nombre"] for r in repos], hilos.map(uno, repos)))
        self.planificador.forzar("git")
        return errores

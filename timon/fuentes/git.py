"""Estado de los repositorios: cambios sin commitear, commits sin subir, ramas, stash…

Todas las órdenes van con GIT_OPTIONAL_LOCKS=0 para no tomar el índice: puede
haber otra persona (u otra sesión) trabajando en el mismo repo a la vez.
"""

from __future__ import annotations

import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from ..util import OrdenFallida, ejecutar
from . import Fuente

ENTORNO = {"GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "GIT_PAGER": "cat"}
SEP_CAMPO, SEP_REGISTRO = "\x1f", "\x1e"
FORMATO_COMMIT = SEP_CAMPO.join(["%H", "%h", "%ct", "%an", "%s"]) + SEP_REGISTRO
MAX_FICHEROS = 400
MAX_DIFF = 600_000
_GITHUB = re.compile(r"github\.com[:/]+([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")
_SHA = re.compile(r"^[0-9a-f]{7,40}$")


def git(ruta: Path, *argumentos: str, timeout: float = 20, comprobar: bool = True) -> str:
    return ejecutar(["git", "-C", str(ruta), *argumentos], entorno=ENTORNO, timeout=timeout, comprobar=comprobar)


def es_repo(ruta: Path) -> bool:
    return (ruta / ".git").exists()


def descubrir(proyectos: Path | None, extra: list[Path] | None = None) -> list[Path]:
    encontrados: list[Path] = []
    if proyectos and proyectos.is_dir():
        for hijo in sorted(proyectos.iterdir(), key=lambda p: p.name.lower()):
            if hijo.is_dir() and not hijo.name.startswith(".") and es_repo(hijo):
                encontrados.append(hijo)
    for ruta in extra or []:
        if ruta and es_repo(ruta) and ruta not in encontrados:
            encontrados.append(ruta)
    return encontrados


def slug_github(url: str | None) -> str | None:
    if not url:
        return None
    coincidencia = _GITHUB.search(url.strip())
    return f"{coincidencia.group(1)}/{coincidencia.group(2)}" if coincidencia else None


def _commits(texto: str) -> list[dict[str, Any]]:
    commits = []
    for registro in texto.split(SEP_REGISTRO):
        partes = registro.strip("\n").split(SEP_CAMPO)
        if len(partes) == 5:
            sha, corto, ts, autor, asunto = partes
            commits.append({"sha": sha, "corto": corto, "ts": int(ts), "autor": autor, "asunto": asunto})
    return commits


def analizar_estado(salida: str) -> dict[str, Any]:
    """Interpreta `git status --porcelain=v2 --branch --show-stash -z`."""
    rama: dict[str, Any] = {"oid": None, "nombre": None, "upstream": None, "delante": 0, "detras": 0}
    stash = 0
    ficheros: list[dict[str, Any]] = []
    trozos = salida.split("\0")
    i = 0
    while i < len(trozos):
        linea = trozos[i]
        i += 1
        if not linea:
            continue
        if linea.startswith("# "):
            clave, _, valor = linea[2:].partition(" ")
            if clave == "branch.oid":
                rama["oid"] = None if valor == "(initial)" else valor
            elif clave == "branch.head":
                rama["nombre"] = None if valor == "(detached)" else valor
            elif clave == "branch.upstream":
                rama["upstream"] = valor
            elif clave == "branch.ab":
                delante, detras = valor.split()
                rama["delante"], rama["detras"] = int(delante), abs(int(detras))
            elif clave == "stash":
                stash = int(valor)
            continue
        tipo = linea[0]
        if tipo == "1":
            partes = linea.split(" ", 8)
            ficheros.append(_fichero(partes[1], partes[8]))
        elif tipo == "2":
            partes = linea.split(" ", 9)
            fichero = _fichero(partes[1], partes[9])
            fichero["origen"] = trozos[i] if i < len(trozos) else None
            i += 1
            ficheros.append(fichero)
        elif tipo == "u":
            partes = linea.split(" ", 10)
            ficheros.append({"ruta": partes[10], "x": "U", "y": "U", "tipo": "conflicto",
                             "preparado": False, "sin_preparar": True})
        elif tipo == "?":
            ruta = linea[2:]
            ficheros.append({"ruta": ruta, "x": "?", "y": "?", "tipo": "nuevo",
                             "preparado": False, "sin_preparar": True, "carpeta": ruta.endswith("/")})
    return {"rama": rama, "stash": stash, "ficheros": ficheros}


def _fichero(xy: str, ruta: str) -> dict[str, Any]:
    x, y = xy[0], xy[1]
    letra = y if y != "." else x
    tipo = {"A": "añadido", "D": "borrado", "R": "renombrado", "C": "copiado", "T": "tipo"}.get(letra, "modificado")
    return {"ruta": ruta, "x": x, "y": y, "tipo": tipo, "preparado": x != ".", "sin_preparar": y != "."}


def _seguimiento(texto: str) -> tuple[int, int, bool]:
    """Interpreta «ahead 2, behind 1» o «gone»."""
    if texto.strip() == "gone":
        return 0, 0, True
    delante = re.search(r"ahead (\d+)", texto)
    detras = re.search(r"behind (\d+)", texto)
    return (int(delante.group(1)) if delante else 0, int(detras.group(1)) if detras else 0, False)


def estado_repo(ruta: Path) -> dict[str, Any]:
    nombre = ruta.name
    datos: dict[str, Any] = {"nombre": nombre, "ruta": str(ruta), "ts": time.time()}

    estado = analizar_estado(git(ruta, "status", "--porcelain=v2", "--branch", "--show-stash", "-z"))
    rama = estado["rama"]
    ficheros = estado["ficheros"]
    datos["rama"] = rama["nombre"]
    datos["oid"] = rama["oid"]
    datos["upstream"] = rama["upstream"]
    datos["stash"] = estado["stash"]

    # Antigüedad del cambio más viejo, por la fecha de modificación del fichero.
    mas_antiguo = None
    for fichero in ficheros[:MAX_FICHEROS]:
        try:
            mtime = os.lstat(ruta / fichero["ruta"].rstrip("/")).st_mtime
        except OSError:
            continue
        mas_antiguo = mtime if mas_antiguo is None else min(mas_antiguo, mtime)
    datos["cambios"] = {
        "total": len(ficheros),
        "preparados": sum(1 for f in ficheros if f["preparado"]),
        "sin_preparar": sum(1 for f in ficheros if f["sin_preparar"] and f["tipo"] != "nuevo"),
        "nuevos": sum(1 for f in ficheros if f["tipo"] == "nuevo"),
        "conflictos": sum(1 for f in ficheros if f["tipo"] == "conflicto"),
        "desde": mas_antiguo,
        "ficheros": ficheros[:MAX_FICHEROS],
    }

    gitdir = Path(git(ruta, "rev-parse", "--absolute-git-dir").strip())
    comun = Path(git(ruta, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())
    operacion = None
    for marca, texto in (
        ("MERGE_HEAD", "fusión a medias"),
        ("rebase-merge", "rebase a medias"),
        ("rebase-apply", "rebase a medias"),
        ("CHERRY_PICK_HEAD", "cherry-pick a medias"),
        ("REVERT_HEAD", "revert a medias"),
        ("BISECT_LOG", "bisect en curso"),
    ):
        if (gitdir / marca).exists():
            operacion = texto
            break
    datos["operacion"] = operacion
    try:
        datos["ultimo_fetch"] = (comun / "FETCH_HEAD").stat().st_mtime
    except OSError:
        datos["ultimo_fetch"] = None

    url = git(ruta, "remote", "get-url", "origin", comprobar=False).strip() or None
    datos["remoto"] = _sin_credenciales(url)
    datos["github"] = slug_github(url)

    # Ramas locales y remotas en una sola llamada.
    referencias = git(
        ruta,
        "for-each-ref",
        "--format=%(refname)%1f%(upstream:short)%1f%(upstream:track,nobracket)%1f"
        "%(committerdate:unix)%1f%(objectname:short)%1f%(contents:subject)",
        "refs/heads",
        "refs/remotes",
    )
    ramas: list[dict[str, Any]] = []
    remotas: dict[str, str] = {}
    for linea in referencias.splitlines():
        partes = linea.split(SEP_CAMPO)
        if len(partes) != 6:
            continue
        ref, upstream, seguimiento, ts, corto, asunto = partes
        if ref.startswith("refs/remotes/"):
            remotas[ref.removeprefix("refs/remotes/")] = corto
            continue
        delante, detras, desaparecida = _seguimiento(seguimiento)
        ramas.append({
            "nombre": ref.removeprefix("refs/heads/"),
            "upstream": upstream or None,
            "delante": delante,
            "detras": detras,
            "desaparecida": desaparecida,
            "ts": int(ts) if ts else None,
            "corto": corto,
            "asunto": asunto,
            "actual": ref.removeprefix("refs/heads/") == rama["nombre"],
        })
    ramas.sort(key=lambda r: (not r["actual"], -(r["ts"] or 0)))
    datos["ramas"] = ramas

    principal = git(ruta, "symbolic-ref", "--short", "refs/remotes/origin/HEAD", comprobar=False).strip()
    principal = principal.removeprefix("origin/") if principal else None
    if not principal:
        principal = next((r for r in ("main", "master") if f"origin/{r}" in remotas
                          or any(b["nombre"] == r for b in ramas)), None)
    datos["principal"] = principal
    datos["remotas"] = {n: oid for n, oid in remotas.items() if n in (f"origin/{principal}", "origin/develop")}

    # Delante/detrás de la rama actual, aunque no tenga upstream configurado.
    delante, detras = rama["delante"], rama["detras"]
    referencia_remota = rama["upstream"]
    if not referencia_remota and rama["nombre"] and f"origin/{rama['nombre']}" in remotas:
        referencia_remota = f"origin/{rama['nombre']}"
        cuenta = git(ruta, "rev-list", "--left-right", "--count", f"{referencia_remota}...HEAD").split()
        detras, delante = int(cuenta[0]), int(cuenta[1])
    datos["delante"], datos["detras"] = delante, detras
    datos["sin_subir"] = bool(url) and bool(rama["oid"]) and not referencia_remota
    datos["sin_remoto"] = not url

    datos["commits_sin_subir"] = (
        _commits(git(ruta, "log", f"--format={FORMATO_COMMIT}", "-n", "30", f"{referencia_remota}..HEAD"))
        if referencia_remota and delante
        else []
    )
    datos["commits_por_bajar"] = (
        _commits(git(ruta, "log", f"--format={FORMATO_COMMIT}", "-n", "15", f"HEAD..{referencia_remota}"))
        if referencia_remota and detras
        else []
    )
    datos["recientes"] = _commits(git(ruta, "log", f"--format={FORMATO_COMMIT}", "-n", "12", comprobar=False)) if rama["oid"] else []

    # Git Flow: lo que hay en develop y todavía no está en la rama principal.
    datos["sin_publicar"] = 0
    if principal and principal != "develop" and "origin/develop" in remotas and f"origin/{principal}" in remotas:
        datos["sin_publicar"] = int(
            git(ruta, "rev-list", "--count", "--no-merges", f"origin/{principal}..origin/develop").strip() or 0
        )

    worktrees = []
    bloque: dict[str, Any] = {}
    for linea in git(ruta, "worktree", "list", "--porcelain").splitlines() + [""]:
        if not linea:
            if bloque:
                worktrees.append(bloque)
            bloque = {}
            continue
        clave, _, valor = linea.partition(" ")
        if clave == "worktree":
            bloque["ruta"] = valor
        elif clave == "branch":
            bloque["rama"] = valor.removeprefix("refs/heads/")
        elif clave in ("prunable", "locked", "detached"):
            bloque[clave] = True
    datos["worktrees"] = [{**w, "ts": _ultimo_uso(Path(w["ruta"]))} for w in worktrees if w.get("ruta") not in (None, str(ruta))]
    return datos


def _ultimo_uso(worktree: Path) -> float | None:
    """Cuándo se usó git por última vez en un worktree; None si su carpeta ya no está."""
    try:
        interna = worktree / (worktree / ".git").read_text().removeprefix("gitdir:").strip()
        return max(f.stat().st_mtime for f in (interna / n for n in ("HEAD", "index", "logs/HEAD")) if f.exists())
    except (OSError, ValueError):
        return None


def _sin_credenciales(url: str | None) -> str | None:
    """Quita usuario y token de una URL https://usuario:token@host/…"""
    if not url:
        return None
    return re.sub(r"(https?://)[^/@]+@", r"\1", url)


def fetch(ruta: Path) -> str:
    return git(ruta, "fetch", "--all", "--prune", "--quiet", timeout=120)


def diferencias(ruta: Path, fichero: str, preparado: bool) -> str:
    argumentos = ["diff", "--no-color", "--no-ext-diff", "--find-renames"]
    if preparado:
        argumentos.append("--cached")
    texto = git(ruta, *argumentos, "--", fichero, timeout=30)
    return texto[:MAX_DIFF]


def contenido_nuevo(ruta: Path, fichero: str, limite: int = 200_000) -> dict[str, Any]:
    """Un fichero sin seguimiento, presentado como diff de todo añadido."""
    destino = (ruta / fichero).resolve()
    if not destino.is_relative_to(ruta.resolve()):
        raise ValueError("ruta fuera del repositorio")
    if destino.is_dir():
        dentro = git(ruta, "ls-files", "--others", "--exclude-standard", "--", fichero).splitlines()
        return {"tipo": "carpeta", "ficheros": dentro[:300], "total": len(dentro)}
    datos = destino.read_bytes()[: limite + 1]
    if b"\0" in datos[:8000]:
        return {"tipo": "binario", "bytes": destino.stat().st_size}
    texto = datos[:limite].decode("utf-8", "replace")
    lineas = texto.splitlines()
    cabecera = f"--- /dev/null\n+++ b/{fichero}\n@@ -0,0 +1,{len(lineas)} @@\n"
    return {"tipo": "texto", "diff": cabecera + "".join(f"+{l}\n" for l in lineas), "recortado": len(datos) > limite}


def commit(ruta: Path, sha: str) -> dict[str, Any]:
    if not _SHA.match(sha):
        raise ValueError("identificador de commit no válido")
    cabecera = git(ruta, "show", "-s", f"--format=%H{SEP_CAMPO}%an{SEP_CAMPO}%ct{SEP_CAMPO}%B", sha)
    sha_completo, autor, ts, mensaje = cabecera.split(SEP_CAMPO, 3)
    parche = git(ruta, "show", "--no-color", "--no-ext-diff", "--format=", "--stat", "--patch", sha, timeout=30)
    return {"sha": sha_completo, "autor": autor, "ts": int(ts), "mensaje": mensaje.strip(), "diff": parche[:MAX_DIFF]}


def contiene(ruta: Path, sha: str) -> bool:
    if not _SHA.match(sha or ""):
        return False
    return git(ruta, "cat-file", "-t", sha, comprobar=False).strip() == "commit"


def commits_entre(ruta: Path, desde: str, hasta: str) -> int:
    return int(git(ruta, "rev-list", "--count", f"{desde}..{hasta}").strip() or 0)


class FuenteGit(Fuente):
    nombre = "git"
    intervalo = 45.0

    def __init__(self, proyectos: Path | None, extra: list[Path] | None = None, fetch_minutos: int = 30) -> None:
        self.proyectos = proyectos
        self.extra = extra or []
        self.fetch_minutos = fetch_minutos
        self._ultimo_fetch = 0.0

    def rutas(self) -> list[Path]:
        return descubrir(self.proyectos, self.extra)

    def recoger(self) -> dict[str, Any]:
        rutas = self.rutas()
        if self.fetch_minutos and time.time() - self._ultimo_fetch > self.fetch_minutos * 60:
            self._ultimo_fetch = time.time()
            self.fetch_todos(rutas)
        with ThreadPoolExecutor(max_workers=4) as hilos:
            resultados = list(hilos.map(self._uno, rutas))
        return {"repos": resultados}

    def fetch_todos(self, rutas: list[Path] | None = None) -> dict[str, str | None]:
        errores: dict[str, str | None] = {}
        con_remoto = [r for r in (rutas or self.rutas())
                      if git(r, "remote", comprobar=False).strip()]

        def uno(ruta: Path) -> None:
            try:
                fetch(ruta)
                errores[ruta.name] = None
            except OrdenFallida as error:
                errores[ruta.name] = str(error)

        with ThreadPoolExecutor(max_workers=4) as hilos:
            list(hilos.map(uno, con_remoto))
        return errores

    @staticmethod
    def _uno(ruta: Path) -> dict[str, Any]:
        try:
            return estado_repo(ruta)
        except OrdenFallida as error:
            return {"nombre": ruta.name, "ruta": str(ruta), "error": str(error), "ts": time.time()}

"""GitHub mediante la orden gh: PR abiertos, estado del CI y notificaciones.

Una sola consulta GraphQL para todos los repos, cada 10 minutos. Usa la sesión
que ya tenga gh (gh auth login), así que Timón no guarda ningún token.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from ..util import OrdenFallida, ejecutar
from . import Fuente

_SLUG = re.compile(r"^[\w.-]+/[\w.-]+$")

_COMMIT = """
... on Commit {
  oid committedDate
  statusCheckRollup {
    state
    contexts(first: 40) {
      nodes {
        __typename
        ... on CheckRun { name conclusion status detailsUrl }
        ... on StatusContext { context state targetUrl }
      }
    }
  }
}
"""

_REPO = """
%(alias)s: repository(owner: %(dueno)s, name: %(nombre)s) {
  nameWithOwner url isPrivate isArchived pushedAt
  defaultBranchRef { name target { %(commit)s } }
  develop: ref(qualifiedName: "refs/heads/develop") { target { %(commit)s } }
  pullRequests(states: OPEN, first: 40, orderBy: {field: CREATED_AT, direction: DESC}) {
    totalCount
    nodes {
      number title url createdAt isDraft headRefName baseRefName reviewDecision mergeable
      author { login }
      commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }
    }
  }
  issues(states: OPEN) { totalCount }
}
"""


def _gh(*argumentos: str, timeout: float = 40) -> str:
    return ejecutar(["gh", *argumentos], timeout=timeout, entorno={"GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"})


def _ci(objetivo: dict[str, Any] | None) -> dict[str, Any] | None:
    if not objetivo:
        return None
    rollup = objetivo.get("statusCheckRollup") or {}
    fallos, en_curso = [], 0
    for nodo in ((rollup.get("contexts") or {}).get("nodes") or []):
        if nodo.get("__typename") == "CheckRun":
            if nodo.get("status") != "COMPLETED":
                en_curso += 1
            elif nodo.get("conclusion") in ("FAILURE", "TIMED_OUT", "CANCELLED", "STARTUP_FAILURE", "ACTION_REQUIRED"):
                fallos.append({"nombre": nodo.get("name"), "url": nodo.get("detailsUrl")})
        elif nodo.get("state") in ("FAILURE", "ERROR"):
            fallos.append({"nombre": nodo.get("context"), "url": nodo.get("targetUrl")})
    estado = (rollup.get("state") or "").lower() or None
    return {
        "estado": {"success": "ok", "failure": "fallo", "error": "fallo", "pending": "en_curso",
                   "expected": "en_curso"}.get(estado or "", None),
        "sha": objetivo.get("oid"),
        "fecha": objetivo.get("committedDate"),
        "fallos": fallos,
        "en_curso": en_curso,
    }


def _url_web(url_api: str | None) -> str | None:
    if not url_api:
        return None
    url = url_api.replace("https://api.github.com/repos/", "https://github.com/")
    return url.replace("/pulls/", "/pull/").replace("/commits/", "/commit/")


def consulta(slugs: list[str]) -> str:
    bloques = []
    for i, slug in enumerate(slugs):
        dueno, nombre = slug.split("/", 1)
        bloques.append(_REPO % {"alias": f"r{i}", "dueno": json.dumps(dueno), "nombre": json.dumps(nombre),
                                "commit": _COMMIT})
    return "query {\n" + "\n".join(bloques) + "\n}"


def interpretar(slugs: list[str], datos: dict[str, Any]) -> list[dict[str, Any]]:
    repos = []
    for i, slug in enumerate(slugs):
        repo = (datos.get("data") or {}).get(f"r{i}")
        if not repo:
            repos.append({"slug": slug, "error": "no existe o no hay acceso"})
            continue
        principal = repo.get("defaultBranchRef") or {}
        prs = []
        for pr in (repo.get("pullRequests") or {}).get("nodes") or []:
            commit = ((pr.get("commits") or {}).get("nodes") or [{}])[0].get("commit") or {}
            estado_ci = ((commit.get("statusCheckRollup") or {}).get("state") or "").lower()
            autor = (pr.get("author") or {}).get("login") or "?"
            prs.append({
                "numero": pr["number"],
                "titulo": pr["title"],
                "url": pr["url"],
                "creado": pr["createdAt"],
                "borrador": pr["isDraft"],
                "rama": pr["headRefName"],
                "base": pr["baseRefName"],
                "autor": autor,
                "dependabot": autor.startswith("dependabot") or autor == "app/dependabot",
                "revision": pr.get("reviewDecision"),
                "conflictos": pr.get("mergeable") == "CONFLICTING",
                "ci": {"success": "ok", "failure": "fallo", "error": "fallo", "pending": "en_curso"}.get(estado_ci),
            })
        repos.append({
            "slug": repo["nameWithOwner"],
            "url": repo["url"],
            "privado": repo["isPrivate"],
            "archivado": repo["isArchived"],
            "subido": repo.get("pushedAt"),
            "principal": principal.get("name"),
            "ci_principal": _ci(principal.get("target")),
            "ci_develop": _ci((repo.get("develop") or {}).get("target")) if principal.get("name") != "develop" else None,
            "prs": prs,
            "issues": (repo.get("issues") or {}).get("totalCount", 0),
        })
    return repos


class FuenteGitHub(Fuente):
    nombre = "github"
    intervalo = 600.0
    retraso_inicial = 6.0

    def __init__(self, slugs: Callable[[], list[str]]) -> None:
        self.slugs = slugs

    def recoger(self) -> dict[str, Any]:
        slugs = sorted({s for s in self.slugs() if _SLUG.match(s)})
        try:
            usuario = _gh("api", "user", "--jq", ".login", timeout=20).strip()
        except OrdenFallida as error:
            raise OrdenFallida(f"gh sin sesión: {error}") from error
        repos = []
        # Por tandas, para que una consulta enorme no choque con los límites de GitHub.
        for inicio in range(0, len(slugs), 12):
            tanda = slugs[inicio : inicio + 12]
            salida = _gh("api", "graphql", "-f", f"query={consulta(tanda)}", timeout=60)
            repos.extend(interpretar(tanda, json.loads(salida)))
        notificaciones = []
        try:
            for n in json.loads(_gh("api", "notifications?per_page=50", timeout=20) or "[]"):
                asunto = n.get("subject") or {}
                notificaciones.append({
                    "id": n.get("id"),
                    "repo": (n.get("repository") or {}).get("full_name"),
                    "titulo": asunto.get("title"),
                    "tipo": asunto.get("type"),
                    "motivo": n.get("reason"),
                    "fecha": n.get("updated_at"),
                    "url": _url_web(asunto.get("url")) or (n.get("repository") or {}).get("html_url"),
                })
        except (OrdenFallida, ValueError):
            pass
        return {"usuario": usuario, "repos": repos, "notificaciones": notificaciones}

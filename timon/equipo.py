"""Lo que Timón hace en el equipo cuando alguien lo pide: leer registros, reiniciar, enseñar cambios, traer de GitHub.

Es el único camino de la web hacia Docker, systemd, git y la puerta de las webs. La demo pone en su lugar
`demo.EquipoDemo`, que se lo inventa todo: ninguno de sus botones toca nada de verdad.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .fuentes import git, systemd
from .fuentes.docker import ClienteDocker, ErrorDocker
from .fuentes.puerta import Puerta
from .util import OrdenFallida


class ErrorEquipo(RuntimeError):
    """Docker, systemd, git o la puerta no han podido. El mensaje se enseña tal cual."""


@contextmanager
def _explicando() -> Iterator[None]:
    try:
        yield
    except (ErrorDocker, OrdenFallida, OSError, ValueError) as error:
        raise ErrorEquipo(str(error)) from error


class Equipo:
    def __init__(self, docker: ClienteDocker, puerta: Puerta | None = None) -> None:
        self.docker = docker
        self.puerta = puerta

    def registros_contenedor(self, nombre: str, lineas: int) -> list[dict[str, Any]]:
        with _explicando():
            return self.docker.registros(nombre, lineas)

    def registros_unidad(self, nombre: str, usuario: bool, lineas: int) -> list[dict[str, Any]]:
        with _explicando():
            return systemd.registro(nombre, usuario, lineas)

    def accion_contenedor(self, nombre: str, accion: str) -> None:
        with _explicando():
            self.docker.accion(nombre, accion)

    def accion_unidad(self, nombre: str, accion: str) -> None:
        with _explicando():
            systemd.accion(nombre, accion, usuario=True)

    def cambios(self, repo: Path, fichero: dict[str, Any], preparado: bool) -> dict[str, Any]:
        """Lo que ha cambiado en un fichero; si es nuevo, entero."""
        with _explicando():
            if fichero["tipo"] == "nuevo":
                return git.contenido_nuevo(repo, fichero["ruta"])
            return {"tipo": "diff", "diff": git.diferencias(repo, fichero["ruta"], preparado)}

    def commit(self, repo: Path, sha: str) -> dict[str, Any]:
        with _explicando():
            return git.commit(repo, sha)

    def traer(self, repo: Path) -> None:
        with _explicando():
            git.fetch(repo)

    # ---------------------------------------------------- la puerta de las webs
    def _puerta(self) -> Puerta:
        if not self.puerta:
            raise ErrorEquipo("Las webs no pasan por ninguna puerta: falta «rompeolas» en timon.toml.")
        return self.puerta

    def leer_puerta(self) -> dict[str, Any]:
        with _explicando():
            return self._puerta().estado()

    def mandar_puerta(self, orden: str, args: list[str]) -> str:
        with _explicando():
            return self._puerta().orden(orden, args)

    def equipo_nuevo(self, nombre: str) -> str:
        with _explicando():
            return self._puerta().equipo_nuevo(nombre)

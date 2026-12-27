"""Datos de mentira que usan varias pruebas."""

from __future__ import annotations

import time


def contenedor(nombre: str, proyecto: str | None, **extra: object) -> dict:
    base = {"id": "c1", "nombre": nombre, "proyecto": proyecto, "servicio": "app", "una_vez": False, "perdido": False,
            "estado": "running", "salud": None, "codigo_salida": 0, "oom": False, "terminado": None,
            "iniciado": time.time() - 9999, "reinicios": 0, "politica": "unless-stopped",
            "carpeta": f"/proyectos/{proyecto}/deploy" if proyecto else None, "ficheros_compose": [],
            "puertos": [{"ip": "127.0.0.1", "publico": 8010, "privado": 8000, "protocolo": "tcp"}], "revision": None,
            "imagen_id": "aaa", "imagen": "img", "watchtower": False}
    base.update(extra)
    return base


def unidad(nombre: str, **extra: object) -> dict:
    base = {"nombre": nombre, "usuario": True, "descripcion": "", "cargada": True, "activo": "active", "resultado": "success",
            "habilitada": "enabled", "tipo": "simple", "desde": time.time() - 9999, "codigo": 0, "fichero": None,
            "carpeta": None, "programada": None}
    base.update(extra)
    return base

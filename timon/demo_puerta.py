"""Una puerta de las webs inventada, para la demo: recuerda lo que se le manda y no toca nada."""

from __future__ import annotations

import math
import random
import secrets
import time
from typing import Any

HORA = 3600
DIA = 86400
WEBS = {"biblioteca": "Biblioteca", "cuentas": "Cuentas", "fotos": "Fotos", "musica": "Música", "recetas": "Recetas", "tienda": "Tienda", "docs": "Manual", "timon": "Timón"}
SIN_PUERTA = ("docs", "timon")
SIN_SESIONES = ("docs",)
_VETOS = (  # dirección, país, web, motivo, hace cuánto, cuánto dura y lo que ha seguido llamando
    ("203.0.113.84", "NL", "tienda", "buscaba puertas que aquí no hay", 0.7 * HORA, DIA, 212),
    ("2001:db8:4c1:9::/64", "US", "fotos", "usaba una herramienta de ataque", 3.2 * HORA, DIA, 41),
    ("198.51.100.23", "RU", "tienda", "fallaba una y otra vez al entrar", 14.1 * HORA, 7 * DIA, 1893),
    ("198.51.100.61", "BR", "tienda", "fallaba una y otra vez al entrar", 14.2 * HORA, 7 * DIA, 655),
    ("192.0.2.140", "ES", "recetas", "hacía demasiadas peticiones", 20 * HORA, DIA, 12),
)
_EJERCICIOS = (  # del simulacro de ataque: qué se hace, cómo acaba y cuánto tarda
    ("Busca ficheros con claves", "bloqueado a la primera en todas las webs", 0.4),
    ("Cambia de dirección", "bloqueada toda la red desde la que llama", 1.1),
    ("Prueba contraseñas", "bloqueado al octavo fallo, y quien ya estaba dentro sigue dentro", 6.2),
    ("Mete un minero en una app", "congelada en 3 s, con las pruebas guardadas", 4.8),
    ("Abre un fichero de claves falsas", "avisado en 2 s", 2.4),
    ("Prueba contraseñas desde muchos sitios", "modo ataque puesto en 9 s, sin tocar nada", 11.0),
    ("Manda una avalancha de peticiones", "paradas 4.210 de 4.500, y tus equipos han seguido entrando", 14.5),
    ("Obliga a cerrar todo", "todo cerrado en 8 s y abierto otra vez después", 21.0),
)


def por_donde_va(lanzado: float, cuantos: int) -> int:
    """Los ejercicios que lleva hechos un simulacro lanzado en la demo: uno cada segundo y medio."""
    return max(0, min(cuantos, int((time.time() - lanzado) / 1.5)))


def ejercicios(cuales: tuple[tuple[str, str, float], ...]) -> list[dict[str, Any]]:
    return [{"nombre": nombre, "bien": True, "texto": texto, "segundos": segundos} for nombre, texto, segundos in cuales]


class PuertaDemo:
    def __init__(self) -> None:
        ahora = time.time()
        self.vetos = [{"red": d, "direccion": d, "desde": ahora - hace, "hasta": ahora - hace + dura, "motivo": motivo, "web": web, "pais": pais,
                       "a_mano": False, "golpes": golpes, "veces": 1 + (dura > DIA)} for d, pais, web, motivo, hace, dura, golpes in _VETOS]
        self.ataques: dict[str, dict[str, Any]] = {}
        self.cortadas: set[str] = set()
        self.congeladas: set[str] = set()
        self.emergencia: dict[str, Any] | None = None
        self.simulacro = ahora - 4 * DIA - 5 * HORA  # cuándo se lanzó el último
        self.revision = {"momento": ahora - 4 * DIA - 3 * HORA, "dura": 214, "sin_mirar": [], "imagenes": [
            {"imagen": "postgres:17-alpine", "contenedores": ["fotos-db-1", "tienda-db-1"], "criticos": 0, "altos": 3, "desde": ahora - 11 * DIA,
             "peores": [{"id": "CVE-2099-0142", "paquete": "openssl", "tiene": "3.5.1", "arreglo": "3.5.4", "critico": False, "desde": ahora - 11 * DIA}]},
            *({"imagen": f"ghcr.io/ejemplo/{web}:latest", "contenedores": [f"{web}-app-1"], "criticos": 0, "altos": 0, "desde": 0, "peores": []}
              for web in WEBS if web not in SIN_PUERTA)]}
        self.equipos = [{"id": "Zk3uV9aQ", "nombre": "Chrome en Android", "desde": ahora - 20 * DIA, "visto": ahora - 2 * HORA},
                        {"id": "p0Wm_7dL", "nombre": "Safari en un iPhone", "desde": ahora - 9 * DIA, "visto": ahora - 31 * HORA}]
        self.sucesos: list[dict[str, Any]] = []
        for hace, gravedad, clase, web, texto in (
                (31 * HORA, "apunte", "equipo", "", "Equipo nuevo: Safari en un iPhone"),
                (14.3 * HORA, "aviso", "ataque", "tienda", "Modo ataque en Tienda: alguien prueba contraseñas desde muchos sitios"),
                (13.8 * HORA, "apunte", "calma", "tienda", "Fin del modo ataque en Tienda"),
                (6 * HORA, "aviso", "puerto", "", "Un programa ha abierto el puerto 5173 a toda la red de casa")):
            self._suceso(gravedad, clase, web, texto, ahora - hace)

    def _suceso(self, gravedad: str, clase: str, web: str, texto: str, momento: float = 0, quien: str = "") -> None:
        self.sucesos.insert(0, {"id": len(self.sucesos) + 1, "momento": momento or time.time(), "gravedad": gravedad, "clase": clase, "web": web,
                                "direccion": "", "texto": texto, "quien": quien})

    @staticmethod
    def _horas(ahora: float) -> list[dict[str, Any]]:
        """Dos días corrientes, con un ataque a la tienda hace catorce horas."""
        ultima, horas = int(ahora // HORA) * HORA, []
        for i in range(47, -1, -1):
            hora = ultima - i * HORA
            for n, web in enumerate(w for w in WEBS if w not in SIN_PUERTA):
                azar = random.Random(f"{web}{hora}")
                gente = max(0.0, math.sin(((hora / HORA + 1) % 24 - 7) / 17 * math.pi))
                ataque = i in (13, 14) and web == "tienda"
                horas.append({"hora": hora, "web": web, "pasan": int((6 - n) * 9 * gente * azar.uniform(0.6, 1.3)), "conocidos": int(40 * gente * azar.random()),
                              "paradas": (2380, 640)[14 - i] if ataque else int(azar.paretovariate(1.4) * 1.5) - 1, "fallos": 190 if ataque else azar.choice((0, 0, 0, 0, 1))})
        return horas

    def estado(self) -> dict[str, Any]:
        ahora = time.time()
        horas = self._horas(ahora)
        dia = {web: {c: sum(h[c] for h in horas if h["web"] == web and h["hora"] > ahora - DIA) for c in ("pasan", "conocidos", "paradas", "fallos")} for web in WEBS}
        return {
            "version": "1.0.0", "momento": ahora, "dominio": "ejemplo.com", "vivos": {"vigia": True, "dentro": True},
            "latidos": {"vigia": ahora - 3, "dentro": ahora - 9}, "cortafuegos": True, "emergencia": self.emergencia, "parado": [],
            "todas": {"ataque": self.ataques.get("todas"), "cortadas": "todas" in self.cortadas},
            "webs": [{"id": web, "nombre": nombre, "dominio": f"{web}.ejemplo.com", "politica": "conocidos" if web == "cuentas" else "abierta", "mando": web == "timon",
                      "tras_la_puerta": web not in SIN_PUERTA, "expulsa": web not in SIN_SESIONES, "cortada": web in self.cortadas, "congelada": web in self.congeladas,
                      "ataque": self.ataques.get(web), "dia": dia[web]} for web, nombre in WEBS.items()],
            "horas": horas, "vetos_total": len(self.vetos), "vetos": list(self.vetos), "sucesos": list(self.sucesos), "equipos": list(self.equipos),
            "simulacro": {"momento": ahora - 5 * HORA, "falla": ""}, "maniobras": self._maniobras(), "revision": self.revision,
        }

    def _maniobras(self) -> dict[str, Any]:
        hechos = _EJERCICIOS[:por_donde_va(self.simulacro, len(_EJERCICIOS))]
        return {"momento": self.simulacro, "en_marcha": len(hechos) < len(_EJERCICIOS), "total": len(_EJERCICIOS), "ejercicios": ejercicios(hechos),
                "dura": round(sum(segundos for *_, segundos in hechos))}

    def orden(self, orden: str, args: list[str]) -> str:
        ahora = time.time()
        cual, opciones = args[0] if args else "", dict(a[2:].split("=", 1) for a in args if a.startswith("--"))
        donde = "todas las webs" if cual == "todas" else WEBS.get(cual, cual)
        if orden == "vetar":
            self.vetos.insert(0, {"red": cual, "direccion": cual, "desde": ahora, "hasta": ahora + int(opciones["dias"]) * DIA, "motivo": "a mano", "web": "",
                                  "pais": "", "a_mano": True, "golpes": 0, "veces": 1})
        elif orden == "perdonar":
            self.vetos = [v for v in self.vetos if v["direccion"] != cual]
        elif orden == "ataque":
            self.ataques[cual] = {"desde": ahora, "hasta": ahora + int(opciones["minutos"]) * 60, "motivo": "puesto a mano", "a_mano": True}
        elif orden == "calma":
            self.ataques = {} if cual == "todas" else {w: a for w, a in self.ataques.items() if w != cual}
        elif orden in ("cortar", "congelar"):
            (self.cortadas if orden == "cortar" else self.congeladas).add(cual)
        elif orden in ("abrir", "descongelar"):
            (self.cortadas if orden == "abrir" else self.congeladas).discard(cual)
        elif orden == "olvidar":
            self.equipos = [e for e in self.equipos if e["id"] != cual]
        elif orden == "emergencia":
            self.cortadas.add("todas")
            self.emergencia = {"desde": ahora, "motivo": opciones["motivo"], "parado": [], "pruebas": "/srv/pruebas/hoy", "fallos": []}
        elif orden == "fin":
            self.cortadas, self.emergencia = set(), None
        self._suceso("apunte", orden, cual if cual in WEBS else "", {
            "vetar": f"Vetada a mano: {cual}", "perdonar": f"Perdonada: {cual}", "ataque": f"Modo ataque en {donde}: puesto a mano",
            "calma": f"Fin del modo ataque en {donde}, a mano", "cortar": f"Cerrada: {donde}", "abrir": f"Abierta otra vez: {donde}",
            "expulsar": f"Cerradas todas las sesiones de {donde}", "congelar": f"Congelada: {donde}", "descongelar": f"En marcha otra vez: {donde}",
            "olvidar": "Olvidado un equipo", "pruebas": "Pruebas guardadas en /srv/pruebas/hoy", "emergencia": "Emergencia: a mano",
            "fin": "Fin de la emergencia: todo abierto otra vez"}[orden], quien="timon")
        return ""

    def equipo_nuevo(self, nombre: str) -> str:
        llave = secrets.token_urlsafe(32)
        self.equipos.insert(0, {"id": llave[:8], "nombre": nombre, "desde": time.time(), "visto": time.time()})
        return f"__Secure-puerta={llave}; Domain=ejemplo.com; Path=/; Max-Age=34560000; Secure; HttpOnly; SameSite=Lax"

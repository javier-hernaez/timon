"""Hace de Claude Code en la demo: escribe una conversación inventada, al ritmo de una de verdad.

Recibe las mismas opciones que `claude -p` y no ejecuta nada.
"""

import json
import sys
import time

SESION = "00000000-0000-4000-8000-000000000001"


def decir(datos: dict, espera: float = 0.8) -> None:
    print(json.dumps(datos), flush=True)
    time.sleep(espera)


def contar(texto: str) -> None:
    decir({"type": "assistant", "message": {"content": [{"type": "text", "text": texto}]}})


def usar(ident: str, herramienta: str, entrada: dict, fallo: str | None = None) -> None:
    decir({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": ident, "name": herramienta, "input": entrada}]}})
    decir({"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": ident, "is_error": fallo is not None, "content": fallo or "ok"}]}}, 0.4)


def terminar(texto: str, pasos: int) -> None:
    contar(texto)
    decir({"type": "result", "subtype": "success", "is_error": False, "result": texto, "session_id": SESION,
           "total_cost_usd": 0, "num_turns": pasos, "permission_denials": []}, 0)


def main() -> None:
    mirar = "plan" in sys.argv
    decir({"type": "system", "subtype": "init", "session_id": SESION}, 0.3)
    if "--resume" in sys.argv:
        contar("Lo compruebo otra vez.")
        usar("s1", "Bash", {"command": "curl -sI https://docs.ejemplo.com/", "description": "Pide la portada del manual"})
        terminar("Sigue bien: responde `200` en 38 ms.", 2)
        return
    contar("Empiezo por ver qué contesta el manual y qué dice su proxy.")
    usar("p1", "Bash", {"command": "curl -sI https://docs.ejemplo.com/", "description": "Pide la portada del manual"})
    usar("p2", "Bash", {"command": "journalctl -u proxy --since '20 min ago'", "description": "Lee los registros del proxy"},
         fallo="No journal files were opened due to insufficient permissions.")
    usar("p3", "Read", {"file_path": "/srv/docs/proxy.conf"})
    contar("El `502` viene de aquí: el proxy busca la web en el puerto 8121 y desde el último despliegue escucha en el 8120.")
    if not mirar:
        usar("p4", "Edit", {"file_path": "/srv/docs/proxy.conf"})
        usar("p5", "Bash", {"command": "docker compose restart proxy && curl -sI https://docs.ejemplo.com/", "description": "Reinicia el proxy y vuelve a probar"})
    terminar(
        "El proxy apunta al puerto equivocado.\n\nPara arreglarlo:\n\n1. Cambia `8121` por `8120` en `/srv/docs/proxy.conf`.\n2. Reinicia el proxy."
        if mirar else
        "**Arreglado: el manual vuelve a responder.**\n\n- El proxy buscaba la web en el puerto 8121 y escucha en el 8120.\n"
        "- He corregido `/srv/docs/proxy.conf` y reiniciado el proxy.\n\nQueda pendiente poner el puerto en una variable, para que no vuelva a pasar.", 6)


if __name__ == "__main__":
    main()

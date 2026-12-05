#!/bin/sh
# Instala Timón como servicio systemd de usuario: arranca solo y se reinicia si
# se cae. Se puede volver a ejecutar para actualizar la unidad.
set -eu

repo=$(cd "$(dirname "$0")/.." && pwd)
python=$(command -v python3 || true)
if [ -z "$python" ] || ! "$python" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    echo "Hace falta Python 3.11 o posterior (python3)." >&2
    exit 1
fi

unidad="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/timon.service"
mkdir -p "$(dirname "$unidad")"
cat > "$unidad" <<UNIDAD
[Unit]
Description=Timón: panel de mando de apps, código y servidor
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=$repo
ExecStart=$python -m timon
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1
# Endurecimiento que admite un servicio de usuario sin romper Docker, git ni los
# encargos a Claude (que heredan estas restricciones).
NoNewPrivileges=yes
UMask=0077
LockPersonality=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes

[Install]
WantedBy=default.target
UNIDAD

systemctl --user daemon-reload
systemctl --user enable timon.service >/dev/null
systemctl --user restart timon.service

echo "Timón instalado y en marcha."
(cd "$repo" && "$python" -m timon rutas)
echo "Panel:   http://127.0.0.1:8040/   (registro: journalctl --user -u timon -f)"
if [ ! -f "${XDG_DATA_HOME:-$HOME/.local/share}/timon/clave" ]; then
    echo "Falta la clave: python3 -m timon clave (o créala desde la web abierta en este equipo)."
fi
if [ ! -f "${XDG_DATA_HOME:-$HOME/.local/share}/timon/clave-claude" ]; then
    echo "Para encargar trabajos a Claude desde la web: python3 -m timon clave-claude --generar"
fi
if ! loginctl show-user "$(id -un)" -p Linger 2>/dev/null | grep -q '=yes'; then
    echo "Para que arranque sin iniciar sesión: sudo loginctl enable-linger $(id -un)"
fi

#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ ! -x .venv/bin/python ]]; then
    echo "Set up .venv first using the instructions in README.md." >&2
    exit 1
fi

port=${1:-8000}
if (( $# > 1 )) || [[ ! $port =~ ^[1-9][0-9]{0,4}$ ]] || (( port > 65535 )); then
    echo "Usage: ./run-lan.sh [port]" >&2
    exit 1
fi

host=$(.venv/bin/python - <<'PY'
import ipaddress
import os
import socket

host = os.getenv("LAN_IP")
if not host:
    # Ask the OS which local address it would use. No datagram is sent.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 9))
            host = sock.getsockname()[0]
    except OSError as exc:
        raise SystemExit(f"Cannot detect the LAN address ({exc}). Set LAN_IP manually.")

try:
    address = ipaddress.IPv4Address(host)
except ValueError:
    raise SystemExit("LAN_IP must be an IPv4 address.")
if not any(address in ipaddress.ip_network(net) for net in
           ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
    raise SystemExit("Set LAN_IP to a private IPv4 address on this computer.")
print(address)
PY
)

export TOTE_HOSTS="$host" TOTE_LAN=1
printf 'Open http://%s:%s/ on the same Wi-Fi. Press Ctrl+C to stop.\n' "$host" "$port"
# Serve local static assets while keeping Django debug pages disabled.
exec .venv/bin/python manage.py runserver "$host:$port" --insecure --noreload

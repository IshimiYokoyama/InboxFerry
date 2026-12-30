#!/usr/bin/env bash
# Local installer. All code comes from this checkout.
set -euo pipefail
umask 022
cd -- "$(dirname -- "$0")"
if (( EUID != 0 )); then
    echo "Run sudo bash install.sh [route-name]" >&2
    exit 1
fi
if [[ ! -d /run/systemd/system ]]; then
    echo "A running systemd system is required." >&2
    exit 1
fi
for tool in systemctl systemd-creds install /usr/bin/python3; do
    command -v "$tool" >/dev/null || { echo "Required tool missing: $tool" >&2; exit 1; }
done
if (( $(systemctl --version | awk 'NR==1 {print $2}') < 250 )); then
    echo "systemd 250 or newer is required." >&2
    exit 1
fi
/usr/bin/python3 -I -B - <<'PY'
import pathlib, sqlite3, ssl, sys
if sys.version_info < (3, 10) or not ssl.create_default_context().get_ca_certs():
    sys.exit("Install Python 3.10+ and CA certificates first.")
for filename in ("worker.py", "guard.py", "transport.py", "inboxferry"):
    compile(pathlib.Path(filename).read_bytes(), filename, "exec")
PY
install -d -m 0755 /opt/inboxferry
[[ -d /usr/local/sbin ]] || install -d -m 0755 /usr/local/sbin
install -d -m 0700 /etc/inboxferry
install -m 0644 worker.py guard.py transport.py /opt/inboxferry/
install -m 0755 inboxferry /usr/local/sbin/inboxferry
install -m 0644 systemd/inboxferry@.service /etc/systemd/system/
systemctl daemon-reload
if [[ ${1:-} == --install-only ]]; then
    echo "Installed. Run sudo inboxferry setup NAME to create a route."
    exit 0
fi
name=${1:-main}
if [[ ! $name =~ ^[a-z][a-z0-9_-]{0,23}$ ]]; then
    echo "Invalid route name." >&2
    exit 1
fi
if [[ -f /etc/inboxferry/$name.cred ]]; then
    echo "Route exists. Keeping its credentials and progress."
    systemctl try-restart "inboxferry@$name.service"
    echo "Run sudo inboxferry setup $name to change settings."
else
    exec /usr/local/sbin/inboxferry setup "$name"
fi

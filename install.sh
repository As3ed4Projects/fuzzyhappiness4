#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run this installer with: sudo ./install.sh"
  exit 1
fi

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="/opt/pms7003-dashboard"
DATA_DIR="/var/lib/pms7003-dashboard"
SERVICE_FILE="/etc/systemd/system/pms7003-dashboard.service"
APP_USER="${PMS_USER:-${SUDO_USER:-}}"

if [[ -z "${APP_USER}" || "${APP_USER}" == "root" ]]; then
  APP_USER="$(awk -F: '$3 >= 1000 && $3 < 65534 { print $1; exit }' /etc/passwd)"
fi
if [[ -z "${APP_USER}" ]] || ! id "${APP_USER}" >/dev/null 2>&1; then
  echo "Could not determine the normal Pi user. Try: sudo PMS_USER=your_username ./install.sh"
  exit 1
fi

if ! /usr/bin/python3 -c "import serial" >/dev/null 2>&1; then
  echo "Installing the Raspberry Pi OS serial package..."
  apt-get update
  apt-get install -y python3-serial
fi

echo "Installing dashboard for user ${APP_USER}..."
install -d -m 0755 "${APP_DIR}" "${APP_DIR}/static"
install -m 0755 "${SOURCE_DIR}/app.py" "${APP_DIR}/app.py"
install -m 0644 "${SOURCE_DIR}/static/index.html" "${APP_DIR}/static/index.html"
install -m 0644 "${SOURCE_DIR}/static/styles.css" "${APP_DIR}/static/styles.css"
install -m 0644 "${SOURCE_DIR}/static/app.js" "${APP_DIR}/static/app.js"
install -m 0644 "${SOURCE_DIR}/static/pm_levels.png" "${APP_DIR}/static/pm_levels.png"
install -d -o "${APP_USER}" -g "$(id -gn "${APP_USER}")" -m 0750 "${DATA_DIR}"
usermod -a -G dialout "${APP_USER}"
sed "s/__APP_USER__/${APP_USER}/g" "${SOURCE_DIR}/pms7003-dashboard.service" > "${SERVICE_FILE}"
chmod 0644 "${SERVICE_FILE}"

systemctl daemon-reload
systemctl enable pms7003-dashboard.service
systemctl restart pms7003-dashboard.service

echo
echo "Installation complete."
echo "Open this on a device connected to the same Wi-Fi:"
echo "  http://raspberrypi.local:8000"
for address in $(hostname -I 2>/dev/null); do
  echo "  http://${address}:8000"
done
echo
echo "Service status: sudo systemctl status pms7003-dashboard"
echo "Live logs:      sudo journalctl -u pms7003-dashboard -f"

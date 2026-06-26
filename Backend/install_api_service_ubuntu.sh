#!/usr/bin/env bash
set -euo pipefail

BACKEND_DIR="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
SERVICE_NAME="${SERVICE_NAME:-tally-cloud-api}"
APP_USER="${APP_USER:-${SUDO_USER:-root}}"
NODE_BIN="${NODE_BIN:-$(command -v node || true)}"

if [[ "${EUID}" -ne 0 ]]; then
    echo "Run this script with sudo."
    exit 1
fi

if [[ -z "${NODE_BIN}" ]]; then
    echo "node was not found on PATH. Install Node.js first."
    exit 1
fi

if [[ ! -f "${BACKEND_DIR}/index.js" ]]; then
    echo "index.js not found in ${BACKEND_DIR}"
    exit 1
fi

if [[ ! -f "${BACKEND_DIR}/.env" ]]; then
    echo ".env not found in ${BACKEND_DIR}. Copy .env.example to .env first."
    exit 1
fi

mkdir -p "${BACKEND_DIR}/logs"
chown -R "${APP_USER}:${APP_USER}" "${BACKEND_DIR}"

SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

cat > "${SERVICE_FILE}" <<EOF
[Unit]
Description=Tally Cloud API
After=network.target

[Service]
Type=simple
User=${APP_USER}
WorkingDirectory=${BACKEND_DIR}
ExecStart=${NODE_BIN} ${BACKEND_DIR}/index.js
Restart=always
RestartSec=5
Environment=NODE_ENV=production
StandardOutput=append:${BACKEND_DIR}/logs/api-service.out.log
StandardError=append:${BACKEND_DIR}/logs/api-service.err.log

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable "${SERVICE_NAME}"
systemctl restart "${SERVICE_NAME}"
systemctl status "${SERVICE_NAME}" --no-pager || true

echo
echo "Installed and started systemd service: ${SERVICE_NAME}"
echo "Useful commands:"
echo "  sudo systemctl status ${SERVICE_NAME}"
echo "  sudo journalctl -u ${SERVICE_NAME} -f"

#!/usr/bin/env bash
set -euo pipefail

# Hostinger VPS details from user
DOMAIN_ROOT="nextgeneng.co.in"
API_DOMAIN="api.nextgeneng.co.in"
BACKEND_DIR="/opt/tally-cloud-api"
SERVICE_NAME="tally-cloud-api"

echo "[1/11] Installing system packages"
sudo apt update
sudo apt install -y nginx mysql-server curl git

echo "[2/11] Installing Node.js 20"
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install -y nodejs

echo "[3/11] Showing Node and npm versions"
node -v
npm -v

echo "[4/11] Preparing app directory"
sudo mkdir -p "${BACKEND_DIR}"
sudo chown -R "$USER":"$USER" "${BACKEND_DIR}"

echo "[5/11] Copy your Backend project into ${BACKEND_DIR}"
echo "       Use scp/rsync/git clone before continuing if files are missing."
if [[ ! -f "${BACKEND_DIR}/package.json" ]]; then
    echo "ERROR: ${BACKEND_DIR}/package.json not found."
    echo "Copy project files first, then re-run this script."
    exit 1
fi

cd "${BACKEND_DIR}"

echo "[6/11] Creating .env if missing"
if [[ ! -f .env ]]; then
    cp .env.example .env
    echo "Created .env from .env.example"
fi

echo "[7/11] Installing npm dependencies"
npm install

echo "[8/11] Enabling MySQL and Nginx services"
sudo systemctl enable mysql
sudo systemctl enable nginx
sudo systemctl restart mysql
sudo systemctl restart nginx

echo "[9/11] Installing API systemd service"
sudo bash ./install_api_service_ubuntu.sh "${BACKEND_DIR}"

echo "[10/11] Installing Nginx site for ${API_DOMAIN}"
sudo cp "${BACKEND_DIR}/nginx-nextgeneng.co.in.conf" "/etc/nginx/sites-available/${API_DOMAIN}.conf"
sudo ln -sf "/etc/nginx/sites-available/${API_DOMAIN}.conf" "/etc/nginx/sites-enabled/${API_DOMAIN}.conf"
sudo nginx -t
sudo systemctl reload nginx

echo "[11/11] Opening firewall (if ufw is installed)"
if command -v ufw >/dev/null 2>&1; then
    sudo ufw allow OpenSSH || true
    sudo ufw allow 'Nginx Full' || true
    sudo ufw --force enable || true
fi

echo
echo "Deployment bootstrap complete."
echo "Next manual steps:"
echo "1) Create MySQL DB + user and import schema.sql"
echo "2) Fill .env with DB and JWT values"
echo "3) Create admin user in one command:"
echo "   ./create_admin.sh Administrator admin StrongPassword123"
echo "4) Set DNS A record: ${API_DOMAIN} -> your VPS IP"
echo "5) Install SSL: sudo apt install -y certbot python3-certbot-nginx; sudo certbot --nginx -d ${API_DOMAIN}"

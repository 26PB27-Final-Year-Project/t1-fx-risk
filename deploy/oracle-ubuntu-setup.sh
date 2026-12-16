#!/usr/bin/env bash
# Setup script for Oracle Cloud Free Tier Ampere A1 (2 OCPU ARM64, 12 GB RAM, Ubuntu 22.04/24.04)
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/t1fx/app}"
ARTIFACTS_DIR="${ARTIFACTS_DIR:-/opt/t1fx/artifacts}"
PUBLIC_HOST="${PUBLIC_HOST:-localhost,127.0.0.1}"

echo "==> Installing system dependencies (ARM64 OpenMP, git, curl, build helpers)..."
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
    ca-certificates curl git libgomp1 rsync sqlite3 gnupg

if ! command -v node >/dev/null || [ "$(node -v | sed 's/v\([0-9]*\).*/\1/')" -lt 22 ]; then
    echo "==> Installing Node.js 22.x..."
    curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
    sudo apt-get install -y nodejs
fi

if ! command -v uv >/dev/null; then
    echo "==> Installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
fi

# Add 4 GiB swap safety headroom if none is enabled (useful during large 50k datasets or concurrent builds).
if ! swapon --show | grep -q '/swapfile'; then
    echo "==> Creating 4 GiB /swapfile..."
    sudo fallocate -l 4G /swapfile
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile
    sudo swapon /swapfile
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "==> Preparing /opt/t1fx workspace..."
sudo mkdir -p "$APP_DIR" "$ARTIFACTS_DIR" /etc/t1fx
GROUP_NAME="$(id -gn)"
sudo chown -R "$USER:$GROUP_NAME" /opt/t1fx

SCRIPT_REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
if [ "$SCRIPT_REPO_DIR" != "$APP_DIR" ]; then
    echo "==> Syncing repository into $APP_DIR..."
    rsync -a --delete --exclude '.git' --exclude '.venv' --exclude 'artifacts' --exclude 'frontend/node_modules' \
        "$SCRIPT_REPO_DIR/" "$APP_DIR/"
fi

cd "$APP_DIR"
echo "==> Installing locked Python 3.11 environment (ML + Parquet extras)..."
uv sync --frozen --python 3.11 --extra ml --extra parquet

echo "==> Building React dashboard..."
npm ci --prefix frontend
npm run build --prefix frontend

if [ ! -f /etc/t1fx/t1fx.env ]; then
    echo "==> Creating /etc/t1fx/t1fx.env (update T1FX_ALLOWED_HOSTS before exposing publicly)..."
    sed "s/YOUR_DOMAIN_OR_PUBLIC_IP/$PUBLIC_HOST/g" deploy/t1fx.env.example | sudo tee /etc/t1fx/t1fx.env >/dev/null
fi

echo "==> Installing and starting systemd service..."
sudo cp deploy/t1fx.service /etc/systemd/system/t1fx.service
sudo sed -i "s/^User=.*/User=$USER/; s/^Group=.*/Group=$GROUP_NAME/" /etc/systemd/system/t1fx.service
sudo systemctl daemon-reload
sudo systemctl enable --now t1fx

echo "==> Verifying local health endpoint..."
for _ in $(seq 1 20); do
    if curl -fsS http://127.0.0.1:8000/health/live >/dev/null 2>&1; then
        curl -fsS http://127.0.0.1:8000/api/v1/workflow/health
        echo ""
        echo "Deployment ready. Configure Caddy (deploy/Caddyfile) or Nginx (deploy/nginx.conf)"
        echo "and open TCP ports 80/443 in both OCI Security List and Ubuntu iptables/ufw."
        exit 0
    fi
    sleep 1
done

echo "Service did not become healthy in time. Check: sudo journalctl -u t1fx -n 100" >&2
exit 1

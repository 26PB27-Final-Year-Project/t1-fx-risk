#!/usr/bin/env bash
# Run on the Azure Ubuntu VM from the t1fx repo root:
#   DOMAIN=<ip>.sslip.io sudo -E bash deploy/azure/setup-vm.sh
#
# Installs Docker + Caddy, builds the image, and starts the API/worker container
# with artifacts persisted on the VM's local disk at /srv/t1fx/artifacts.
set -euo pipefail

DOMAIN="${DOMAIN:-}"
BASIC_AUTH_USER="${BASIC_AUTH_USER:-}"
BASIC_AUTH_PASSWORD="${BASIC_AUTH_PASSWORD:-}"
DATA_DIR="${DATA_DIR:-/srv/t1fx/artifacts}"
REPO_DIR="${REPO_DIR:-$(pwd)}"

if [ "$(id -u)" -ne 0 ]; then
  echo "Run as root (for example: sudo -E bash deploy/azure/setup-vm.sh)" >&2
  exit 1
fi

if [ -z "$DOMAIN" ]; then
  echo "Set DOMAIN, for example: DOMAIN=\$(hostname -I | awk '{print \$1}').sslip.io" >&2
  exit 1
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "Installing Docker..."
  curl -fsSL https://get.docker.com | sh
fi

if ! command -v caddy >/dev/null 2>&1; then
  echo "Installing Caddy..."
  apt-get update
  apt-get install -y debian-keyring debian-archive-keyring apt-transport-https curl gnupg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
    | tee /etc/apt/sources.list.d/caddy-stable.list
  apt-get update
  apt-get install -y caddy
fi

echo "Building the t1fx image (this can take several minutes on a 2 vCPU VM)..."
cd "$REPO_DIR"
docker build -t t1fx:latest .

mkdir -p "$DATA_DIR"
chown -R 1000:1000 "$DATA_DIR" 2>/dev/null || true

# Remove an older container if present.
docker rm -f t1fx >/dev/null 2>&1 || true

echo "Starting the t1fx container..."
docker run -d --name t1fx --restart unless-stopped \
  -p 127.0.0.1:8000:8000 \
  -v "$DATA_DIR:/app/artifacts" \
  -e T1FX_HOST=0.0.0.0 \
  -e T1FX_PORT=8000 \
  -e T1FX_PROXY_HEADERS=1 \
  -e T1FX_ARTIFACT_ROOT=/app/artifacts \
  -e T1FX_ALLOWED_HOSTS="localhost,127.0.0.1,$DOMAIN" \
  -e OMP_NUM_THREADS=1 \
  -e OPENBLAS_NUM_THREADS=1 \
  -e MKL_NUM_THREADS=1 \
  -e NUMEXPR_NUM_THREADS=1 \
  t1fx:latest

echo "Configuring Caddy for https://$DOMAIN ..."
mkdir -p /etc/caddy
if [ -n "$BASIC_AUTH_USER" ] && [ -n "$BASIC_AUTH_PASSWORD" ]; then
  HASH="$(caddy hash-password --plaintext "$BASIC_AUTH_PASSWORD")"
  cat > /etc/caddy/Caddyfile <<EOF
$DOMAIN {
    encode zstd gzip
    basic_auth {
        $BASIC_AUTH_USER $HASH
    }
    reverse_proxy 127.0.0.1:8000 {
        transport http {
            read_timeout 300s
            write_timeout 300s
        }
    }
}
EOF
else
  echo "WARNING: BASIC_AUTH_USER/BASIC_AUTH_PASSWORD not set; the app is exposed without authentication." >&2
  cat > /etc/caddy/Caddyfile <<EOF
$DOMAIN {
    encode zstd gzip
    reverse_proxy 127.0.0.1:8000 {
        transport http {
            read_timeout 300s
            write_timeout 300s
        }
    }
}
EOF
fi

systemctl enable --now caddy
systemctl reload caddy || systemctl restart caddy

echo "Waiting for the API to become live..."
for _ in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8000/health/live >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

if [ ! -f "$DATA_DIR/demo-summary.json" ]; then
  echo "Bootstrapping demo data (first run only)..."
  docker exec t1fx /app/.venv/bin/python -m t1fx.cli --artifacts /app/artifacts bootstrap || true
fi

if [ "${ENABLE_AUTO_SHUTDOWN:-1}" = "1" ]; then
  echo "Installing nightly auto-shutdown timer (23:00 Asia/Kolkata)..."
  cat > /usr/local/bin/t1fx-autoshutdown.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

RESOURCE_ID="$(curl -fsS -H Metadata:true --noproxy "*" "http://169.254.169.254/metadata/instance/compute/resourceId?api-version=2021-02-01&format=text")"
TOKEN_JSON="$(curl -fsS -H Metadata:true --noproxy "*" "http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=https%3A%2F%2Fmanagement.azure.com%2F")"
TOKEN="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])' <<<"$TOKEN_JSON")"

if [ "${DRY_RUN:-0}" = "1" ]; then
  echo "Would deallocate: $RESOURCE_ID"
  exit 0
fi

curl -fsS -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Length: 0" \
  "https://management.azure.com${RESOURCE_ID}/deallocate?api-version=2024-07-01"
EOF
  chmod 755 /usr/local/bin/t1fx-autoshutdown.sh

  cat > /etc/systemd/system/t1fx-autoshutdown.service <<'EOF'
[Unit]
Description=Deallocate t1fx Azure VM to stop compute billing
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/bin/t1fx-autoshutdown.sh
EOF

  cat > /etc/systemd/system/t1fx-autoshutdown.timer <<'EOF'
[Unit]
Description=Nightly deallocate t1fx Azure VM at 23:00 IST

[Timer]
OnCalendar=*-*-* 23:00:00 Asia/Kolkata
Persistent=true
Unit=t1fx-autoshutdown.service

[Install]
WantedBy=timers.target
EOF

  systemctl daemon-reload
  systemctl enable --now t1fx-autoshutdown.timer
fi

echo
echo "Done. Open: https://$DOMAIN/"
echo "Check: curl -fsS http://127.0.0.1:8000/health/live"
echo "Logs:  docker logs -f t1fx"

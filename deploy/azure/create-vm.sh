#!/usr/bin/env bash
# Create an Azure B2ms (2 vCPU, 8 GB) Linux VM with nightly auto-shutdown for t1fx.
# Run from your workstation after `az login`.
set -euo pipefail

RESOURCE_GROUP="${RESOURCE_GROUP:-t1fx-rg}"
LOCATION="${LOCATION:-indiasouthcentral}"
VM_NAME="${VM_NAME:-t1fx-vm}"
ADMIN_USER="${ADMIN_USER:-azureuser}"
VM_SIZE="${VM_SIZE:-Standard_B2ms}"
OS_DISK_GB="${OS_DISK_GB:-32}"
SSH_KEY_PATH="${SSH_KEY_PATH:-$HOME/.ssh/id_rsa.pub}"

if ! command -v az >/dev/null 2>&1; then
  echo "Azure CLI is not installed. Install it first: https://learn.microsoft.com/cli/azure/install-azure-cli" >&2
  exit 1
fi

echo "Creating resource group $RESOURCE_GROUP in $LOCATION..."
az group create --name "$RESOURCE_GROUP" --location "$LOCATION" --output table

echo "Creating VM $VM_NAME ($VM_SIZE, ${OS_DISK_GB}GB Standard SSD)..."
if [ -f "$SSH_KEY_PATH" ]; then
  az vm create \
    --resource-group "$RESOURCE_GROUP" \
    --name "$VM_NAME" \
    --image Ubuntu2404 \
    --size "$VM_SIZE" \
    --storage-sku StandardSSD_LRS \
    --os-disk-size-gb "$OS_DISK_GB" \
    --admin-username "$ADMIN_USER" \
    --ssh-key-values "$SSH_KEY_PATH" \
    --output table
else
  az vm create \
    --resource-group "$RESOURCE_GROUP" \
    --name "$VM_NAME" \
    --image Ubuntu2404 \
    --size "$VM_SIZE" \
    --storage-sku StandardSSD_LRS \
    --os-disk-size-gb "$OS_DISK_GB" \
    --admin-username "$ADMIN_USER" \
    --generate-ssh-keys \
    --output table
fi

echo "Opening ports 80 and 443..."
az vm open-port --resource-group "$RESOURCE_GROUP" --name "$VM_NAME" --port 80,443 --priority 100 --output table

echo "Granting the VM a managed identity to deallocate itself on schedule..."
VM_ID="$(az vm show --resource-group "$RESOURCE_GROUP" --name "$VM_NAME" --query id -o tsv)"
az vm identity assign \
  --resource-group "$RESOURCE_GROUP" \
  --name "$VM_NAME" \
  --role "Virtual Machine Contributor" \
  --scope "$VM_ID" \
  --output table

PUBLIC_IP="$(az vm show -d --resource-group "$RESOURCE_GROUP" --name "$VM_NAME" --query publicIps -o tsv)"

cat <<EOF

VM created.

Public IP: $PUBLIC_IP
SSH:        ssh $ADMIN_USER@$PUBLIC_IP
Free DNS:   $PUBLIC_IP.sslip.io (usable as the Caddy domain)

Next steps on the VM:
  git clone https://github.com/26PB27-Final-Year-Project/t1-fx-risk.git
  cd t1-fx-risk
  DOMAIN=$PUBLIC_IP.sslip.io sudo -E bash deploy/azure/setup-vm.sh

Auto-shutdown (23:00 IST) is installed on the VM by setup-vm.sh using the managed identity. Start it again with:
  az vm start --resource-group $RESOURCE_GROUP --name $VM_NAME
Stop billing compute immediately with:
  az vm deallocate --resource-group $RESOURCE_GROUP --name $VM_NAME
EOF

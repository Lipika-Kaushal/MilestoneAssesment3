#!/usr/bin/env bash
# Smart Hospital Platform - Azure deployment (bash version of deploy.ps1).
#
#   ./infra/deploy.sh [-e dev] [-l centralindia] [-g rg-name] [-t image-tag] [--skip-infra] [--skip-build] [--images "appointment agents"]
#
# Secrets come from environment variables, never from Git:
#   JWT_SECRET, PATIENT_REF_HMAC_KEY, PG_ADMIN_PASSWORD
# If unset, the value already in Key Vault is reused; on the first deployment a random
# value is generated and stored only in Key Vault.
# Optional: ALERT_EMAIL, ALERT_WEBHOOK_URL, SYNTHETIC_MONITOR_TOKEN, PG_CLIENT_IP
# Requires: az (logged in), git, openssl, python3.
set -euo pipefail

ENV_NAME="dev"
LOCATION="centralindia"
RG=""
TAG=""
SKIP_INFRA=0
SKIP_BUILD=0
ONLY_IMAGES=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    -e|--env) ENV_NAME="$2"; shift 2 ;;
    -l|--location) LOCATION="$2"; shift 2 ;;
    -g|--resource-group) RG="$2"; shift 2 ;;
    -t|--tag) TAG="$2"; shift 2 ;;
    --images) ONLY_IMAGES="$2"; shift 2 ;;
    --skip-infra) SKIP_INFRA=1; shift ;;
    --skip-build) SKIP_BUILD=1; shift ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

INFRA_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$INFRA_DIR")"
RG="${RG:-rg-smarthospital-$ENV_NAME}"
TAG="${TAG:-$(git -C "$REPO_ROOT" rev-parse HEAD)}"
DEPLOY1="smarthospital-foundation"
DEPLOY2="smarthospital-apps"
TMP_PARAMS=""

cleanup() { [[ -n "$TMP_PARAMS" && -f "$TMP_PARAMS" ]] && rm -f "$TMP_PARAMS"; }
trap cleanup EXIT

step() { printf '\n==> %s\n' "$*"; }
want_image() { [[ -z "$ONLY_IMAGES" ]] || [[ " $ONLY_IMAGES " == *" $1 "* ]]; }
rand_secret() { openssl rand -base64 "${1:-48}" | tr -d '\n'; }
kv_get() { [[ -z "$1" ]] && return 0; az keyvault secret show --vault-name "$1" -n "$2" --query value -o tsv 2>/dev/null || true; }
kv_set() {
  local vault="$1" name="$2" value="$3" i
  for i in $(seq 1 12); do
    if az keyvault secret set --vault-name "$vault" -n "$name" --value "$value" --only-show-errors --output none 2>/dev/null; then return 0; fi
    sleep 15   # RBAC propagation
  done
  echo "Could not write secret $name to $vault" >&2; return 1
}
resolve_secret() { # env-name vault kv-name generator-bytes prefix
  local v="${!1:-}"
  if [[ -n "$v" ]]; then printf '%s' "$v"; return; fi
  v="$(kv_get "$2" "$3")"
  if [[ -n "$v" ]]; then echo "  $1 not set - reusing Key Vault value ($3)" >&2; printf '%s' "$v"; return; fi
  echo "  WARNING: $1 not set - generating a random value (stored only in Key Vault)" >&2
  printf '%s%s' "${5:-}" "$(rand_secret "$4")"
}
out() { az deployment group show -g "$RG" -n "$1" --query "properties.outputs.$2.value" -o tsv; }

step "Checking Azure CLI login"
az account show --query "{subscription:name, id:id}" -o table
echo "  Resource group: $RG  Location: $LOCATION  Image tag: $TAG"

if [[ $SKIP_INFRA -eq 0 ]]; then
  step "Creating resource group"
  az group create -n "$RG" -l "$LOCATION" --tags project=smart-hospital environment="$ENV_NAME" data=synthetic --output none

  EXISTING_KV="$(az keyvault list -g "$RG" --query "[?starts_with(name,'kv-smarthosp')].name | [0]" -o tsv 2>/dev/null || true)"
  PG_PASSWORD="$(resolve_secret PG_ADMIN_PASSWORD "$EXISTING_KV" pg-admin-password 24 'Pg1!')"
  JWT="$(resolve_secret JWT_SECRET "$EXISTING_KV" jwt-secret 48)"
  HMAC="$(resolve_secret PATIENT_REF_HMAC_KEY "$EXISTING_KV" patient-ref-hmac-key 32)"

  # secure / per-run parameters in a temp file (removed on exit), not on the command line
  TMP_PARAMS="$(mktemp -t sh-params-XXXXXX.json)"
  chmod 600 "$TMP_PARAMS"
  PG_PASSWORD="$PG_PASSWORD" ENV_NAME="$ENV_NAME" LOCATION="$LOCATION" TAG="$TAG" python3 - "$TMP_PARAMS" <<'PY'
import json, os, sys
p = {
    "pgAdminPassword": os.environ["PG_PASSWORD"],
    "syntheticMonitorToken": os.environ.get("SYNTHETIC_MONITOR_TOKEN", ""),
    "alertWebhookUrl": os.environ.get("ALERT_WEBHOOK_URL", ""),
    "pgClientIp": os.environ.get("PG_CLIENT_IP", ""),
    "env": os.environ["ENV_NAME"],
    "location": os.environ["LOCATION"],
    "imageTag": os.environ["TAG"],
}
if os.environ.get("ALERT_EMAIL"):
    p["alertEmails"] = [os.environ["ALERT_EMAIL"]]
doc = {
    "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#",
    "contentVersion": "1.0.0.0",
    "parameters": {k: {"value": v} for k, v in p.items()},
}
with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump(doc, f)
PY

  step "Pass 1: foundation"
  az deployment group create -g "$RG" -n "$DEPLOY1" -f "$INFRA_DIR/main.bicep" \
    -p "@$INFRA_DIR/main.parameters.json" -p "@$TMP_PARAMS" -p deployApps=false \
    --only-show-errors --output none

  KV="$(out "$DEPLOY1" keyVaultName)"
  PG_FQDN="$(out "$DEPLOY1" postgresFqdn)"
  PG_ADMIN="$(out "$DEPLOY1" postgresAdmin)"

  step "Seeding Key Vault $KV from environment variables"
  ME="$(az ad signed-in-user show --query id -o tsv 2>/dev/null || true)"
  PTYPE="User"
  if [[ -z "$ME" ]]; then
    ME="$(az ad sp show --id "$(az account show --query user.name -o tsv)" --query id -o tsv)"
    PTYPE="ServicePrincipal"
  fi
  KV_ID="$(az keyvault show -n "$KV" --query id -o tsv)"
  az role assignment create --assignee-object-id "$ME" --assignee-principal-type "$PTYPE" \
    --role "Key Vault Secrets Officer" --scope "$KV_ID" --only-show-errors --output none 2>/dev/null || true

  kv_set "$KV" jwt-secret "$JWT"
  kv_set "$KV" jwt-secret-b64 "$(printf '%s' "$JWT" | base64 | tr -d '\n')"   # APIM named value jwt-secret
  kv_set "$KV" patient-ref-hmac-key "$HMAC"
  kv_set "$KV" pg-admin-password "$PG_PASSWORD"
  PG_PWD_ENC="$(PG_PASSWORD="$PG_PASSWORD" python3 -c 'import os, urllib.parse; print(urllib.parse.quote(os.environ["PG_PASSWORD"], safe=""))')"
  for DB in $(az deployment group show -g "$RG" -n "$DEPLOY1" --query "properties.outputs.databases.value[]" -o tsv); do
    NAME="${DB//_/-}-db-url"
    kv_set "$KV" "$NAME" "postgresql://${PG_ADMIN}:${PG_PWD_ENC}@${PG_FQDN}:5432/${DB}?sslmode=require"
    echo "  $NAME"
  done
fi

ACR="$(out "$DEPLOY1" acrName)"
ACR_SERVER="$(out "$DEPLOY1" acrLoginServer)"

if [[ $SKIP_BUILD -eq 0 ]]; then
  step "Building images in $ACR (tag $TAG)"
  while IFS=$'\t' read -r IMAGE DOCKERFILE; do
    want_image "$IMAGE" || continue
    if [[ ! -f "$REPO_ROOT/$DOCKERFILE" ]]; then echo "  skip $IMAGE: $DOCKERFILE not found"; continue; fi
    echo "  az acr build $IMAGE:$TAG (-f $DOCKERFILE)"
    az acr build -r "$ACR" -t "$IMAGE:$TAG" -t "$IMAGE:latest" -f "$DOCKERFILE" "$REPO_ROOT" --only-show-errors --output none
  done < <(az deployment group show -g "$RG" -n "$DEPLOY1" --query "properties.outputs.images.value[].[image, dockerfile]" -o tsv | tr -d '\r')
fi

if [[ $SKIP_INFRA -eq 0 ]]; then
  step "Pass 2: container apps (new revisions), APIM, availability tests, alerts, query pack, workbooks"
  az deployment group create -g "$RG" -n "$DEPLOY2" -f "$INFRA_DIR/main.bicep" \
    -p "@$INFRA_DIR/main.parameters.json" -p "@$TMP_PARAMS" -p deployApps=true \
    --only-show-errors --output none
  GATEWAY_URL="$(out "$DEPLOY2" gatewayUrl)"
else
  step "Updating container apps to $TAG"
  while IFS=$'\t' read -r APP IMAGE; do
    want_image "$IMAGE" || continue
    echo "  $APP -> $ACR_SERVER/$IMAGE:$TAG"
    az containerapp update -g "$RG" -n "$APP" --image "$ACR_SERVER/$IMAGE:$TAG" --only-show-errors --output none
  done < <(az deployment group show -g "$RG" -n "$DEPLOY1" --query "properties.outputs.appImages.value[].[app, image]" -o tsv | tr -d '\r')
  GATEWAY_URL="$(az apim show -g "$RG" -n "$(out "$DEPLOY1" apimName)" --query gatewayUrl -o tsv)"
fi

step "Done"
echo "  Gateway (APIM): $GATEWAY_URL"
echo "  Smoke test:     python scripts/smoke_test.py --base-url $GATEWAY_URL"

#!/usr/bin/env bash
set -euo pipefail

# Upload e-GRAS and CDAC eSign secret files from a local folder to one or more
# Dristi VMs (Server 1 and Server 2) and set readable permissions for container appuser.
#
# Usage:
#   ./ops/doco-cd/upload-secrets.sh [options] <local-secrets-dir> <user@vm1> [<user@vm2> ...]
#
# Options:
#   --env <staging|production>   Target environment (default: staging)
#   --remote-dir <path>          Remote secrets directory (default: /var/dristi/staging/secrets for staging,
#                                /opt/dristi/data/production/secrets for production)
#   --ssh-port <port>            SSH port (default: 5522)
#   --identity <path>            SSH private key path (optional)
#   -n, --dry-run                Print commands without executing
#   -h, --help                   Show this help message

REQUIRED_FILES=(
  "egras-response.dev.key"
  "hcpc_asp_keystore.p12"
)

ENV_NAME="staging"
REMOTE_DIR=""
SSH_PORT="${SSH_PORT:-5522}"
SSH_IDENTITY=""
DRY_RUN=false

usage() {
  sed -n '6,18p' "$0" | sed 's/^# \{0,1\}//'
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --env)
      ENV_NAME="$2"
      shift 2
      ;;
    --remote-dir)
      REMOTE_DIR="$2"
      shift 2
      ;;
    --ssh-port)
      SSH_PORT="$2"
      shift 2
      ;;
    --identity)
      SSH_IDENTITY="$2"
      shift 2
      ;;
    -n|--dry-run)
      DRY_RUN=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      echo "Error: unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
    *)
      break
      ;;
  esac
done

if [[ $# -lt 2 ]]; then
  usage >&2
  exit 1
fi

LOCAL_DIR="${1%/}"
shift
HOSTS=("$@")

if [[ ! -d "$LOCAL_DIR" ]]; then
  echo "Error: local directory not found: $LOCAL_DIR" >&2
  exit 1
fi

FILES_TO_COPY=()
for f in "${REQUIRED_FILES[@]}"; do
  if [[ ! -f "$LOCAL_DIR/$f" ]]; then
    echo "Error: required file missing: $LOCAL_DIR/$f" >&2
    exit 1
  fi
  FILES_TO_COPY+=("$LOCAL_DIR/$f")
done

if [[ -z "$REMOTE_DIR" ]]; then
  case "$ENV_NAME" in
    staging)
      REMOTE_DIR="/var/dristi/staging/secrets"
      ;;
    production)
      REMOTE_DIR="/opt/dristi/data/production/secrets"
      ;;
    *)
      echo "Error: --env must be 'staging' or 'production' (got: $ENV_NAME)" >&2
      exit 1
      ;;
  esac
fi

SSH_OPTS=(-p "$SSH_PORT" -o StrictHostKeyChecking=accept-new)
SCP_OPTS=(-P "$SSH_PORT" -o StrictHostKeyChecking=accept-new)
if [[ -n "$SSH_IDENTITY" ]]; then
  SSH_OPTS+=(-i "$SSH_IDENTITY")
  SCP_OPTS+=(-i "$SSH_IDENTITY")
fi

for host in "${HOSTS[@]}"; do
  echo "==> Uploading secrets to $host:$REMOTE_DIR"
  tmp_remote="/tmp/dristi-secrets-upload.$$"

  if [[ "$DRY_RUN" == "true" ]]; then
    echo "[dry-run] ssh ${SSH_OPTS[*]} $host 'mkdir -p $tmp_remote'"
    echo "[dry-run] scp ${SCP_OPTS[*]} ${FILES_TO_COPY[*]} $host:$tmp_remote/"
    echo "[dry-run] ssh -t ${SSH_OPTS[*]} $host 'sudo mkdir -p $REMOTE_DIR && sudo mv $tmp_remote/* $REMOTE_DIR/ && sudo chmod 755 $REMOTE_DIR && sudo chmod 644 $REMOTE_DIR/egras-response.dev.key $REMOTE_DIR/hcpc_asp_keystore.p12 && rmdir $tmp_remote && ls -la $REMOTE_DIR'"
    continue
  fi

  ssh "${SSH_OPTS[@]}" "$host" "mkdir -p '$tmp_remote'"
  scp "${SCP_OPTS[@]}" "${FILES_TO_COPY[@]}" "$host:$tmp_remote/"
  ssh -t "${SSH_OPTS[@]}" "$host" \
    "sudo mkdir -p '$REMOTE_DIR' && \
     sudo mv '$tmp_remote/egras-response.dev.key' '$tmp_remote/hcpc_asp_keystore.p12' '$REMOTE_DIR/' && \
     sudo chmod 755 '$REMOTE_DIR' && \
     sudo chmod 644 '$REMOTE_DIR/egras-response.dev.key' '$REMOTE_DIR/hcpc_asp_keystore.p12' && \
     rmdir '$tmp_remote' && \
     ls -la '$REMOTE_DIR'"
done

echo "Done."

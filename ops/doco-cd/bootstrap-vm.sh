#!/usr/bin/env bash
set -euo pipefail

# Remote-bootstrap a Dristi Docker VM from your admin machine over SSH:
#   (Prerequisites: Docker, sops, and age installed via dristi-devops Ansible)
#   Stage 1: Copy SOPS age key to remote VM (/etc/dristi/sops.txt, chmod 600)
#   Stage 2: Copy GitHub SSH key & configure github.com known_hosts on remote VM
#   Stage 3: Copy doco-cd compose file & .env to /opt/dristi/doco-cd/ on remote VM
#   Stage 4: Create /opt/dristi/data/<env>/ dirs and launch doco-cd on remote VM
#
# Usage:
#   ./ops/doco-cd/bootstrap-vm.sh [options] [staging|production] [server1|server2|storage] [user@vm-ip] [path-to-sops-key] [path-to-github-ssh-key]
#
# Options:
#   --env <staging|production>         Target environment
#   --role <server1|server2|storage>   Target VM role
#   --host <user@vm-ip>                SSH target (e.g. ubuntu@10.31.147.173)
#   --sops-key <path>                  Local SOPS age key file (default: ~/.config/sops/age/dristi.txt)
#   --ssh-key <path>                   Local GitHub SSH private key (default: ~/.ssh/id_ed25519)
#   --branch <branch>                  Git branch for doco-cd to track (optional override)
#   -n, --dry-run                      Print commands without executing
#   -y, --yes                          Skip final confirmation prompt
#   -h, --help                         Show this help message

usage() {
  sed -n '12,24p' "$0" | sed 's/^# \{0,1\}//'
}

# Defaults (override via environment variables or CLI flags)
DEFAULT_ENV="${DEFAULT_ENV:-staging}"
DEFAULT_ROLE="${DEFAULT_ROLE:-storage}"
DEFAULT_REMOTE_HOST="${DEFAULT_REMOTE_HOST:-}"
DEFAULT_SOPS_KEY="${DEFAULT_SOPS_KEY:-$HOME/.config/sops/age/dristi.txt}"
DEFAULT_SSH_KEY="${DEFAULT_SSH_KEY:-$HOME/.ssh/id_ed25519}"
DEFAULT_STAGING_BRANCH="${DEFAULT_STAGING_BRANCH:-release/rc1-deployment}"
DEFAULT_PRODUCTION_BRANCH="${DEFAULT_PRODUCTION_BRANCH:-main}"
REMOTE_DOCO_DIR="${REMOTE_DOCO_DIR:-/opt/dristi/doco-cd}"
REMOTE_SOPS_DEST="${REMOTE_SOPS_DEST:-/etc/dristi/sops.txt}"
GIT_REPO_URL="${GIT_REPO_URL:-git@github.com:pucardotorg/dristi-be.git}"
TZ="${TZ:-Asia/Kolkata}"
LOG_LEVEL="${LOG_LEVEL:-info}"
POLL_INTERVAL="${POLL_INTERVAL:-60}"

DRY_RUN="${DRY_RUN:-false}"
DRY_RUN_SET=false
AUTO_YES="${AUTO_YES:-false}"
ENV_NAME=""
VM_ROLE=""
REMOTE_HOST=""
SOPS_SRC=""
SSH_KEY_SRC=""
BRANCH_ARG="${DOCO_CD_BRANCH:-}"
POSITIONAL=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --env)
      ENV_NAME="${2:?Missing value for --env}"
      shift 2
      ;;
    --role)
      VM_ROLE="${2:?Missing value for --role}"
      shift 2
      ;;
    --host)
      REMOTE_HOST="${2:?Missing value for --host}"
      shift 2
      ;;
    --sops-key)
      SOPS_SRC="${2:?Missing value for --sops-key}"
      shift 2
      ;;
    --ssh-key)
      SSH_KEY_SRC="${2:?Missing value for --ssh-key}"
      shift 2
      ;;
    --branch)
      BRANCH_ARG="${2:?Missing value for --branch}"
      shift 2
      ;;
    --dry-run|-n)
      DRY_RUN=true
      DRY_RUN_SET=true
      shift
      ;;
    --yes|-y)
      AUTO_YES=true
      shift
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    -*)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
    *)
      POSITIONAL+=("$1")
      shift
      ;;
  esac
done

ENV_NAME="${ENV_NAME:-${POSITIONAL[0]:-}}"
VM_ROLE="${VM_ROLE:-${POSITIONAL[1]:-}}"
REMOTE_HOST="${REMOTE_HOST:-${POSITIONAL[2]:-}}"
SOPS_SRC="${SOPS_SRC:-${POSITIONAL[3]:-}}"
SSH_KEY_SRC="${SSH_KEY_SRC:-${POSITIONAL[4]:-}}"

prompt_if_empty() {
  local var_name="$1"
  local prompt_text="$2"
  local default_val="${3:-}"
  local current_val="${!var_name:-}"
  if [[ -n "$current_val" ]]; then
    return 0
  fi
  if [[ -n "$default_val" ]]; then
    read -r -p "$prompt_text [$default_val]: " input_val
    printf -v "$var_name" '%s' "${input_val:-$default_val}"
  else
    read -r -p "$prompt_text: " input_val
    printf -v "$var_name" '%s' "$input_val"
  fi
}

while [[ ! "$ENV_NAME" =~ ^(staging|production)$ ]]; do
  if [[ -n "$ENV_NAME" ]]; then
    echo "Invalid environment '$ENV_NAME'. Must be 'staging' or 'production'." >&2
    ENV_NAME=""
  fi
  prompt_if_empty ENV_NAME "Environment (staging/production)" "$DEFAULT_ENV"
done

while [[ ! "$VM_ROLE" =~ ^(server1|server2|storage)$ ]]; do
  if [[ -n "$VM_ROLE" ]]; then
    echo "Invalid VM role '$VM_ROLE'. Must be 'server1', 'server2', or 'storage'." >&2
    VM_ROLE=""
  fi
  prompt_if_empty VM_ROLE "VM role (server1/server2/storage)" "$DEFAULT_ROLE"
done

while [[ -z "$REMOTE_HOST" ]]; do
  prompt_if_empty REMOTE_HOST "Remote SSH target (e.g. ubuntu@xx.xx.xx.xx)" "$DEFAULT_REMOTE_HOST"
done

prompt_if_empty SOPS_SRC "Path to local SOPS age key" "$DEFAULT_SOPS_KEY"
prompt_if_empty SSH_KEY_SRC "Path to local GitHub SSH private key" "$DEFAULT_SSH_KEY"

# Expand leading ~/ if entered interactively
SOPS_SRC="${SOPS_SRC/#\~/$HOME}"
SSH_KEY_SRC="${SSH_KEY_SRC/#\~/$HOME}"

DEFAULT_BRANCH="$DEFAULT_PRODUCTION_BRANCH"
if [[ "$ENV_NAME" == "staging" ]]; then
  DEFAULT_BRANCH="$DEFAULT_STAGING_BRANCH"
fi
prompt_if_empty BRANCH_ARG "Git branch for doco-cd to track" "$DEFAULT_BRANCH"
BRANCH="$BRANCH_ARG"

if [[ "$DRY_RUN_SET" == "false" && "$AUTO_YES" == "false" ]]; then
  read -r -p "Dry run only? [y/N]: " DRY_REPLY
  if [[ "$DRY_REPLY" =~ ^[Yy]$ ]]; then
    DRY_RUN=true
  fi
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOCAL_DOCO_COMPOSE="$SCRIPT_DIR/docker-compose.dococd.${VM_ROLE}.yml"
LOCAL_DOCO_ENV="$SCRIPT_DIR/env/${ENV_NAME}.env"

run_cmd() {
  if [[ "$DRY_RUN" == "true" ]]; then
    printf '[DRY-RUN] %s\n' "$*"
  else
    "$@"
  fi
}

echo "============================================================"
echo " Dristi Remote VM Bootstrap Plan"
echo "============================================================"
echo " Target VM   : $REMOTE_HOST"
echo " Environment : $ENV_NAME (branch: $BRANCH)"
echo " VM Role     : $VM_ROLE"
echo " SOPS key    : $SOPS_SRC -> $REMOTE_HOST:$REMOTE_SOPS_DEST"
echo " SSH key     : $SSH_KEY_SRC -> $REMOTE_HOST:~/.ssh/id_ed25519"
echo " Compose file: $LOCAL_DOCO_COMPOSE -> $REMOTE_HOST:$REMOTE_DOCO_DIR/docker-compose.yml"
echo " DocO-CD env : $LOCAL_DOCO_ENV -> $REMOTE_HOST:$REMOTE_DOCO_DIR/.env"
echo " Dry run     : $DRY_RUN"
echo "============================================================"

if [[ "$DRY_RUN" == "false" && "$AUTO_YES" == "false" ]]; then
  read -r -p "Proceed with remote deployment to $REMOTE_HOST? [y/N] " REPLY
  if [[ ! "$REPLY" =~ ^[Yy]$ ]]; then
    echo "Aborted by user."
    exit 0
  fi
fi

# Validate local files before touching remote VM (unless dry-run)
if [[ "$DRY_RUN" == "false" ]]; then
  if [[ ! -f "$SOPS_SRC" ]]; then
    echo "ERROR: Local SOPS key not found at '$SOPS_SRC'" >&2
    exit 1
  fi
  AGE_KEY="$(grep -E '^AGE-SECRET-KEY-' "$SOPS_SRC" | head -n 1 || true)"
  if [[ -z "$AGE_KEY" || "$AGE_KEY" == *"REPLACE_WITH"* ]]; then
    echo "ERROR: '$SOPS_SRC' does not contain a valid AGE-SECRET-KEY-1... key." >&2
    exit 1
  fi
  if [[ ! -f "$SSH_KEY_SRC" ]]; then
    echo "ERROR: Local GitHub SSH key not found at '$SSH_KEY_SRC'" >&2
    exit 1
  fi
else
  AGE_KEY="<AGE_KEY_FROM_LOCAL_SOPS_FILE>"
fi

# Stage 1: Copy SOPS age key to remote VM (/etc/dristi/sops.txt)
echo ""
echo "[STAGE 1/4] Copy SOPS age key to $REMOTE_HOST:$REMOTE_SOPS_DEST"
run_cmd scp "$SOPS_SRC" "${REMOTE_HOST}:/tmp/dristi-sops.txt"
run_cmd ssh "$REMOTE_HOST" "sudo mkdir -p /etc/dristi && sudo mv /tmp/dristi-sops.txt $REMOTE_SOPS_DEST && sudo chown \$(id -u):\$(id -g) $REMOTE_SOPS_DEST && chmod 600 $REMOTE_SOPS_DEST"

# Stage 2: Copy GitHub SSH key & configure known_hosts on remote VM
echo ""
echo "[STAGE 2/4] Copy GitHub SSH key and configure known_hosts on $REMOTE_HOST"
run_cmd ssh "$REMOTE_HOST" "mkdir -p ~/.ssh && chmod 700 ~/.ssh && ssh-keyscan -H github.com >> ~/.ssh/known_hosts 2>/dev/null || true && sort -u -o ~/.ssh/known_hosts ~/.ssh/known_hosts"
run_cmd scp "$SSH_KEY_SRC" "${REMOTE_HOST}:~/.ssh/id_ed25519"
run_cmd ssh "$REMOTE_HOST" "chmod 600 ~/.ssh/id_ed25519"

# Stage 3: Copy doco-cd compose file & build .env on remote VM
echo ""
echo "[STAGE 3/4] Copy doco-cd compose file and .env to $REMOTE_HOST:$REMOTE_DOCO_DIR"
run_cmd ssh "$REMOTE_HOST" "sudo mkdir -p $REMOTE_DOCO_DIR && sudo chown -R \$(id -u):\$(id -g) /opt/dristi"
run_cmd scp "$LOCAL_DOCO_COMPOSE" "${REMOTE_HOST}:${REMOTE_DOCO_DIR}/docker-compose.yml"

if [[ "$DRY_RUN" == "true" ]]; then
  if [[ -f "$LOCAL_DOCO_ENV" ]] && grep -q "ENC\[" "$LOCAL_DOCO_ENV"; then
    echo "[DRY-RUN] SOPS_AGE_KEY_FILE=\"$SOPS_SRC\" sops -d \"$LOCAL_DOCO_ENV\" > /tmp/dococd.env"
  else
    echo "[DRY-RUN] cp \"$LOCAL_DOCO_ENV\" /tmp/dococd.env"
  fi
  echo "[DRY-RUN] Append ENV_NAME=$ENV_NAME and SOPS_AGE_KEY=... to /tmp/dococd.env"
  echo "[DRY-RUN] scp /tmp/dococd.env ${REMOTE_HOST}:${REMOTE_DOCO_DIR}/.env && rm -f /tmp/dococd.env"
  echo "[DRY-RUN] ssh ${REMOTE_HOST} \"chmod 600 ${REMOTE_DOCO_DIR}/.env\""
else
  TMP_ENV="$(mktemp)"
  trap 'rm -f "$TMP_ENV"' EXIT
  if [[ -f "$LOCAL_DOCO_ENV" ]]; then
    if grep -q "ENC\[" "$LOCAL_DOCO_ENV"; then
      SOPS_AGE_KEY_FILE="$SOPS_SRC" sops -d "$LOCAL_DOCO_ENV" > "$TMP_ENV"
    else
      cp "$LOCAL_DOCO_ENV" "$TMP_ENV"
    fi
  else
    cat > "$TMP_ENV" <<EOF
ENV_NAME=${ENV_NAME}
TZ=${TZ}
LOG_LEVEL=${LOG_LEVEL}
GIT_REPO_URL=${GIT_REPO_URL}
DOCO_CD_BRANCH=${BRANCH}
POLL_INTERVAL=${POLL_INTERVAL}
EOF
  fi
  if ! grep -q '^ENV_NAME=' "$TMP_ENV"; then
    printf "\nENV_NAME=%s\n" "$ENV_NAME" >> "$TMP_ENV"
  fi
  if grep -q '^DOCO_CD_BRANCH=' "$TMP_ENV"; then
    sed -i "s|^DOCO_CD_BRANCH=.*|DOCO_CD_BRANCH=${BRANCH}|" "$TMP_ENV"
  else
    printf "DOCO_CD_BRANCH=%s\n" "$BRANCH" >> "$TMP_ENV"
  fi
  printf "SOPS_AGE_KEY=%s\n" "$AGE_KEY" >> "$TMP_ENV"
  scp "$TMP_ENV" "${REMOTE_HOST}:${REMOTE_DOCO_DIR}/.env"
  ssh "$REMOTE_HOST" "chmod 600 ${REMOTE_DOCO_DIR}/.env"
fi

# Stage 4: Prepare host data dirs and launch doco-cd on remote VM
echo ""
echo "[STAGE 4/4] Create /opt/dristi/data/$ENV_NAME and launch doco-cd on $REMOTE_HOST"
run_cmd ssh "$REMOTE_HOST" "mkdir -p /opt/dristi/data/${ENV_NAME}/${VM_ROLE} /opt/dristi/data/${ENV_NAME}/doco-cd && cd ${REMOTE_DOCO_DIR} && docker compose --env-file .env up -d && docker compose ps"

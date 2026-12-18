#!/usr/bin/env bash
set -euo pipefail

# Remote-bootstrap a Dristi Docker VM from your admin machine over SSH:
#   (Prerequisites: Docker, sops, and age installed via dristi-devops Ansible)
#   Stage 1: Copy SOPS age key to remote VM (/etc/dristi/sops.txt, chmod 600)
#   Stage 2: (Optional, SSH repo URLs only) Copy GitHub SSH key & known_hosts
#   Stage 3: Copy doco-cd compose file & .env (with GitHub PAT) to /opt/dristi/doco-cd/ on remote VM
#   Stage 4: Create /opt/dristi/data/<env>/ dirs and launch doco-cd on remote VM
#
# Usage:
#   ./ops/doco-cd/bootstrap-vm.sh [options] [staging|production] [server1|server2|storage] [user@vm-ip] [path-to-sops-key]
#
# Options:
#   --env <staging|production>         Target environment
#   --role <server1|server2|storage>   Target VM role
#   --host <user@vm-ip>                SSH target (e.g. ubuntu@10.31.147.173)
#   --sops-key <path>                  Local SOPS age key file (default: ~/.config/sops/age/dristi.txt)
#   --git-token <token>                GitHub PAT for HTTPS cloning (optional if set in env/<env>.env)
#   --ssh-key <path>                   Local GitHub SSH private key (only needed for SSH repo URLs)
#   --identity <path>                  Local SSH private key for logging into the remote VM (optional)
#   --ssh-port <port>                  Remote SSH port (optional; defaults to ~/.ssh/config or 22)
#   --branch <branch>                  Git branch for doco-cd to track (optional override)
#   --password <password>              Remote VM password for both SSH and sudo (optional; prompted if omitted)
#   --sudo-password <password>         Alias for --password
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
DEFAULT_SSH_PORT="${DEFAULT_SSH_PORT:-}"
DEFAULT_STAGING_BRANCH="${DEFAULT_STAGING_BRANCH:-release/rc1-deployment}"
DEFAULT_PRODUCTION_BRANCH="${DEFAULT_PRODUCTION_BRANCH:-main}"
REMOTE_DOCO_DIR="${REMOTE_DOCO_DIR:-/opt/dristi/doco-cd}"
REMOTE_SOPS_DEST="${REMOTE_SOPS_DEST:-/etc/dristi/sops.txt}"
GIT_REPO_URL="${GIT_REPO_URL:-https://github.com/pucardotorg/dristi-be.git}"
GIT_ACCESS_TOKEN="${GIT_ACCESS_TOKEN:-}"
TZ="${TZ:-Asia/Kolkata}"
LOG_LEVEL="${LOG_LEVEL:-info}"
POLL_INTERVAL="${POLL_INTERVAL:-60}"
# Set REMOTE_PASSWORD here (or via env/--password) to use one password for both SSH and sudo (do NOT commit real passwords)
REMOTE_PASSWORD="${REMOTE_PASSWORD:-${REMOTE_SUDO_PASSWORD:-Cloud@2026!@#}}"
REMOTE_SUDO_PASSWORD="$REMOTE_PASSWORD"

DRY_RUN="${DRY_RUN:-false}"
DRY_RUN_SET=false
AUTO_YES="${AUTO_YES:-false}"
ENV_NAME=""
VM_ROLE=""
REMOTE_HOST=""
SOPS_SRC=""
SSH_KEY_SRC=""
SSH_IDENTITY=""
SSH_PORT="${SSH_PORT:-}"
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
    --git-token)
      GIT_ACCESS_TOKEN="${2:?Missing value for --git-token}"
      shift 2
      ;;
    --ssh-key)
      SSH_KEY_SRC="${2:?Missing value for --ssh-key}"
      shift 2
      ;;
    --identity|-i)
      SSH_IDENTITY="${2:?Missing value for --identity}"
      shift 2
      ;;
    --ssh-port)
      SSH_PORT="${2:?Missing value for --ssh-port}"
      shift 2
      ;;
    --branch)
      BRANCH_ARG="${2:?Missing value for --branch}"
      shift 2
      ;;
    --password|--sudo-password)
      REMOTE_PASSWORD="${2:?Missing value for $1}"
      REMOTE_SUDO_PASSWORD="$REMOTE_PASSWORD"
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

select_from_menu() {
  local var_name="$1"
  local title="$2"
  local default_idx="$3"
  shift 3
  local options=("$@")
  local i choice

  echo ""
  echo "$title"
  for i in "${!options[@]}"; do
    local num=$((i + 1))
    local label="${options[$i]}"
    if [[ "$num" -eq "$default_idx" ]]; then
      echo "  $num) $label (default)"
    else
      echo "  $num) $label"
    fi
  done

  while true; do
    read -r -p "Select option [$default_idx]: " choice
    choice="${choice:-$default_idx}"
    if [[ "$choice" =~ ^[0-9]+$ ]] && (( choice >= 1 && choice <= ${#options[@]} )); then
      printf -v "$var_name" '%s' "${options[$((choice - 1))]%% *}"
      return 0
    fi
    # Also allow typing the name directly (e.g. "staging", "server1")
    for opt in "${options[@]}"; do
      local key="${opt%% *}"
      if [[ "$choice" == "$key" ]]; then
        printf -v "$var_name" '%s' "$key"
        return 0
      fi
    done
    echo "Invalid selection '$choice'. Enter 1-${#options[@]}." >&2
  done
}

if [[ -n "$ENV_NAME" && ! "$ENV_NAME" =~ ^(staging|production)$ ]]; then
  echo "Invalid environment '$ENV_NAME'. Must be 'staging' or 'production'." >&2
  ENV_NAME=""
fi
if [[ -z "$ENV_NAME" ]]; then
  default_env_idx=1
  [[ "$DEFAULT_ENV" == "production" ]] && default_env_idx=2
  select_from_menu ENV_NAME "Select Target Environment:" "$default_env_idx" \
    "staging" \
    "production"
fi

if [[ -n "$VM_ROLE" && ! "$VM_ROLE" =~ ^(server1|server2|storage)$ ]]; then
  echo "Invalid VM role '$VM_ROLE'. Must be 'server1', 'server2', or 'storage'." >&2
  VM_ROLE=""
fi
if [[ -z "$VM_ROLE" ]]; then
  default_role_idx=3
  case "$DEFAULT_ROLE" in
    server1) default_role_idx=1 ;;
    server2) default_role_idx=2 ;;
    storage) default_role_idx=3 ;;
  esac
  select_from_menu VM_ROLE "Select Target VM Role:" "$default_role_idx" \
    "server1  - App Server 1 (Frontend)" \
    "server2  - App Server 2 (Backend / DB / Redis)" \
    "storage  - Storage VM (RustFS)"
fi

while [[ -z "$REMOTE_HOST" ]]; do
  prompt_if_empty REMOTE_HOST "Remote SSH target (e.g. ubuntu@xx.xx.xx.xx)" "$DEFAULT_REMOTE_HOST"
done

prompt_if_empty SOPS_SRC "Path to local SOPS age key" "$DEFAULT_SOPS_KEY"
if [[ "$GIT_REPO_URL" != https://* ]]; then
  prompt_if_empty SSH_KEY_SRC "Path to local GitHub SSH private key" "$DEFAULT_SSH_KEY"
fi
if [[ -z "$SSH_PORT" && "$AUTO_YES" == "false" ]]; then
  read -r -p "SSH port (leave empty for ~/.ssh/config or 22) [${DEFAULT_SSH_PORT}]: " input_port
  SSH_PORT="${input_port:-$DEFAULT_SSH_PORT}"
fi

SSH_OPTS=()
SCP_OPTS=()
if [[ -n "$SSH_IDENTITY" ]]; then
  SSH_IDENTITY="${SSH_IDENTITY/#\~/$HOME}"
  SSH_OPTS+=(-i "$SSH_IDENTITY")
  SCP_OPTS+=(-i "$SSH_IDENTITY")
fi
if [[ -n "$SSH_PORT" ]]; then
  SSH_OPTS+=(-p "$SSH_PORT")
  SCP_OPTS+=(-P "$SSH_PORT")
fi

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

if [[ -z "$REMOTE_PASSWORD" && "$DRY_RUN" == "false" && "$AUTO_YES" == "false" ]]; then
  read -r -s -p "Remote VM password (used for SSH & sudo; leave empty for key/passwordless): " REMOTE_PASSWORD
  echo ""
fi
REMOTE_SUDO_PASSWORD="$REMOTE_PASSWORD"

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

run_remote_sudo() {
  local remote_cmd="$1"
  if [[ "$DRY_RUN" == "true" ]]; then
    printf '[DRY-RUN] ssh %s %s sudo %s\n' "${SSH_OPTS[*]}" "$REMOTE_HOST" "$remote_cmd"
  elif [[ -n "$REMOTE_SUDO_PASSWORD" ]]; then
    printf '%s\n' "$REMOTE_SUDO_PASSWORD" | ssh "${SSH_OPTS[@]}" "$REMOTE_HOST" "sudo -S -p '' bash -c $(printf '%q' "$remote_cmd")"
  else
    ssh "${SSH_OPTS[@]}" "$REMOTE_HOST" "sudo bash -c $(printf '%q' "$remote_cmd")"
  fi
}

echo "============================================================"
echo " Dristi Remote VM Bootstrap Plan"
echo "============================================================"
echo " Target VM   : $REMOTE_HOST${SSH_PORT:+ (port: $SSH_PORT)}"
echo " Environment : $ENV_NAME (branch: $BRANCH)"
echo " VM Role     : $VM_ROLE"
echo " SOPS key    : $SOPS_SRC -> $REMOTE_HOST:$REMOTE_SOPS_DEST"
if [[ -n "$SSH_KEY_SRC" ]]; then
  echo " SSH key     : $SSH_KEY_SRC -> $REMOTE_HOST:~/.ssh/id_ed25519"
fi
echo " Git URL     : $GIT_REPO_URL"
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
TMP_ENV=""
ASKPASS_SCRIPT=""
cleanup() {
  rm -f "$TMP_ENV" "$ASKPASS_SCRIPT"
}
trap cleanup EXIT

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
  if [[ -n "$SSH_KEY_SRC" && ! -f "$SSH_KEY_SRC" ]]; then
    echo "ERROR: Local GitHub SSH key not found at '$SSH_KEY_SRC'" >&2
    exit 1
  fi

  # Reuse a persistent multiplexed SSH connection so password is not re-prompted across runs
  SSH_CTRL_PATH="/tmp/dristi-ssh-ctrl-${REMOTE_HOST//[^a-zA-Z0-9._-]/_}-${SSH_PORT:-default}"
  if ssh "${SSH_OPTS[@]}" -S "$SSH_CTRL_PATH" -O check "$REMOTE_HOST" >/dev/null 2>&1; then
    echo "Reusing existing SSH connection to $REMOTE_HOST"
  else
    rm -f "$SSH_CTRL_PATH"
    NEED_AUTH_SETUP=false
    if ! ssh "${SSH_OPTS[@]}" -o BatchMode=yes -o ConnectTimeout=5 "$REMOTE_HOST" true >/dev/null 2>&1; then
      NEED_AUTH_SETUP=true
    fi
    echo "Opening SSH connection to $REMOTE_HOST..."
    if [[ -n "$REMOTE_PASSWORD" ]]; then
      if command -v sshpass >/dev/null 2>&1; then
        SSHPASS="$REMOTE_PASSWORD" sshpass -e ssh "${SSH_OPTS[@]}" -M -S "$SSH_CTRL_PATH" -o ControlPersist=10m -fN "$REMOTE_HOST"
      else
        ASKPASS_SCRIPT="$(mktemp /tmp/dristi-askpass-XXXXXX)"
        chmod 700 "$ASKPASS_SCRIPT"
        cat > "$ASKPASS_SCRIPT" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$DRISTI_SSH_PASS"
EOF
        DRISTI_SSH_PASS="$REMOTE_PASSWORD" SSH_ASKPASS="$ASKPASS_SCRIPT" SSH_ASKPASS_REQUIRE=force DISPLAY="${DISPLAY:-:0}" \
          ssh "${SSH_OPTS[@]}" -M -S "$SSH_CTRL_PATH" -o ControlPersist=10m -fN "$REMOTE_HOST"
        rm -f "$ASKPASS_SCRIPT"
        ASKPASS_SCRIPT=""
      fi
    else
      ssh "${SSH_OPTS[@]}" -M -S "$SSH_CTRL_PATH" -o ControlPersist=10m -fN "$REMOTE_HOST"
    fi
    if [[ "$NEED_AUTH_SETUP" == "true" && "$AUTO_YES" == "false" ]]; then
      PUB_KEY=""
      for candidate in "${SSH_IDENTITY:+$SSH_IDENTITY.pub}" "$HOME/.ssh/id_ed25519.pub" "$HOME/.ssh/id_rsa.pub"; do
        if [[ -n "$candidate" && -f "$candidate" ]]; then
          PUB_KEY="$candidate"
          break
        fi
      done
      if [[ -n "$PUB_KEY" ]]; then
        read -r -p "Install $PUB_KEY on $REMOTE_HOST so future runs don't ask for SSH password? [Y/n]: " COPY_KEY_REPLY
        if [[ ! "$COPY_KEY_REPLY" =~ ^[Nn]$ ]]; then
          ssh "${SSH_OPTS[@]}" -S "$SSH_CTRL_PATH" "$REMOTE_HOST" "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && sort -u -o ~/.ssh/authorized_keys ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys" < "$PUB_KEY"
          echo "Installed $PUB_KEY to $REMOTE_HOST:~/.ssh/authorized_keys"
        fi
      fi
    fi
  fi
  SSH_OPTS+=(-o "ControlPath=$SSH_CTRL_PATH")
  SCP_OPTS+=(-o "ControlPath=$SSH_CTRL_PATH")
else
  AGE_KEY="<AGE_KEY_FROM_LOCAL_SOPS_FILE>"
fi

# Stage 1: Copy SOPS age key to remote VM (/etc/dristi/sops.txt)
echo ""
echo "[STAGE 1/4] Copy SOPS age key to $REMOTE_HOST:$REMOTE_SOPS_DEST"
run_cmd scp "${SCP_OPTS[@]}" "$SOPS_SRC" "${REMOTE_HOST}:/tmp/dristi-sops.txt"
run_remote_sudo "mkdir -p /etc/dristi && mv /tmp/dristi-sops.txt '$REMOTE_SOPS_DEST' && chown \${SUDO_UID}:\${SUDO_GID} '$REMOTE_SOPS_DEST' && chmod 600 '$REMOTE_SOPS_DEST'"

# Stage 2: Copy GitHub SSH key & configure known_hosts on remote VM (only if SSH key is configured)
echo ""
if [[ -n "$SSH_KEY_SRC" ]]; then
  echo "[STAGE 2/4] Copy GitHub SSH key and configure known_hosts on $REMOTE_HOST"
  run_cmd ssh "${SSH_OPTS[@]}" "$REMOTE_HOST" "mkdir -p ~/.ssh && chmod 700 ~/.ssh && ssh-keyscan -H github.com >> ~/.ssh/known_hosts 2>/dev/null || true && sort -u -o ~/.ssh/known_hosts ~/.ssh/known_hosts"
  run_cmd scp "${SCP_OPTS[@]}" "$SSH_KEY_SRC" "${REMOTE_HOST}:~/.ssh/id_ed25519"
  run_cmd ssh "${SSH_OPTS[@]}" "$REMOTE_HOST" "chmod 600 ~/.ssh/id_ed25519"
else
  echo "[STAGE 2/4] Skipping GitHub SSH key setup (using HTTPS)"
fi

# Stage 3: Copy doco-cd compose file & build .env on remote VM
echo ""
echo "[STAGE 3/4] Copy doco-cd compose file and .env to $REMOTE_HOST:$REMOTE_DOCO_DIR"
run_remote_sudo "mkdir -p '$REMOTE_DOCO_DIR' && chown -R \${SUDO_UID}:\${SUDO_GID} /opt/dristi"
run_cmd scp "${SCP_OPTS[@]}" "$LOCAL_DOCO_COMPOSE" "${REMOTE_HOST}:${REMOTE_DOCO_DIR}/docker-compose.yml"

if [[ "$DRY_RUN" == "true" ]]; then
  if [[ -f "$LOCAL_DOCO_ENV" ]] && grep -q "ENC\[" "$LOCAL_DOCO_ENV"; then
    echo "[DRY-RUN] SOPS_AGE_KEY_FILE=\"$SOPS_SRC\" sops -d \"$LOCAL_DOCO_ENV\" > /tmp/dococd.env"
  else
    echo "[DRY-RUN] cp \"$LOCAL_DOCO_ENV\" /tmp/dococd.env"
  fi
  echo "[DRY-RUN] Append ENV_NAME=$ENV_NAME, SOPS_AGE_KEY=..., and SSH_PRIVATE_KEY=... to /tmp/dococd.env"
  echo "[DRY-RUN] scp /tmp/dococd.env ${REMOTE_HOST}:${REMOTE_DOCO_DIR}/.env && rm -f /tmp/dococd.env"
  echo "[DRY-RUN] ssh ${REMOTE_HOST} \"chmod 600 ${REMOTE_DOCO_DIR}/.env\""
else
  TMP_ENV="$(mktemp)"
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
  if [[ "$GIT_REPO_URL" == https://* && -z "$SSH_KEY_SRC" ]]; then
    if grep -q '^GIT_REPO_URL=' "$TMP_ENV"; then
      sed -i "s|^GIT_REPO_URL=.*|GIT_REPO_URL=${GIT_REPO_URL}|" "$TMP_ENV"
    else
      printf "GIT_REPO_URL=%s\n" "$GIT_REPO_URL" >> "$TMP_ENV"
    fi
  fi
  printf "SOPS_AGE_KEY=%s\n" "$AGE_KEY" >> "$TMP_ENV"
  if [[ -n "$GIT_ACCESS_TOKEN" ]]; then
    if grep -q '^GIT_ACCESS_TOKEN=' "$TMP_ENV"; then
      sed -i "s|^GIT_ACCESS_TOKEN=.*|GIT_ACCESS_TOKEN=${GIT_ACCESS_TOKEN}|" "$TMP_ENV"
    else
      printf "GIT_ACCESS_TOKEN=%s\n" "$GIT_ACCESS_TOKEN" >> "$TMP_ENV"
    fi
  elif ! grep -qE '^GIT_ACCESS_TOKEN=.+' "$TMP_ENV" && [[ "$AUTO_YES" == "false" && "$GIT_REPO_URL" == https://* ]]; then
    read -r -s -p "GitHub PAT for HTTPS clone (leave empty if repo is public): " INPUT_GIT_TOKEN
    echo ""
    if [[ -n "$INPUT_GIT_TOKEN" ]]; then
      if grep -q '^GIT_ACCESS_TOKEN=' "$TMP_ENV"; then
        sed -i "s|^GIT_ACCESS_TOKEN=.*|GIT_ACCESS_TOKEN=${INPUT_GIT_TOKEN}|" "$TMP_ENV"
      else
        printf "GIT_ACCESS_TOKEN=%s\n" "$INPUT_GIT_TOKEN" >> "$TMP_ENV"
      fi
    fi
  fi
  if [[ -n "$SSH_KEY_SRC" ]] && ! grep -q '^SSH_PRIVATE_KEY=' "$TMP_ENV"; then
    SSH_PRIVATE_KEY_ESCAPED="$(awk '{printf "%s\\n", $0}' "$SSH_KEY_SRC")"
    printf 'SSH_PRIVATE_KEY="%s"\n' "$SSH_PRIVATE_KEY_ESCAPED" >> "$TMP_ENV"
  fi
  scp "${SCP_OPTS[@]}" "$TMP_ENV" "${REMOTE_HOST}:${REMOTE_DOCO_DIR}/.env"
  ssh "${SSH_OPTS[@]}" "$REMOTE_HOST" "chmod 600 ${REMOTE_DOCO_DIR}/.env"
fi

# Stage 4: Prepare host data dirs and launch doco-cd on remote VM
HOST_DATA_DIR="/var/dristi"
if [[ "$VM_ROLE" == "storage" ]]; then
  HOST_DATA_DIR="/data/dristi"
fi
echo ""
echo "[STAGE 4/4] Create ${HOST_DATA_DIR}/$ENV_NAME and launch doco-cd on $REMOTE_HOST"
run_remote_sudo "mkdir -p ${HOST_DATA_DIR}/${ENV_NAME}/${VM_ROLE} ${HOST_DATA_DIR}/${ENV_NAME}/doco-cd && chown -R \${SUDO_UID}:\${SUDO_GID} ${HOST_DATA_DIR}"
run_cmd ssh "${SSH_OPTS[@]}" "$REMOTE_HOST" "cd ${REMOTE_DOCO_DIR} && docker compose --env-file .env up -d && docker compose ps"

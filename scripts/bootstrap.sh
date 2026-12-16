#!/usr/bin/env bash
# RecapForge host bootstrap — idempotent. Safe to re-run.
#
#   scripts/bootstrap.sh               install system deps, fonts, start services, verify
#   scripts/bootstrap.sh --check-only  run verification only (no sudo, no changes)
#
# Exits non-zero if any required check fails.
set -Eeuo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FONT_DIR="$REPO_ROOT/assets/fonts"
FONT_SELECTION_FILE="$FONT_DIR/selected-font.txt"
FONTCONFIG_CONF="${XDG_CONFIG_HOME:-$HOME/.config}/fontconfig/conf.d/60-recapforge.conf"

# Pyidaungsu 2.5.3 from MCF's repository, pinned to a commit and verified by sha256.
PYI_COMMIT="ff1cd8dfe8c451244329d7a6181c83e769226cac"
PYI_BASE="https://raw.githubusercontent.com/mcfnlp/Pyidaungsu/${PYI_COMMIT}/Pyidaungsu2.5.3/Release"
declare -A PYI_SHA256=(
  ["Pyidaungsu-2.5.3_Regular.ttf"]="df7106c15da76f6a24c10821b43da51f54961f6bc6791fb1fcf21c6c60bb2e10"
  ["Pyidaungsu-2.5.3_Bold.ttf"]="6fd7f1d3f70c5cb9f663d46d7a940e18c2e9247acbed70ac8612239621586d8b"
)

APT_PACKAGES=(
  build-essential git curl pkg-config
  python3.12 python3.12-venv python3.12-dev
  ffmpeg
  postgresql postgresql-contrib
  redis-server
  libpq-dev libgl1 libglib2.0-0
  fonts-sil-padauk fonts-noto-core
)
REQUIRED_NODE_MAJOR=22

CHECK_ONLY=0
[[ "${1:-}" == "--check-only" ]] && CHECK_ONLY=1

log()  { printf '\033[1;34m[bootstrap]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[bootstrap] WARN:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[bootstrap] FATAL:\033[0m %s\n' "$*" >&2; exit 1; }

# --------------------------------------------------------------------------- install

install_apt() {
  log "Installing system packages (sudo)"
  sudo apt update
  sudo apt install -y "${APT_PACKAGES[@]}"
}

start_services() {
  log "Enabling and starting postgresql and redis-server"
  sudo systemctl enable --now postgresql
  sudo systemctl enable --now redis-server
}

install_node() {
  local major=""
  command -v node >/dev/null && major="$(node -p 'process.versions.node.split(".")[0]')"
  if [[ "$major" == "$REQUIRED_NODE_MAJOR" ]]; then
    log "Node $REQUIRED_NODE_MAJOR already active"
    return
  fi
  local nvm_sh="${NVM_DIR:-$HOME/.nvm}/nvm.sh"
  if [[ -s "$nvm_sh" ]]; then
    log "Installing Node $REQUIRED_NODE_MAJOR via nvm (current: ${major:-none})"
    # nvm is not written for `set -u`
    set +u
    # shellcheck disable=SC1090
    source "$nvm_sh"
    nvm install "$REQUIRED_NODE_MAJOR"
    set -u
    log "Node $REQUIRED_NODE_MAJOR installed. Activate it in your shell: nvm use $REQUIRED_NODE_MAJOR (or: nvm alias default $REQUIRED_NODE_MAJOR)"
  else
    warn "Node $REQUIRED_NODE_MAJOR not found and nvm is not installed; install Node $REQUIRED_NODE_MAJOR manually"
  fi
}

sha256_ok() { [[ -f "$1" ]] && [[ "$(sha256sum "$1" | cut -d' ' -f1)" == "$2" ]]; }

install_fonts() {
  mkdir -p "$FONT_DIR"
  local ok=1 f
  for f in "${!PYI_SHA256[@]}"; do
    if sha256_ok "$FONT_DIR/$f" "${PYI_SHA256[$f]}"; then
      log "Font present and verified: $f"
      continue
    fi
    log "Downloading $f"
    local tmp; tmp="$(mktemp)"
    if curl -fsSL --retry 3 -o "$tmp" "$PYI_BASE/$f" && sha256_ok "$tmp" "${PYI_SHA256[$f]}"; then
      install -m 0644 "$tmp" "$FONT_DIR/$f"
    else
      warn "Could not fetch or verify $f"
      ok=0
    fi
    rm -f "$tmp"
  done

  # Register assets/fonts with fontconfig (user scope, no sudo).
  mkdir -p "$(dirname "$FONTCONFIG_CONF")"
  cat >"$FONTCONFIG_CONF" <<EOF
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<!-- Written by RecapForge scripts/bootstrap.sh -->
<fontconfig>
  <dir>$FONT_DIR</dir>
</fontconfig>
EOF
  fc-cache -f "$FONT_DIR" >/dev/null

  if [[ $ok -eq 1 ]] && fc-list :lang=my family | grep -q '^Pyidaungsu'; then
    echo "Pyidaungsu" >"$FONT_SELECTION_FILE"
    log "Subtitle font: Pyidaungsu"
  else
    echo "Padauk" >"$FONT_SELECTION_FILE"
    warn "FONT SUBSTITUTION: Pyidaungsu unavailable; subtitle font set to Padauk (recorded in $FONT_SELECTION_FILE)"
  fi
}

# --------------------------------------------------------------------------- verify

FAILED=()
pass() { printf '  \033[32mPASS\033[0m %s\n' "$1"; }
fail() { printf '  \033[31mFAIL\033[0m %s\n' "$1"; FAILED+=("$1"); }
info() { printf '  \033[36mINFO\033[0m %s\n' "$1"; }

check() { # check "<label>" <command...>
  local label="$1"; shift
  if "$@" >/dev/null 2>&1; then pass "$label"; else fail "$label"; fi
}

verify() {
  log "Verification"
  check "python3.12 with venv module"        python3.12 -c 'import venv, ensurepip'
  check "ffmpeg subtitles filter (libass)"   bash -c "ffmpeg -hide_banner -filters 2>/dev/null | grep -E '^ .*subtitles'"
  check "ffmpeg libx264 encoder"             bash -c "ffmpeg -hide_banner -encoders 2>/dev/null | grep libx264"
  check "ffprobe present"                    ffprobe -version
  check "fc-list :lang=my lists >=1 font"    bash -c "[ -n \"\$(fc-list :lang=my)\" ]"

  local selected=""
  [[ -f "$FONT_SELECTION_FILE" ]] && selected="$(<"$FONT_SELECTION_FILE")"
  if [[ -n "$selected" ]] && fc-list :lang=my family | grep -q "^$selected"; then
    pass "selected subtitle font '$selected' has Myanmar coverage"
    [[ "$selected" != "Pyidaungsu" ]] && warn "Rendering with fallback font $selected, not Pyidaungsu"
  else
    fail "selected subtitle font '${selected:-<none>}' has Myanmar coverage"
  fi

  check "libpq-dev (pg_config)"              pg_config --version
  check "Postgres accepts connections"       pg_isready -h localhost -p 5432
  check "Redis accepts connections"          bash -c "[ \"\$(redis-cli -h localhost -p 6379 ping)\" = PONG ]"

  local node_major=""
  command -v node >/dev/null && node_major="$(node -p 'process.versions.node.split(".")[0]')"
  if [[ "$node_major" == "$REQUIRED_NODE_MAJOR" ]]; then
    pass "node $REQUIRED_NODE_MAJOR active"
  else
    fail "node $REQUIRED_NODE_MAJOR active (found: ${node_major:-none})"
  fi

  # GPU is optional: report only.
  if command -v nvidia-smi >/dev/null && nvidia-smi >/dev/null 2>&1; then
    info "NVIDIA GPU: $(nvidia-smi --query-gpu=name,compute_cap,memory.total,driver_version --format=csv,noheader)"
  else
    info "No NVIDIA GPU detected; ASR will run on CPU"
  fi
  info "Myanmar fonts:"
  fc-list :lang=my family style | sort -u | sed 's/^/         /'

  if ((${#FAILED[@]})); then
    printf '\n'
    die "${#FAILED[@]} check(s) failed: $(IFS=';'; echo "${FAILED[*]}")"
  fi
  log "All checks passed"
}

# --------------------------------------------------------------------------- main

if [[ $CHECK_ONLY -eq 0 ]]; then
  install_apt
  start_services
  install_node
  install_fonts
fi
verify

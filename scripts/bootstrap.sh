#!/usr/bin/env bash
# RecapForge bootstrap — idempotent. Safe to re-run.
#
#   scripts/bootstrap.sh               install deps, fonts, start services, verify
#   scripts/bootstrap.sh --check-only  run verification only (no sudo, no changes)
#   scripts/bootstrap.sh --fonts-only  fetch/verify/register subtitle fonts only (used by the Dockerfile)
#
# Platforms:
#   ubuntu     Ubuntu 22.04/24.04 host: apt + systemd Postgres/Redis
#   macos      macOS host: Homebrew tools; Postgres/Redis run in Docker (compose.yaml)
#   container  inside the RecapForge image (RECAPFORGE_IN_CONTAINER=1): checks only
#
# Postgres/Redis are reached at $PGHOST:$PGPORT and $REDIS_HOST:$REDIS_PORT
# (default localhost:5432 / localhost:6379).
#
# Written for bash 3.2 so it runs with macOS's /bin/bash: no associative arrays.
# Exits non-zero if any required check fails.
set -Eeuo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FONT_DIR="${RECAPFORGE_FONT_DIR:-$REPO_ROOT/assets/fonts}"
FONT_SELECTION_FILE="$FONT_DIR/selected-font.txt"
FONTCONFIG_CONF="${XDG_CONFIG_HOME:-$HOME/.config}/fontconfig/conf.d/60-recapforge.conf"

PGHOST="${PGHOST:-localhost}"
PGPORT="${PGPORT:-5432}"
REDIS_HOST="${REDIS_HOST:-localhost}"
REDIS_PORT="${REDIS_PORT:-6379}"

# Pyidaungsu 2.5.3 from MCF's repository, pinned to a commit and verified by sha256.
PYI_COMMIT="ff1cd8dfe8c451244329d7a6181c83e769226cac"
PYI_BASE="https://raw.githubusercontent.com/mcfnlp/Pyidaungsu/${PYI_COMMIT}/Pyidaungsu2.5.3/Release"
PYI_FILES=(
  "Pyidaungsu-2.5.3_Regular.ttf"
  "Pyidaungsu-2.5.3_Bold.ttf"
)
PYI_SHA256=(
  "df7106c15da76f6a24c10821b43da51f54961f6bc6791fb1fcf21c6c60bb2e10"
  "6fd7f1d3f70c5cb9f663d46d7a940e18c2e9247acbed70ac8612239621586d8b"
)

APT_PACKAGES=(
  build-essential git curl pkg-config
  python3.12 python3.12-venv python3.12-dev
  ffmpeg
  postgresql postgresql-contrib
  redis-server
  libpq-dev libgl1 libglib2.0-0
  libicu-dev
  fonts-sil-padauk fonts-noto-core
)

# macOS: the plain `ffmpeg` formula has no libass, so use `ffmpeg-full`.
# ffmpeg-full and libpq are keg-only; their bin dirs are put on PATH below.
BREW_KEGS=(ffmpeg-full libpq)
BREW_FORMULAE=(git curl pkgconf python@3.12 icu4c fontconfig "${BREW_KEGS[@]}")
BREW_CASKS=(font-padauk)

REQUIRED_NODE_MAJOR=22

MODE=all
case "${1:-}" in
  "")            ;;
  --check-only)  MODE=check ;;
  --fonts-only)  MODE=fonts ;;
  *) echo "usage: $0 [--check-only|--fonts-only]" >&2; exit 2 ;;
esac

log()  { printf '\033[1;34m[bootstrap]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[bootstrap] WARN:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[bootstrap] FATAL:\033[0m %s\n' "$*" >&2; exit 1; }

# --------------------------------------------------------------------------- platform

if [[ "${RECAPFORGE_IN_CONTAINER:-0}" == 1 ]]; then
  PLATFORM=container
else
  case "$(uname -s)" in
    Darwin) PLATFORM=macos ;;
    Linux)
      command -v apt >/dev/null || die "Only Ubuntu (apt) is supported on Linux"
      PLATFORM=ubuntu ;;
    *) die "Unsupported OS: $(uname -s)" ;;
  esac
fi

if [[ $PLATFORM == macos ]]; then
  command -v brew >/dev/null || die "Homebrew is required on macOS: https://brew.sh"
  BREW_PREFIX="$(brew --prefix)"
fi

add_keg_paths() { # keg-only formulae: use them here without touching the user's links
  [[ $PLATFORM == macos ]] || return 0
  local keg
  for keg in "${BREW_KEGS[@]}"; do
    case ":$PATH:" in
      *":$BREW_PREFIX/opt/$keg/bin:"*) ;;
      *) [[ -d "$BREW_PREFIX/opt/$keg/bin" ]] && PATH="$BREW_PREFIX/opt/$keg/bin:$PATH" ;;
    esac
  done
  export PATH
}
add_keg_paths

# --------------------------------------------------------------------------- install

install_packages() {
  case $PLATFORM in
    ubuntu)
      log "Installing system packages (sudo)"
      sudo apt update
      sudo apt install -y "${APT_PACKAGES[@]}"
      ;;
    macos)
      log "Installing Homebrew packages"
      brew install "${BREW_FORMULAE[@]}"
      brew install --cask "${BREW_CASKS[@]}"
      add_keg_paths
      ;;
  esac
}

start_services() {
  case $PLATFORM in
    ubuntu)
      log "Enabling and starting postgresql and redis-server"
      sudo systemctl enable --now postgresql
      sudo systemctl enable --now redis-server
      ;;
    macos)
      if command -v docker >/dev/null && docker info >/dev/null 2>&1; then
        log "Starting Postgres and Redis containers (docker compose up -d db redis)"
        docker compose -f "$REPO_ROOT/compose.yaml" up -d --wait db redis
      else
        warn "Docker is not running; start Docker Desktop, then: docker compose up -d db redis"
      fi
      ;;
  esac
}

install_node() {
  local major=""
  command -v node >/dev/null && major="$(node -p 'process.versions.node.split(".")[0]')"
  if [[ "$major" == "$REQUIRED_NODE_MAJOR" ]]; then
    log "Node $REQUIRED_NODE_MAJOR already active"
    return
  fi
  local nvm_sh="${NVM_DIR:-$HOME/.nvm}/nvm.sh"
  if [[ ! -s "$nvm_sh" && $PLATFORM == macos ]]; then nvm_sh="$BREW_PREFIX/opt/nvm/nvm.sh"; fi
  if [[ -s "$nvm_sh" ]]; then
    log "Installing Node $REQUIRED_NODE_MAJOR via nvm (current: ${major:-none})"
    # nvm is not written for `set -u`
    set +u
    export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
    # shellcheck disable=SC1090
    source "$nvm_sh"
    nvm install "$REQUIRED_NODE_MAJOR"
    set -u
    log "Node $REQUIRED_NODE_MAJOR installed. Activate it in your shell: nvm use $REQUIRED_NODE_MAJOR (or: nvm alias default $REQUIRED_NODE_MAJOR)"
  else
    warn "Node $REQUIRED_NODE_MAJOR not found and nvm is not installed; install Node $REQUIRED_NODE_MAJOR manually"
  fi
}

sha256_of() {
  if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1
  else shasum -a 256 "$1" | cut -d' ' -f1
  fi
}
sha256_ok() { [[ -f "$1" ]] && [[ "$(sha256_of "$1")" == "$2" ]]; }

install_fonts() {
  mkdir -p "$FONT_DIR"
  local ok=1 i f sum
  for i in "${!PYI_FILES[@]}"; do
    f="${PYI_FILES[$i]}"; sum="${PYI_SHA256[$i]}"
    if sha256_ok "$FONT_DIR/$f" "$sum"; then
      log "Font present and verified: $f"
      continue
    fi
    log "Downloading $f"
    local tmp; tmp="$(mktemp)"
    if curl -fsSL --retry 3 -o "$tmp" "$PYI_BASE/$f" && sha256_ok "$tmp" "$sum"; then
      install -m 0644 "$tmp" "$FONT_DIR/$f"
    else
      warn "Could not fetch or verify $f"
      ok=0
    fi
    rm -f "$tmp"
  done

  # Register the font dir with fontconfig (user scope, no sudo).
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

redis_ping() { # plain bash, so no redis-cli is needed on the host
  local reply
  exec 3<>"/dev/tcp/$REDIS_HOST/$REDIS_PORT" || return 1
  printf 'PING\r\n' >&3
  IFS= read -r -t 3 reply <&3 || true
  exec 3<&- 3>&-
  [[ "$reply" == "+PONG"* ]]
}

verify() {
  log "Verification ($PLATFORM)"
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

  check "libpq (pg_config)"                  pg_config --version
  check "Postgres accepts connections ($PGHOST:$PGPORT)"   pg_isready -h "$PGHOST" -p "$PGPORT"
  check "Redis accepts connections ($REDIS_HOST:$REDIS_PORT)" redis_ping

  # The frontend toolchain lives on the host, not in the image.
  if [[ $PLATFORM != container ]]; then
    local node_major=""
    command -v node >/dev/null && node_major="$(node -p 'process.versions.node.split(".")[0]')"
    if [[ "$node_major" == "$REQUIRED_NODE_MAJOR" ]]; then
      pass "node $REQUIRED_NODE_MAJOR active"
    else
      fail "node $REQUIRED_NODE_MAJOR active (found: ${node_major:-none})"
    fi
  fi

  # GPU is optional: report only.
  if command -v nvidia-smi >/dev/null && nvidia-smi >/dev/null 2>&1; then
    info "NVIDIA GPU: $(nvidia-smi --query-gpu=name,compute_cap,memory.total,driver_version --format=csv,noheader)"
  elif [[ $PLATFORM == macos ]]; then
    info "$(sysctl -n machdep.cpu.brand_string 2>/dev/null || uname -m); faster-whisper has no GPU support on macOS, ASR will run on CPU"
  else
    info "No NVIDIA GPU detected; ASR will run on CPU"
  fi
  info "Myanmar fonts:"
  fc-list :lang=my family style | sort -u | sed 's/^/         /'

  if [[ $PLATFORM == macos ]]; then
    info "Keg-only tools used by this script. Add them to your shell profile:"
    info "  export PATH=\"$BREW_PREFIX/opt/ffmpeg-full/bin:$BREW_PREFIX/opt/libpq/bin:\$PATH\""
  fi

  if ((${#FAILED[@]})); then
    printf '\n'
    die "${#FAILED[@]} check(s) failed: $(IFS=';'; echo "${FAILED[*]}")"
  fi
  log "All checks passed"
}

# --------------------------------------------------------------------------- main

case $MODE in
  fonts) install_fonts ;;
  check) verify ;;
  all)
    if [[ $PLATFORM == container ]]; then
      die "Inside the container the image is already provisioned; use --check-only"
    fi
    install_packages
    start_services
    install_node
    install_fonts
    verify
    ;;
esac

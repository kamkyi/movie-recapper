# Shared settings for recap.sh and build-no-cache.sh (sourced, not run).
#
# The project folder may live on a drive that moves between a Mac and Ubuntu.
# Installed packages contain programs built for one system, so the Python
# environment lives on each computer's own disk, never on the shared drive.

# Python packages: one environment per computer, outside the project folder.
export UV_PROJECT_ENVIRONMENT="${RECAP_VENV:-${XDG_CACHE_HOME:-$HOME/.cache}/movie-recapper/venv-$(uname -s)-$(uname -m)}"
# Copy files instead of linking them: linking fails on exFAT and between disks.
export UV_LINK_MODE=copy

# Node packages stay in frontend/node_modules (npm needs them there).
# This file inside it records the platform and the dependency files used for the install.
NODE_MARK="frontend/node_modules/.installed-for"
NODE_SYSTEM="$(uname -s)-$(uname -m)"
node_marker() { printf '%s\n' "$NODE_SYSTEM"; cksum frontend/package.json frontend/package-lock.json; }
node_modules_ok() { [ -f "$NODE_MARK" ] && [ "$(cat "$NODE_MARK")" = "$(node_marker)" ]; }
install_node_modules() {  # install_node_modules [npm options]
  ( cd frontend && npm ci --no-fund --no-audit "$@" ) && node_marker > "$NODE_MARK"
}

# ---------------------------------------------------------------- tools
# Both scripts call these after defining say/die.

# uv: find it in the usual install folders, or install it for this user.
sys_install() {  # sys_install <apt package> [brew package]: install a system tool for a fresh computer
  if [ "$(uname -s)" = Darwin ]; then
    command -v brew >/dev/null || die "missing: $1. Install Homebrew (https://brew.sh), then: brew install ${2:-$1}"
    say "installing ${2:-$1} with Homebrew"
    brew install "${2:-$1}" || die "brew install ${2:-$1} failed"
  elif command -v apt-get >/dev/null; then
    say "installing $1 (Ubuntu asks for your password once)"
    sudo apt-get update -qq && sudo apt-get install -y "$1" || die "could not install $1: run  sudo apt install $1"
  else
    die "missing: $1 (install it with your system's package manager)"
  fi
}
ensure_ffmpeg() {
  command -v ffmpeg >/dev/null && command -v ffprobe >/dev/null && return
  sys_install ffmpeg
  command -v ffprobe >/dev/null || die "ffmpeg installed but ffprobe is missing"
}
ensure_uv() {
  command -v uv >/dev/null && return
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
  command -v uv >/dev/null && return
  command -v curl >/dev/null || sys_install curl
  say "uv not found: installing it (https://astral.sh/uv)"
  curl -LsSf https://astral.sh/uv/install.sh | sh || die "uv install failed: see https://docs.astral.sh/uv/"
  command -v uv >/dev/null || die "uv installed but not on PATH: open a new terminal and run again"
}

ensure_ollama() {
  command -v ollama >/dev/null && return
  if [ "$(uname -s)" = Darwin ]; then
    sys_install ollama
  else
    say "Ollama not found: installing it (https://ollama.com, asks for your password once)"
    curl -fsSL https://ollama.com/install.sh | sh || die "Ollama install failed: see https://ollama.com/download"
  fi
  command -v ollama >/dev/null || die "Ollama installed but not on PATH: open a new terminal and run again"
}

# models.json: which models to download, and the Python extras they need.
model_file() {
  uv run --quiet --no-project --isolated --python 3.12 python backend/recapper/services/model_file.py "$@"
}
python_extras() {  # sets EXTRA, the options for uv sync
  local list x
  list="$(model_file extras)" || die "could not read models.json (see above)"
  EXTRA=()
  for x in $list; do EXTRA+=(--extra "$x"); done
}

# node 20+: use it if present, otherwise switch to (or install) 20 with nvm.
node_major() { { node -v 2>/dev/null || true; } | sed 's/^v\([0-9]*\).*/\1/'; }
ensure_node() {
  local m; m="$(node_major)"
  [ -n "$m" ] && [ "$m" -ge 20 ] && return
  local nvm_sh="${NVM_DIR:-$HOME/.nvm}/nvm.sh"
  if [ ! -s "$nvm_sh" ]; then   # fresh computer: install nvm (no password needed), then Node 20 with it
    command -v curl >/dev/null || sys_install curl
    say "node ${m:-missing}: installing nvm (Node version manager) into ~/.nvm"
    curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | PROFILE=/dev/null bash >/dev/null \
      || die "nvm install failed: install Node 20 from https://nodejs.org"
  fi
  say "node ${m:-missing} is too old: switching to node 20 with nvm"
  set +u; . "$nvm_sh"
  nvm use 20 >/dev/null 2>&1 || nvm install 20 || { set -u; die "nvm could not install node 20"; }
  set -u
  m="$(node_major)"
  [ -n "$m" ] && [ "$m" -ge 20 ] || die "still no node 20+ after nvm (found: ${m:-none})"
  command -v npm >/dev/null || die "missing: npm (comes with node)"
}

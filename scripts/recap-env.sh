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
# This file inside it records which system installed them.
NODE_MARK="frontend/node_modules/.installed-for"
NODE_SYSTEM="$(uname -s)-$(uname -m)"
node_modules_ok() { [ -d frontend/node_modules ] && [ "$(cat "$NODE_MARK" 2>/dev/null)" = "$NODE_SYSTEM" ]; }
install_node_modules() {
  rm -rf frontend/node_modules
  ( cd frontend && npm install --no-fund --no-audit ) && echo "$NODE_SYSTEM" > "$NODE_MARK"
}

# ---------------------------------------------------------------- tools
# Both scripts call these after defining say/die.

# uv: find it in the usual install folders, or install it for this user.
ensure_uv() {
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
  command -v uv >/dev/null && return
  command -v curl >/dev/null || die "missing: uv, and curl to install it (sudo apt install curl)"
  say "uv not found: installing it (https://astral.sh/uv)"
  curl -LsSf https://astral.sh/uv/install.sh | sh || die "uv install failed: see https://docs.astral.sh/uv/"
  command -v uv >/dev/null || die "uv installed but not on PATH: open a new terminal and run again"
}

# node 20+: use it if present, otherwise switch to (or install) 20 with nvm.
node_major() { node -v 2>/dev/null | sed 's/^v\([0-9]*\).*/\1/'; }
ensure_node() {
  local m; m="$(node_major)"
  [ -n "$m" ] && [ "$m" -ge 20 ] && return
  local nvm_sh="${NVM_DIR:-$HOME/.nvm}/nvm.sh"
  [ -s "$nvm_sh" ] || die "need node 20 or newer (found: ${m:-none}). Install from https://nodejs.org or install nvm"
  say "node ${m:-missing} is too old: switching to node 20 with nvm"
  set +u; . "$nvm_sh"
  nvm use 20 >/dev/null 2>&1 || nvm install 20 || { set -u; die "nvm could not install node 20"; }
  set -u
  m="$(node_major)"
  [ -n "$m" ] && [ "$m" -ge 20 ] || die "still no node 20+ after nvm (found: ${m:-none})"
  command -v npm >/dev/null || die "missing: npm (comes with node)"
}

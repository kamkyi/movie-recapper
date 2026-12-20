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

# Build stages shared by build.sh (FRESH=0: keep what works) and build-no-cache.sh (FRESH=1: start over).
# Sourced after scripts/recap-env.sh and after say/die are defined.
#
#   stage_backend    Python packages (uv), ffmpeg
#   stage_frontend   Node packages, then the dashboard build
#   stage_models     the models enabled in models.json
#
# FRESH=1 starts over and downloads everything from the internet again, without the uv / npm caches.

FRESH="${FRESH:-0}"

parse_stages() {  # parse_stages "$@": sets DO_BACKEND / DO_FRONTEND / DO_MODELS (none given = all)
  DO_BACKEND=0; DO_FRONTEND=0; DO_MODELS=0
  local any=0
  for a in "$@"; do
    case "$a" in
      --backend) DO_BACKEND=1; any=1 ;;
      --frontend) DO_FRONTEND=1; any=1 ;;
      --models) DO_MODELS=1; any=1 ;;
      -h|--help) usage; exit 0 ;;
      *) echo "unknown option: $a" >&2; usage >&2; exit 2 ;;
    esac
  done
  [ "$any" -eq 1 ] || { DO_BACKEND=1; DO_FRONTEND=1; DO_MODELS=1; }
}

# ---------------------------------------------------------------- backend
stage_backend() {
  ensure_uv
  ensure_ffmpeg
  python_extras
  if [ "$FRESH" -eq 1 ]; then
    if [ -L "$UV_PROJECT_ENVIRONMENT" ] || { [ -e "$UV_PROJECT_ENVIRONMENT" ] && [ ! -f "$UV_PROJECT_ENVIRONMENT/pyvenv.cfg" ]; }; then
      die "refusing to clean a path that is not a Python virtual environment: $UV_PROJECT_ENVIRONMENT"
    fi
    say "backend: deleting the Python environment and caches"
    rm -rf -- "$UV_PROJECT_ENVIRONMENT"
    find backend tests \
      -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
    say "backend: downloading Python packages again (uv sync ${EXTRA[*]:-}) into $UV_PROJECT_ENVIRONMENT"
    uv sync --reinstall --no-cache ${EXTRA[@]+"${EXTRA[@]}"}
  else
    say "backend: Python packages (uv sync ${EXTRA[*]:-}) into $UV_PROJECT_ENVIRONMENT"
    uv sync ${EXTRA[@]+"${EXTRA[@]}"}
  fi
  uv run --quiet --no-sync python -c 'import fastapi, uvicorn, recapper' || die "Python packages did not install correctly"
  say "backend: ready"
}

# ---------------------------------------------------------------- frontend
stage_frontend() {
  ensure_node
  if [ "$FRESH" -eq 1 ]; then
    say "frontend: deleting node_modules and the old build"
    rm -rf frontend/node_modules frontend/dist
    local cache; cache="$(mktemp -d)"     # an empty npm cache: every package comes from the internet
    say "frontend: downloading Node packages again"
    install_node_modules --cache "$cache" || { rm -rf "$cache"; die "npm install failed"; }
    rm -rf "$cache"
  elif ! node_modules_ok; then
    say "frontend: Node packages missing or from another system: installing"
    install_node_modules
  fi
  say "frontend: building the dashboard"
  ( cd frontend && npm run build --silent ) || die "dashboard build failed"
  say "frontend: ready"
}

# ---------------------------------------------------------------- models
stage_models() {   # what to download is set in models.json
  ensure_uv
  command -v curl >/dev/null || sys_install curl
  local need
  need="$(model_file tools)" || die "could not read models.json (see above)"
  [ -z "$need" ] || ensure_ollama
  if [ "$FRESH" -eq 1 ]; then set -- pull --fresh; else set -- pull; fi
  model_file "$@" || die "models: not everything is in place (see above); fix it and run this again"
  say "models: done"
}

run_stages() {
  [ "$DO_BACKEND" -eq 1 ] && stage_backend
  [ "$DO_FRONTEND" -eq 1 ] && stage_frontend
  [ "$DO_MODELS" -eq 1 ] && stage_models
  return 0
}

import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def launcher(tmp_path):
    project = tmp_path / "project"
    (project / "scripts").mkdir(parents=True)
    for file in ("recap", "recap.sh", "scripts/recap-env.sh", "scripts/recap-runtime.py"):
        shutil.copy2(ROOT / file, project / file)
    tools = tmp_path / "bin"
    tools.mkdir()
    uv = tools / "uv"
    uv.write_text('#!/bin/sh\nprintf "%s\\n" "$TEST_PYTHON"\n')
    uv.chmod(0o755)
    env = {**os.environ, "TEST_PYTHON": sys.executable, "XDG_CACHE_HOME": str(tmp_path / "cache"),
           "PATH": f"{tools}:{os.environ['PATH']}"}

    def run(*args):
        return subprocess.run([str(project / "recap"), *args], cwd=tmp_path, env=env,
                              capture_output=True, text=True, timeout=20, check=True).stdout

    return project, run


def test_compose_style_build_dispatch(launcher):
    project, run = launcher
    for script in ("build.sh", "build-no-cache.sh"):
        (project / script).write_text('printf "%s\\n" "${0##*/} $*"\n')
    assert run("build").strip() == "build.sh"
    assert run("build", "--no-cache", "frontend", "--backend").strip() == "build-no-cache.sh --frontend --backend"
    assert run("pull").strip() == "build.sh --models"


def test_detached_stack_status_logs_restart_and_stop(launcher):
    project, run = launcher
    entry = project / "recap.sh"
    source = entry.read_text()
    service = '''if [ "${1:-}" = __serve ]; then
  trap 'printf "stopped\\n" >> data/stops; exit 0' TERM
  printf "started\\n" >> data/starts
  printf "http://127.0.0.1:8780\\n" > "$RECAP_RUN_STATE/url"
  printf "Off\\n" > "$RECAP_RUN_STATE/ollama"
  echo "fixture service is ready"
  while :; do sleep 1 & wait "$!"; done
fi
'''
    entry.write_text(source.replace("set -euo pipefail\n", "set -euo pipefail\n" + service, 1))

    def ready():
        for _ in range(60):
            status = run("ps")
            if "Running" in status:
                assert "8780" in status and "Ollama: Off" in status
                return
            time.sleep(0.05)
        pytest.fail("Native stack did not become ready")

    try:
        assert "Stopped" in run("ps")
        run("up", "-d")
        ready()
        run("start")
        assert (project / "data" / "starts").read_text().splitlines() == ["started"]
        assert "fixture service is ready" in run("logs", "app")
        run("restart")
        ready()
        assert (project / "data" / "starts").read_text().splitlines() == ["started", "started"]
    finally:
        run("down")
    assert "Stopped" in run("ps")
    assert (project / "data" / "stops").read_text().splitlines() == ["stopped", "stopped"]

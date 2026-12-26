"""Manage the native Recapper process group on macOS and Linux."""

import argparse
from contextlib import suppress
import fcntl
import hashlib
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import webbrowser


ROOT = Path(__file__).resolve().parents[1]
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
PROJECT_ID = hashlib.sha256(os.fsencode(ROOT)).hexdigest()[:16]
RUNTIME = CACHE / "movie-recapper" / "run" / PROJECT_ID
LOGS = ROOT / "data" / "logs"


def read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        return ""


def active() -> tuple[bool, Path | None]:
    """The OS releases the lock when the supervisor exits, including after a crash."""
    try:
        file = (RUNTIME / "lock").open()
    except FileNotFoundError:
        return False, None
    with file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            name = read(RUNTIME / "active")
            return True, RUNTIME / name if name else None
        return False, None


def show_status(state: Path | None) -> None:
    if state is None:
        print("App: Starting")
        print("Ollama: Pending")
        return
    url = read(state / "url")
    print(f"App: {'Running · ' + url if url else 'Starting'}")
    print(f"Ollama: {read(state / 'ollama') or 'Pending'}")


def supervise(open_browser: bool, attached: bool) -> int:
    RUNTIME.mkdir(parents=True, exist_ok=True)
    with (RUNTIME / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            _, state = active()
            show_status(state)
            url = read(state / "url") if state else ""
            if open_browser and url:
                webbrowser.open(url)
            return 0

        pointer = RUNTIME / "active"
        pointer.unlink(missing_ok=True)
        if attached:
            prepare = subprocess.run(["bash", str(ROOT / "recap.sh"), "--prepare"], cwd=ROOT)
            if prepare.returncode:
                return prepare.returncode

        stopping = False

        def request_stop(_signum, _frame):
            nonlocal stopping
            stopping = True

        signal.signal(signal.SIGINT, request_stop)
        signal.signal(signal.SIGTERM, request_stop)
        LOGS.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="run-", dir=RUNTIME) as directory:
            state = Path(directory)
            try:
                env = {**os.environ, "RECAP_RUN_STATE": str(state), "RECAP_LOG_DIR": str(LOGS),
                       "RECAP_OPEN_BROWSER": str(int(open_browser)), "RECAP_ATTACHED": str(int(attached)),
                       "PYTHONUNBUFFERED": "1"}
                with (LOGS / "app.log").open("w") as log:
                    app = subprocess.Popen(["bash", str(ROOT / "recap.sh"), "__serve"], cwd=ROOT, env=env,
                                           stdin=None if attached else subprocess.DEVNULL,
                                           stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                follower = None
                try:
                    pending = state / "pointer"
                    pending.write_text(state.name)
                    pending.replace(pointer)
                    if attached:
                        follower = subprocess.Popen(["tail", "-n", "+1", "-f", str(LOGS / "app.log")])
                    while app.poll() is None and not stopping and not (state / "stop").exists():
                        time.sleep(0.15)
                    return app.poll() or 0
                finally:
                    if app.poll() is None:
                        with suppress(ProcessLookupError):
                            os.killpg(app.pid, signal.SIGTERM)
                        try:
                            app.wait(timeout=8)
                        except subprocess.TimeoutExpired:
                            with suppress(ProcessLookupError):
                                os.killpg(app.pid, signal.SIGKILL)
                            app.wait()
                    if follower and follower.poll() is None:
                        follower.terminate()
                        follower.wait()
            finally:
                pointer.unlink(missing_ok=True)


def up(detach: bool, no_open: bool) -> int:
    if not detach:
        return supervise(not no_open, attached=True)
    running, state = active()
    if running:
        show_status(state)
        return 0
    LOGS.mkdir(parents=True, exist_ok=True)
    with (LOGS / "launcher.log").open("a") as log:
        supervisor = subprocess.Popen([sys.executable, __file__, "_supervise"], stdin=subprocess.DEVNULL,
                                      stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(100):
        running, state = active()
        if running and state is not None:
            show_status(state)
            print("Follow startup with recap logs -f.")
            return 0
        if supervisor.poll() is not None:
            break
        time.sleep(0.05)
    print("The app did not start. See recap logs app or data/logs/launcher.log.", file=sys.stderr)
    return 1


def down() -> int:
    for _ in range(50):
        running, state = active()
        if not running:
            print("App: Stopped")
            return 0
        if state and state.is_dir():
            try:
                (state / "stop").touch()
                break
            except FileNotFoundError:
                pass
        time.sleep(0.1)
    for _ in range(120):
        running, current = active()
        if not running or (current is not None and current != state):
            print("App: Stopped")
            return 0
        time.sleep(0.1)
    print("App is still stopping. See recap logs app.", file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    if argv == ["_supervise"]:
        return supervise(open_browser=False, attached=False)
    if not argv or argv[0] == "--no-open":
        argv = ["up", *argv]
    parser = argparse.ArgumentParser(prog="recap")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("up")
    start.add_argument("-d", "--detach", action="store_true")
    start.add_argument("--no-open", action="store_true")
    commands.add_parser("start")
    commands.add_parser("ps", aliases=["status"])
    commands.add_parser("stop", aliases=["down"])
    commands.add_parser("restart")
    logs = commands.add_parser("logs")
    logs.add_argument("-f", "--follow", action="store_true")
    logs.add_argument("service", choices=["app", "ollama"], default="app", nargs="?")
    args = parser.parse_args(argv)
    if args.command == "up":
        return up(args.detach, args.no_open)
    if args.command == "start":
        return up(detach=True, no_open=True)
    if args.command == "restart":
        return down() or up(detach=True, no_open=True)
    if args.command in ("down", "stop"):
        return down()
    if args.command in ("ps", "status"):
        running, state = active()
        if running:
            show_status(state)
        else:
            print("App: Stopped\nOllama: No managed instance")
        return 0
    path = LOGS / f"{args.service}.log"
    if not path.is_file():
        parser.exit(1, f"No {args.service} log yet.\n")
    os.execvp("tail", ["tail", "-n", "80", *(["-F"] if args.follow else []), str(path)])


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)

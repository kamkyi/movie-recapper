"""models.json: which models get downloaded. Used by the app and, as a plain script, by the build scripts:

    python model_file.py pull [--fresh]   download missing models (--fresh: every enabled one again)
    python model_file.py extras           Python extras the enabled models need, one per line
    python model_file.py tools            programs to install first ("ollama", if a model set to true needs it)
    python model_file.py ollama           enabled Ollama models, one per line

Standard library only: it runs before the Python packages are installed.
"""
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
# Hugging Face types: (Python module of the engine, pyproject extra that installs it)
ENGINES = {"faster-whisper": ("faster_whisper", "nvidia"), "mlx": ("mlx_whisper", "mlx")}
REQUIRED = {"file": ("path", "url"), "faster-whisper": ("model",), "mlx": ("model",), "ollama": ("model",)}


class ModelFileError(ValueError):
    pass


@dataclass
class Entry:
    key: str
    pull: bool | str        # True, False or "auto"
    type: str
    model: str = ""         # Hugging Face repo or Ollama model
    path: str = ""          # below the models folder
    url: str = ""
    needs: str = ""         # a program that "auto" looks for

    @property
    def title(self) -> str:
        return f"{self.key} ({self.model or self.path})"


def env(name: str) -> str:
    """A setting from the shell, else from .env."""
    if os.environ.get(name):
        return os.environ[name]
    value = ""
    try:
        for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{name}="):
                value = line.partition("=")[2].strip().strip("\"'")
    except OSError:
        pass
    return value


def _expand(text: str) -> str:
    return re.sub(r"\$\{(\w+)(?::-([^}]*))?\}", lambda m: env(m[1]) or m[2] or "", text)


def load(path: Path | None = None) -> list[Entry]:
    path = path or ROOT / "models.json"
    try:
        models = json.loads(path.read_text(encoding="utf-8"))["models"]
        items = list(models.items())
    except OSError as e:
        raise ModelFileError(f"cannot read {path.name}: {e}") from e
    except json.JSONDecodeError as e:
        raise ModelFileError(f"{path.name} is not valid JSON, line {e.lineno}: {e.msg}") from e
    except (KeyError, TypeError, AttributeError) as e:
        raise ModelFileError(f'{path.name} needs a "models" object') from e
    out = []
    for key, raw in items:
        where = f'{path.name}, "{key}"'
        if not isinstance(raw, dict):
            raise ModelFileError(f"{where}: must be an object")
        kind, pull = raw.get("type"), raw.get("pull", "auto")
        if kind not in REQUIRED:
            raise ModelFileError(f'{where}: "type" must be one of {", ".join(REQUIRED)}')
        if not (isinstance(pull, bool) or pull == "auto"):
            raise ModelFileError(f'{where}: "pull" must be true, false or "auto"')
        fields = {f: _expand(str(raw.get(f) or "")) for f in ("model", "path", "url", "needs")}
        for f in REQUIRED[kind]:
            if not fields[f]:
                raise ModelFileError(f'{where}: "{f}" is missing')
        out.append(Entry(key, pull, kind, **fields))
    return out


# ---------------------------------------------------------------- what this computer uses
def _nvidia() -> bool:
    if platform.system() != "Linux" or not shutil.which("nvidia-smi"):
        return False
    return subprocess.run(["nvidia-smi"], capture_output=True).returncode == 0


def extras(entries: list[Entry]) -> list[str]:
    found = {"nvidia"} if _nvidia() else set()
    found |= {ENGINES[e.type][1] for e in entries if e.type in ENGINES and e.pull is True}
    return sorted(found)


def tools(entries: list[Entry]) -> list[str]:
    wanted = any(e.type == "ollama" and e.pull is True for e in entries)
    return ["ollama"] if wanted and not shutil.which("ollama") else []


def _engine_installed(module: str) -> bool:
    venv = os.environ.get("UV_PROJECT_ENVIRONMENT", "")
    return bool(venv) and any(Path(venv).glob(f"lib/python*/site-packages/{module}"))


def skip_reason(e: Entry, on: list[str]) -> str | None:
    """Why this model is not downloaded here, or None if it is wanted."""
    if e.pull is True:
        return None
    if e.pull is False:
        return "off in models.json"
    if e.needs and not shutil.which(e.needs):
        return f"{e.needs} is not installed"
    if e.type in ENGINES:
        module, extra = ENGINES[e.type]
        if extra not in on and not _engine_installed(module):
            return "this computer uses another engine"
    if e.type == "ollama":
        if env("RECAP_OLLAMA") == "off":
            return "Ollama is off in .env"
        if not shutil.which("ollama"):
            return "Ollama is not installed"
    return None


# ---------------------------------------------------------------- where models live
def file_path(e: Entry) -> Path:
    return ROOT / (env("RECAP_MODELS_DIR") or "models") / e.path


def _hf_dir(e: Entry) -> Path:
    hub = os.environ.get("HF_HUB_CACHE") or (
        Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface") / "hub")
    return Path(hub) / f"models--{e.model.replace('/', '--')}"


def _ollama_parts(model: str) -> tuple[str, str, str]:
    """(registry, repository, tag) of an Ollama model name."""
    head, _, last = model.rpartition("/")
    name, _, tag = last.partition(":")
    parts = [*head.split("/"), name] if head else ["library", name]
    host = parts.pop(0) if len(parts) > 2 else "registry.ollama.ai"
    return host, "/".join(parts), tag or "latest"


def present(e: Entry) -> bool:
    if e.type == "file":
        p = file_path(e)
        return p.is_file() and p.stat().st_size > 0
    if e.type == "ollama":
        store = Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")
        return store.joinpath("manifests", *_ollama_parts(e.model)).is_file()
    # exists() follows links, so a half-finished download (no weights yet) does not count
    return any(p.exists() for snap in _hf_dir(e).glob("snapshots/*") if (snap / "config.json").exists()
               for pat in ("model.bin", "*.safetensors", "*.npz") for p in snap.glob(pat))


# ---------------------------------------------------------------- download
def say(text: str) -> None:
    print(f"\033[1;34m[build]\033[0m models: {text}", flush=True)


def _pull_file(e: Entry, fresh: bool) -> None:
    dst = file_path(e)
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(dst.name + ".part")
    try:
        subprocess.run(["curl", "-fL", "--retry", "3", "--progress-bar", "-o", str(part), e.url], check=True)
        part.replace(dst)       # the old file stays until the new one is complete
    finally:
        part.unlink(missing_ok=True)


def _pull_hf(e: Entry, fresh: bool) -> None:
    code = ("import sys; from huggingface_hub import snapshot_download; "
            "snapshot_download(sys.argv[1], force_download=sys.argv[2] == '1')")
    subprocess.run(["uv", "run", "--quiet", "--no-project", "--isolated", "--python", "3.12",
                    "--with", "huggingface_hub", "python", "-c", code, e.model, str(int(fresh))], check=True)


class _Ollama:
    """A private Ollama on a free port, so models land in this user's store (the one recap.sh uses)
    even if a system service holds the normal port."""
    proc: subprocess.Popen | None = None
    env: dict[str, str]

    def start(self) -> None:
        if self.proc:
            return
        if not shutil.which("ollama"):
            raise RuntimeError("Ollama is not installed (https://ollama.com)")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            host = f"127.0.0.1:{s.getsockname()[1]}"
        self.env = {**os.environ, "OLLAMA_HOST": host}
        self.proc = subprocess.Popen(["ollama", "serve"], env=self.env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(40):
            try:
                urllib.request.urlopen(f"http://{host}/api/tags", timeout=2).close()
                return
            except OSError:
                time.sleep(0.5)
        self.stop()
        raise RuntimeError("Ollama did not start")

    def stop(self) -> None:
        if self.proc:
            self.proc.terminate()
            self.proc.wait()
            self.proc = None

    def pull(self, e: Entry, fresh: bool) -> None:
        self.start()
        if fresh and present(e):
            # Ollama only downloads again after a delete: first make sure the download can work.
            host, repo, tag = _ollama_parts(e.model)
            urllib.request.urlopen(f"https://{host}/v2/{repo}/manifests/{tag}", timeout=30).close()
            subprocess.run(["ollama", "rm", e.model], env=self.env, check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["ollama", "pull", e.model], env=self.env, check=True)


def pull(entries: list[Entry], fresh: bool = False) -> list[str]:
    """Download what is wanted; returns the names that failed."""
    on, failed, ollama = extras(entries), [], _Ollama()
    try:
        for e in entries:
            reason = skip_reason(e, on)
            if reason:
                say(f"skip {e.title}: {reason}")
                continue
            if not fresh and present(e):
                say(f"already there: {e.title}")
                continue
            say(f"downloading {e.title}" + (" again" if fresh else ""))
            get = {"file": _pull_file, "ollama": ollama.pull}.get(e.type, _pull_hf)
            try:
                get(e, fresh)
                say(f"ready: {e.title}")
            except (OSError, RuntimeError, subprocess.CalledProcessError) as err:
                say(f"FAILED: {e.title}: {err}")
                failed.append(e.key)
    finally:
        ollama.stop()
    return failed


def main(args: list[str]) -> int:
    try:
        entries = load()
    except ModelFileError as e:
        print(e, file=sys.stderr)
        return 2
    if args in (["pull"], ["pull", "--fresh"]):
        failed = pull(entries, fresh="--fresh" in args)
        if failed:
            say(f"not downloaded: {', '.join(failed)}")
        return 1 if failed else 0
    if args == ["extras"]:
        print("\n".join(extras(entries)))
    elif args == ["tools"]:
        print("\n".join(tools(entries)))
    elif args == ["ollama"]:
        print("\n".join(e.model for e in entries if e.type == "ollama" and e.pull is not False))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

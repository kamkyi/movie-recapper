"""API keys, stored outside the repo and encrypted at rest.

Where keys saved from the Settings page go:
- macOS (and Linux desktops with a Secret Service): the system keychain, via `keyring`.
  The keychain encrypts entries with your login password. Service name: "recapper".
- Anywhere without a keychain (e.g. a headless server): data/secrets.enc, encrypted with
  Fernet (AES-128-CBC + HMAC). The key lives in ~/.config/recapper/secret.key (mode 600),
  outside the repo and outside data/.

Lookup order for a key: saved key (keychain or file) first, then .env / the environment.
Nothing in this module ever logs or returns a full key except get(), which only the
LLM adapters call.

RECAP_SECRETS_BACKEND=keyring|file|memory forces a backend (memory is for tests).
"""
import json
import logging
import os
import threading
from pathlib import Path

from recapper.core.config import get_settings

log = logging.getLogger("recapper.secrets")

SERVICE = "recapper"
NAMES = ("anthropic_api_key", "openai_api_key", "gemini_api_key", "gemini_api_keys", "did_api_key", "pexels_api_key", "pixabay_api_key")

_lock = threading.Lock()
_cache: dict[str, str | None] = {}
_memory: dict[str, str] = {}       # the "memory" backend (tests)


def backend() -> str:
    forced = os.environ.get("RECAP_SECRETS_BACKEND", "").strip().lower()
    if forced in ("keyring", "file", "memory"):
        return forced
    try:
        import keyring
        from keyring.backends import fail
        kr = keyring.get_keyring()
        if isinstance(kr, fail.Keyring) or "null" in type(kr).__module__.lower():
            return "file"
        return "keyring"
    except Exception:
        return "file"


def backend_label() -> str:
    return {"keyring": "Keychain", "file": "encrypted file", "memory": "memory"}[backend()]


# ---------------------------------------------------------------- encrypted-file backend

def _key_path() -> Path:
    return Path(os.environ.get("RECAP_SECRET_KEY_FILE", "~/.config/recapper/secret.key")).expanduser()


def _store_path() -> Path:
    return get_settings().data_dir / "secrets.enc"


def _fernet():
    from cryptography.fernet import Fernet
    kp = _key_path()
    if not kp.is_file():
        kp.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(kp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(Fernet.generate_key())
    return Fernet(kp.read_bytes().strip())


def _file_read() -> dict[str, str]:
    p = _store_path()
    if not p.is_file():
        return {}
    try:
        return json.loads(_fernet().decrypt(p.read_bytes()))
    except Exception:
        log.error("Could not decrypt %s (wrong or missing key file?)", p)
        return {}


def _file_write(data: dict[str, str]) -> None:
    p = _store_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(_fernet().encrypt(json.dumps(data).encode()))
    tmp.replace(p)


# ---------------------------------------------------------------- public API

def _check(name: str) -> None:
    if name not in NAMES:
        raise KeyError(f"Unknown secret {name}")


def saved(name: str) -> str | None:
    """The key saved from the Settings page, if any (not .env)."""
    _check(name)
    with _lock:
        if name in _cache:
            return _cache[name]
        b = backend()
        try:
            if b == "keyring":
                import keyring
                value = keyring.get_password(SERVICE, name)
            elif b == "file":
                value = _file_read().get(name)
            else:
                value = _memory.get(name)
        except Exception:
            log.exception("Could not read %s from %s", name, b)
            value = None
        _cache[name] = value or None
        return _cache[name]


def _env(name: str) -> str | None:
    v = getattr(get_settings(), name, None)
    v = v.get_secret_value() if v is not None else None
    return v or None


def get(name: str) -> str | None:
    return saved(name) or _env(name)


def saved_many(name: str) -> list[str]:
    """Saved credentials for providers that support rotation (currently Gemini)."""
    _check(name)
    raw = saved(name)
    if not raw:
        return []
    try:
        values = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        values = [raw]
    return [str(v).strip() for v in values if str(v).strip()] if isinstance(values, list) else []


def get_many(name: str, legacy: str | None = None) -> list[str]:
    values = saved_many(name)
    if values:
        return values
    if legacy:
        old = get(legacy)
        if old:
            return [old]
    env = _env(name)
    if env:
        try:
            parsed = json.loads(env)
            if isinstance(parsed, list):
                return [str(v).strip() for v in parsed if str(v).strip()]
        except json.JSONDecodeError:
            return [item.strip() for item in env.replace("\n", ",").split(",") if item.strip()]
        return [env]
    return []


def set_many(name: str, values: list[str]) -> None:
    _check(name)
    clean = list(dict.fromkeys(v.strip() for v in values if v.strip()))
    if not clean:
        raise ValueError("At least one key is required")
    set(name, json.dumps(clean))


def source(name: str) -> str | None:
    if saved(name):
        return backend_label()
    if _env(name):
        return ".env / environment"
    return None


def hint(name: str) -> str | None:
    v = get(name)
    if not v:
        return None
    return "…" + v[-4:] if len(v) > 8 else "…"


def set(name: str, value: str) -> None:  # noqa: A001 - mirrors keyring's API
    _check(name)
    value = value.strip()
    if not value:
        raise ValueError("Empty key")
    b = backend()
    with _lock:
        if b == "keyring":
            import keyring
            keyring.set_password(SERVICE, name, value)
        elif b == "file":
            data = _file_read()
            data[name] = value
            _file_write(data)
        else:
            _memory[name] = value
        _cache[name] = value


def delete(name: str) -> None:
    _check(name)
    b = backend()
    with _lock:
        try:
            if b == "keyring":
                import keyring
                from keyring.errors import PasswordDeleteError
                try:
                    keyring.delete_password(SERVICE, name)
                except PasswordDeleteError:
                    pass
            elif b == "file":
                data = _file_read()
                if data.pop(name, None) is not None:
                    _file_write(data)
            else:
                _memory.pop(name, None)
        finally:
            _cache.pop(name, None)


def all_values() -> list[str]:
    """Every key currently known, for masking in logs."""
    return [v for n in NAMES if (v := get(n))]


def clear_cache() -> None:
    with _lock:
        _cache.clear()

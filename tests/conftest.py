import os
import tempfile

# Point the app at a throwaway data dir before any recapper module reads settings,
# so tests never touch data/ (the real projects and recapper.db).
_TMP = tempfile.mkdtemp(prefix="recapper-test-")
os.environ["RECAP_DATA_DIR"] = _TMP
for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "DID_API_KEY"):
    os.environ[key] = ""
os.environ["OLLAMA_HOST"] = "http://127.0.0.1:9"   # nothing listens there
# Never read or write the real Keychain or ~/.config from tests.
os.environ["RECAP_SECRETS_BACKEND"] = "memory"
os.environ["RECAP_SECRET_KEY_FILE"] = os.path.join(_TMP, "secret.key")

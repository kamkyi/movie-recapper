"""One interface for every LLM provider."""
import json
from typing import Any, Protocol


class LLMError(RuntimeError):
    """A provider call failed (auth, quota, network, refusal). The registry tries the next provider."""


class Provider(Protocol):
    name: str
    title: str
    vision: bool       # accepts images

    def configured(self) -> bool: ...

    def model(self) -> str: ...

    def complete(self, system: str, user: str, json_schema: dict | None = None,
                 effort: str = "medium", max_tokens: int = 16000,
                 images: list[bytes] | None = None) -> str:
        """Return the reply text. With json_schema, the text is a JSON document matching it."""
        ...


def schema_hint(schema: dict) -> str:
    """For providers without native schema support: describe the shape in the prompt."""
    return ("\n\nReply with a single JSON object only, no prose, matching this JSON Schema:\n"
            + json.dumps(schema, ensure_ascii=False))


def parse_json(text: str) -> Any:
    """Parse a JSON reply, tolerating a ```json fence around it."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0]
    return json.loads(t)

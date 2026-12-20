"""Ask the active LLM for JSON that matches a schema, with one retry on a bad reply."""
import logging

from recapper.llm import registry
from recapper.llm.base import LLMError, parse_json

log = logging.getLogger("recapper.llm")


def ask_json(system: str, user: str, schema: dict, *, effort: str = "medium",
             max_tokens: int = 32000, required: tuple[str, ...] = (),
             images: list[bytes] | None = None) -> tuple[dict, str]:
    """Returns (data, 'provider/model')."""
    last = ""
    for attempt in range(2):
        prompt = user if attempt == 0 else user + f"\n\nYour previous reply was not valid JSON ({last}). Reply with JSON only."
        reply = registry.complete(system, prompt, schema, effort=effort, max_tokens=max_tokens, images=images)
        try:
            data = parse_json(reply.text)
            missing = [k for k in required if k not in data]
            if missing:
                raise ValueError(f"missing {missing}")
            return data, f"{reply.provider}/{reply.model}"
        except ValueError as e:
            last = str(e)[:200]
            log.warning("LLM %s returned bad JSON: %s", reply.provider, last)
    raise LLMError(f"The LLM did not return valid JSON: {last}")


def llm_ready() -> bool:
    return bool(registry.candidates())


def vision_ready() -> bool:
    return any(getattr(p, "vision", False) for p in registry.candidates())

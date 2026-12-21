"""Ask the active LLM for JSON that matches a schema, with one retry on a bad reply."""
import logging

from recapper.llm import registry
from recapper.llm.base import LLMError, parse_json

log = logging.getLogger("recapper.llm")


def ask_json(system: str, user: str, schema: dict, *, effort: str = "medium",
             max_tokens: int = 32000, required: tuple[str, ...] = (),
             images: list[bytes] | None = None, task: str | None = None) -> tuple[dict, str]:
    """Returns (data, 'provider/model'). task picks the AI from Settings: 'scenes' for pictures, else 'story'."""
    task = task or ("scenes" if images else "story")
    last, skip, tried = "", [], []
    while True:
        for attempt in range(2):
            prompt = user if attempt == 0 else user + f"\n\nYour previous reply was not valid JSON ({last}). Reply with JSON only."
            try:
                reply = registry.complete(system, prompt, schema, effort=effort, max_tokens=max_tokens, images=images,
                                          task=task, skip=tuple(skip))
            except LLMError:
                if tried:      # every provider left has failed outright: report the JSON trouble too
                    raise LLMError(f"No AI returned valid JSON ({' | '.join(tried)})") from None
                raise
            try:
                data = parse_json(reply.text)
                missing = [k for k in required if k not in data]
                if missing:
                    raise ValueError(f"missing {missing}")
                return data, f"{reply.provider}/{reply.model}"
            except ValueError as e:
                last = str(e)[:200]
                log.warning("LLM %s returned bad JSON: %s", reply.provider, last)
        # Two bad replies from this provider: hand the job to the next one in the chain (if any).
        tried.append(f"{reply.provider}: {last}")
        skip.append(reply.provider)


def llm_ready(task: str = "story") -> bool:
    from recapper.llm import tasks
    return bool(tasks.candidates(task))


def vision_ready(task: str = "scenes") -> bool:
    from recapper.llm import tasks
    return bool(tasks.candidates(task))

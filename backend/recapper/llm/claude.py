"""Claude through the official Anthropic SDK."""
import base64

import anthropic

from recapper.core import secrets
from recapper.llm import models as llm_models
from recapper.llm.base import LLMError

# Models that accept the server-side refusal fallback (fallbacks="default").
_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}


class ClaudeProvider:
    name = "claude"
    title = "Claude (Anthropic)"
    vision = True

    def _key(self) -> str | None:
        return secrets.get("anthropic_api_key")

    def configured(self) -> bool:
        return self._key() is not None

    def model(self) -> str:
        return llm_models.effective("claude")

    def complete(self, system: str, user: str, json_schema: dict | None = None,
                 effort: str = "medium", max_tokens: int = 16000,
                 images: list[bytes] | None = None) -> str:
        client = anthropic.Anthropic(api_key=self._key())
        output_config: dict = {"effort": effort}
        if json_schema:
            output_config["format"] = {"type": "json_schema", "schema": json_schema}
        kwargs: dict = {
            "model": self.model(),
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": _content(user, images)}],
            "output_config": output_config,
        }
        try:
            # Streamed, because long Burmese replies can take minutes; the SDK assembles the message.
            if self.model() in _FALLBACK_MODELS:
                # If a safety classifier declines, the API re-runs the request on a fallback model.
                with client.beta.messages.stream(**kwargs, betas=["server-side-fallback-2026-07-01"],
                                                 fallbacks="default") as stream:
                    resp = stream.get_final_message()
            else:
                with client.messages.stream(**kwargs) as stream:
                    resp = stream.get_final_message()
        except anthropic.AuthenticationError as e:
            raise LLMError(f"Claude: API key rejected ({e.status_code})") from e
        except anthropic.RateLimitError as e:
            raise LLMError("Claude: rate limited or out of credit") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Claude: HTTP {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise LLMError(f"Claude: connection failed: {e}") from e

        if resp.stop_reason == "refusal":
            raise LLMError("Claude declined this request")
        text = "".join(b.text for b in resp.content if b.type == "text")
        if resp.stop_reason == "max_tokens":
            raise LLMError("Claude: reply was cut off at max_tokens")
        return text


def _content(user: str, images: list[bytes] | None):
    if not images:
        return user
    blocks: list[dict] = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                       "data": base64.b64encode(b).decode()}} for b in images]
    return blocks + [{"type": "text", "text": user}]

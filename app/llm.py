"""The only module that talks to the language model provider (Claude, through the Anthropic SDK).
Everything else asks for a typed result or a chat turn, so swapping providers touches this file alone."""

from functools import lru_cache
from typing import TypeVar

import anthropic
from pydantic import BaseModel

from app import config

# If the model declines for a policy reason, the API retries on its default fallback model in the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

Result = TypeVar("Result", bound=BaseModel)


class LLMError(RuntimeError):
    """The model could not give a usable answer. The message is safe to show on the dashboard."""


@lru_cache(maxsize=1)
def client() -> anthropic.Anthropic:
    if not config.LLM_ENABLED:
        raise LLMError("ANTHROPIC_API_KEY is not set in .env")
    return anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)


def structured(system: str, prompt: str, schema: type[Result], *, effort: str = "medium") -> Result:
    """One request whose answer must match the Pydantic schema. The API enforces the shape."""
    try:
        response = client().beta.messages.parse(
            model=config.LLM_MODEL,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
            output_config={"effort": effort},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
    except anthropic.APIConnectionError as error:
        raise LLMError("Could not reach the model. Check the internet connection.") from error
    except anthropic.APIStatusError as error:
        raise LLMError(f"Model request failed ({error.status_code}): {error.message}") from error
    if response.stop_reason == "refusal":
        raise LLMError("The model declined to analyse this recording.")
    if response.stop_reason == "max_tokens" or response.parsed_output is None:
        raise LLMError("The model's answer was cut off.")
    return response.parsed_output

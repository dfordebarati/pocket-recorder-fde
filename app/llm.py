"""The only module that talks to the language model provider (Claude, through the Anthropic SDK).
Everything else asks for a typed result or a chat turn, so swapping providers touches this file alone."""

import json
from collections.abc import Callable
from functools import lru_cache
from typing import TypeVar

import anthropic
from pydantic import BaseModel

from app import config

# If the model declines for a policy reason, the API retries on its default fallback model in the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
REQUEST_TIMEOUT_SECONDS = 60

Result = TypeVar("Result", bound=BaseModel)


class LLMError(RuntimeError):
    """The model could not give a usable answer. The message is safe to show on the dashboard."""


@lru_cache(maxsize=1)
def client() -> anthropic.Anthropic:
    if not config.LLM_ENABLED:
        raise LLMError("ANTHROPIC_API_KEY is not set in .env")
    # A stuck request would hold up the worker's queue, so each call gets a minute before it is retried.
    return anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY, timeout=REQUEST_TIMEOUT_SECONDS, max_retries=2)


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


def run_tools(system: str, messages: list[dict], tools: list[dict], execute: Callable[[str, dict], str],
              answer_schema: dict, *, max_turns: int = 8, effort: str = "medium") -> dict:
    """Lets the model call our tools until it gives a final answer matching answer_schema.
    execute(name, input) runs one tool and returns text; an exception becomes an error result the model can read."""
    conversation = list(messages)
    for _ in range(max_turns):
        try:
            response = client().beta.messages.create(
                model=config.LLM_MODEL,
                max_tokens=16000,
                system=system,
                messages=conversation,
                tools=tools,
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": answer_schema}},
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.APIConnectionError as error:
            raise LLMError("Could not reach the model. Check the internet connection.") from error
        except anthropic.APIStatusError as error:
            raise LLMError(f"Model request failed ({error.status_code}): {error.message}") from error
        if response.stop_reason == "refusal":
            raise LLMError("The model declined to answer that.")
        if response.stop_reason == "max_tokens":
            raise LLMError("The model's answer was cut off.")
        calls = [block for block in response.content if block.type == "tool_use"]
        if not calls:
            text = next((block.text for block in response.content if block.type == "text"), "")
            try:
                return json.loads(text)
            except json.JSONDecodeError as error:
                raise LLMError("The model's answer could not be read.") from error
        # The whole assistant turn goes back unchanged, thinking blocks included, as the API expects.
        conversation.append({"role": "assistant", "content": response.content})
        results = []
        for call in calls:
            try:
                results.append({"type": "tool_result", "tool_use_id": call.id, "content": execute(call.name, call.input)})
            except Exception as error:  # noqa: BLE001  the model sees the failure and can try another way
                results.append({"type": "tool_result", "tool_use_id": call.id, "content": f"Error: {error}", "is_error": True})
        conversation.append({"role": "user", "content": results})
    raise LLMError("The model needed too many steps to answer.")

"""Model calls that return JSON, with cost tracking. app/providers.py lists who can be behind it."""

import json
import os
from dataclasses import dataclass

from . import providers

# $ per 1M tokens (input, output). Cached input is billed at CACHE_READ_FACTOR of input.
PRICES = {
    "gpt-5-mini": (0.25, 2.00),
    "gpt-5-nano": (0.05, 0.40),
    "gpt-5.4-mini": (0.75, 4.50),
    "gpt-5.5": (5.00, 30.00),
    "gpt-6-luna": (0.10, 0.50),
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "anthropic/claude-opus-5.5": (4.00, 20.00),
    "anthropic/claude-haiku-5.5": (0.10, 0.50),
    "jev-latest": (0.042, 0.0),
}
CACHE_READ_FACTOR = 0.1
CACHE_WRITE_FACTOR = 1.25  # Claude only

# Claude's server-side fallback when a safety classifier declines; not offered on Haiku.
CLAUDE_FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}


def reply_cost(model: str) -> float | None:
    """About what one press of Generate reply costs, in dollars. None when the model's price is not known."""
    if model not in PRICES:
        return None
    inp, out = PRICES[model]
    return (1_900 * inp + 120 * out) / 1_000_000


class Refused(Exception):
    pass


@dataclass
class Meter:
    cost_usd: float = 0.0
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    unpriced_tokens: int = 0  # used by models whose price is not known, so not in cost_usd

    def add(self, model: str, input_tokens: int, output_tokens: int,
            cached_read: int = 0, cached_write: int = 0) -> None:
        self.calls += 1
        self.input_tokens += input_tokens + cached_read + cached_write
        self.output_tokens += output_tokens
        if model not in PRICES:
            self.unpriced_tokens += input_tokens + cached_read + cached_write + output_tokens
            return
        inp, out = PRICES[model]
        self.cost_usd += (
            input_tokens * inp
            + cached_read * inp * CACHE_READ_FACTOR
            + cached_write * inp * CACHE_WRITE_FACTOR
            + output_tokens * out
        ) / 1_000_000


class OpenAIDrafter:
    """OpenAI, and everyone else who speaks its format."""

    def __init__(self, model: str, client=None, meter: Meter | None = None, effort: str | None = "low"):
        if client is None:
            from openai import OpenAI
            client = OpenAI()
        self.extra = {"reasoning_effort": effort} if effort else {}
        self.client = client
        self.model = model
        self.meter = meter or Meter()

    def ask_json(self, *, system: str, user: str, schema: dict, name: str) -> dict:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_schema", "json_schema": {"name": name, "schema": schema, "strict": True}},
            **self.extra,
        )
        u = response.usage
        cached = getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
        self.meter.add(self.model, u.prompt_tokens - cached, u.completion_tokens, cached_read=cached)
        choice = response.choices[0]
        if getattr(choice.message, "refusal", None):
            raise Refused(choice.message.refusal)
        if choice.finish_reason == "length":
            raise RuntimeError("The model ran out of tokens before finishing the JSON answer")
        return json.loads(choice.message.content)


class ClaudeDrafter:
    def __init__(self, model: str, client=None, meter: Meter | None = None):
        if client is None:
            import anthropic
            client = anthropic.Anthropic()
        self.client = client
        self.model = model
        self.meter = meter or Meter()

    def ask_json(self, *, system: str, user: str, schema: dict, name: str) -> dict:
        kwargs = {}
        if self.model in CLAUDE_FALLBACK_MODELS:
            kwargs = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            # The system prompt (profile, context, examples) is the same for every call in a run.
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            **kwargs,
        )
        u = response.usage
        self.meter.add(response.model or self.model, u.input_tokens, u.output_tokens,
                       cached_read=getattr(u, "cache_read_input_tokens", 0) or 0,
                       cached_write=getattr(u, "cache_creation_input_tokens", 0) or 0)
        if response.stop_reason == "refusal":
            raise Refused(getattr(response.stop_details, "category", None) or "refused")
        if response.stop_reason == "max_tokens":
            raise RuntimeError("Claude hit max_tokens before finishing the JSON answer")
        return json.loads(next(b.text for b in response.content if b.type == "text"))


def make_drafter(settings, meter: Meter, model: str = ""):
    model = model or settings.draft_model
    if settings.ai_base_url:
        from openai import OpenAI
        client = OpenAI(base_url=settings.ai_base_url, api_key=os.environ.get("AI_API_KEY") or "none")
        return OpenAIDrafter(model, client, meter, effort=None)  # not every model there can reason
    provider = providers.for_model(model)
    if provider is providers.ANTHROPIC:
        return ClaudeDrafter(model, meter=meter)
    if provider.base_url:
        from openai import OpenAI
        return OpenAIDrafter(model, OpenAI(base_url=provider.base_url, api_key=os.environ.get(provider.key)), meter)
    return OpenAIDrafter(model, meter=meter)

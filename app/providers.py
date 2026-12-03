"""The AI companies that work out of the box. Anything else that speaks OpenAI's format works through AI_BASE_URL."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Provider:
    key: str  # environment variable the key is kept in
    key_starts: tuple[str, ...]
    draft_model: str
    score_model: str  # cheap: it reads every post
    base_url: str | None = None  # None: the company's own SDK knows


ANTHROPIC = Provider("ANTHROPIC_API_KEY", ("sk-ant-",), "claude-opus-5-5", "claude-haiku-5-5")
OPENROUTER = Provider("OPENROUTER_API_KEY", ("sk-or-",), "anthropic/claude-opus-5.5", "anthropic/claude-haiku-5.5",
                      "https://openrouter.ai/api/v1")
GOOGLE = Provider("GEMINI_API_KEY", ("AIza", "AQ."), "gemini-4-hydrogen", "gemini-3.5-flash-lite",
                  "https://generativelanguage.googleapis.com/v1beta/openai/")
OPENAI = Provider("OPENAI_API_KEY", ("sk-",), "gpt-5.5", "gpt-6-luna")
ALL = (ANTHROPIC, OPENROUTER, GOOGLE, OPENAI)  # OpenAI last: its keys start like the others


def for_key(key: str) -> Provider:
    return next((p for p in ALL if key.startswith(p.key_starts)), OPENAI)


def for_model(model: str) -> Provider:
    if "/" in model:
        return OPENROUTER
    if model.startswith("claude-"):
        return ANTHROPIC
    return GOOGLE if model.startswith("gemini-") else OPENAI

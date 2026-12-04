"""Reading the answers an AI gives back after the interview in setup/interview.md."""

import json
import os

from pydantic import BaseModel, Field, ValidationError

from . import providers, sources


def keys(settings) -> list[tuple[str, bool]]:
    """What has to be configured before a search can run, and whether it is there."""
    if settings.ai_base_url:
        ai = ("DRAFT_MODEL, the model to use at AI_BASE_URL", bool(settings.draft_model))
    else:
        ai = (f"AI_API_KEY for {settings.draft_model}", bool(os.environ.get(providers.for_model(settings.draft_model).key)))
    return [sources.ready(settings), ai]


class Direction(BaseModel):
    name: str = Field(min_length=1)
    want: str = Field(min_length=1)
    reply_style: str = ""
    accounts: list[str] = []
    keywords: list[str] = []
    use_following: bool = False
    keep: int = Field(10, ge=1, le=100)
    enabled: bool = True


class Answers(BaseModel):
    """Every field is optional, so an AI can also change one thing later."""
    handle: str = ""
    language: str = Field("en", pattern="^[a-z]{2}$")
    about_me: str = ""
    background: str = ""
    never_say: str = ""
    voice: str = ""
    sample_posts: list[str] = []
    following: list[str] = []
    cheap_replies: bool = False
    directions: list[Direction] = []


def read_answers(text: str, profile: dict) -> dict:
    """`profile` with the answers in `text` laid over it. People paste the AI's whole message, so the
    JSON may have words or a code fence around it. Raises ValueError with something a person can act on."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("There is no JSON in that text. Copy the whole last message from your AI.")
    try:
        answers = Answers.model_validate(json.loads(text[start:end + 1]))
    except json.JSONDecodeError as e:
        raise ValueError(f"The JSON is broken near line {e.lineno}. Ask your AI to send it again.") from e
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(x) for x in first["loc"])
        raise ValueError(f"Check \"{where}\": {first['msg']}. Ask your AI to fix it.") from e
    given = answers.model_dump(exclude_unset=True)
    if not given:
        raise ValueError("None of the expected fields are in that JSON. Ask your AI to follow the format.")
    if "directions" in given:
        given["directions"] = [d.model_dump() for d in answers.directions]
    if "following" in given:
        given["following"] = [h for x in given["following"] if (h := x.strip().lstrip("@"))]
    if "handle" in given:
        given["handle"] = given["handle"].strip().lstrip("@")
    return {**profile, **given}

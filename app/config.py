"""Settings from the environment (and a local .env file, if present)."""

import os
from dataclasses import dataclass
from pathlib import Path

from . import providers

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    draft_model: str
    score_model: str
    ai_base_url: str
    jev_api_key: str
    jev_model: str
    x_source: str
    x_bearer_token: str
    max_posts_per_run: int
    score_threshold: int
    replies_per_post: int
    daily_run_at: str
    run_every_minutes: int
    searches_per_round: int
    quiet_hours: str
    search_gap_seconds: str
    db_path: Path
    host: str
    app_password: str


def load_settings() -> Settings:
    _load_dotenv(ROOT / ".env")
    env = os.environ.get
    # One key is enough: which company it belongs to shows in how it starts.
    base_url = env("AI_BASE_URL", "").strip()
    if (key := env("AI_API_KEY", "").strip()) and not base_url:
        provider = providers.for_key(key)
        os.environ[provider.key] = key
    else:
        provider = next((p for p in (providers.OPENAI, *providers.ALL) if env(p.key)), providers.OPENAI)
    draft_model = env("DRAFT_MODEL") or ("" if base_url else provider.draft_model)

    def path(value: str) -> Path:
        p = Path(value)
        return p if p.is_absolute() else ROOT / p

    return Settings(
        draft_model=draft_model,
        score_model=env("SCORE_MODEL") or (draft_model if base_url else providers.for_model(draft_model).score_model),
        ai_base_url=base_url,
        jev_api_key=env("JEV_API_KEY", ""),
        jev_model=env("JEV_MODEL", "jev-latest"),
        x_source=env("X_SOURCE", "x_api"),
        x_bearer_token=env("X_BEARER_TOKEN", ""),
        max_posts_per_run=int(env("MAX_POSTS_PER_RUN", "200")),
        score_threshold=int(env("SCORE_THRESHOLD", "60")),
        replies_per_post=int(env("REPLIES_PER_POST", "0")),
        daily_run_at=env("DAILY_RUN_AT", ""),
        run_every_minutes=int(env("RUN_EVERY_MINUTES", "0") or 0),
        searches_per_round=int(env("SEARCHES_PER_ROUND", "30")),
        quiet_hours=env("QUIET_HOURS", "01-07"),
        search_gap_seconds=env("SEARCH_GAP_SECONDS", "0"),
        db_path=path(env("DB_PATH", "data/agent.db")),
        host=env("HOST", "127.0.0.1"),
        app_password=env("APP_PASSWORD", ""),
    )

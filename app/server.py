"""Review page and JSON API. Run with: python -m app.cli serve"""

import asyncio
import hashlib
import hmac
import logging
import random
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Literal
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import pipeline, setup
from .config import ROOT, load_settings
from .db import DB
from .explain import explain
from .judge import make_judge
from .llm import Meter, make_drafter
from .sources import make_source
from .suggest import suggest_queries

log = logging.getLogger(__name__)
settings = load_settings()
db = DB(settings.db_path)
_run_lock = threading.Lock()


_looking_for = ""  # the column a search was started from, if any


def _run_once(only: str = "") -> None:
    global _looking_for
    if not _run_lock.acquire(blocking=False):
        return
    _looking_for = only
    try:
        meter = Meter()
        pipeline.run(db, settings, make_source(settings), make_judge(settings, meter),
                     make_drafter(settings, meter), meter, only)
    except Exception:
        log.exception("run failed")
    finally:
        _run_lock.release()


def _last_run_day():
    """The local day of the last finished run, so a restart or redeploy does not run the day again."""
    run = db.latest_run()
    if not run or run.get("status") != "done":
        return None
    return datetime.fromisoformat(run["started_at"]).astimezone().date()


async def _daily_loop() -> None:
    last_day = _last_run_day()
    while True:
        now = datetime.now()
        if settings.daily_run_at and now.strftime("%H:%M") >= settings.daily_run_at and last_day != now.date():
            last_day = now.date()
            await asyncio.to_thread(_run_once)
        await asyncio.sleep(60)


def in_quiet_hours(hour: int, quiet: str) -> bool:
    """quiet is "HH-HH" in local time, e.g. "01-07"; it may wrap past midnight ("23-07")."""
    if not quiet:
        return False
    start, _, end = quiet.partition("-")
    start, end = int(start), int(end)
    return start <= hour < end if start <= end else hour >= start or hour < end


async def _round_loop() -> None:
    """A small round every RUN_EVERY_MINUTES, give or take a few minutes, and none at night."""
    every = settings.run_every_minutes * 60
    while True:
        if not in_quiet_hours(datetime.now().hour, settings.quiet_hours):
            await asyncio.to_thread(_run_once)
        await asyncio.sleep(every + random.uniform(-0.2, 0.2) * every)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.close_interrupted()
    if settings.run_every_minutes:
        task = asyncio.create_task(_round_loop())
    else:
        task = asyncio.create_task(_daily_loop()) if settings.daily_run_at else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="Actually 4u", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

# With APP_PASSWORD set, every API call needs the login cookie. Needed whenever the page is reachable from
# anything but this machine (a phone on Wi-Fi, a server). The page itself holds no data, so it stays open.
AUTH_COOKIE = "rd_auth"
WRONG_PASSWORD_DELAY = 1.0  # seconds; slows down guessing


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())  # bytes: str comparison rejects non-ASCII


def _token() -> str:
    return hmac.new(settings.app_password.encode(), b"reply-desk", hashlib.sha256).hexdigest()


@app.exception_handler(Exception)
async def say_why(_request: Request, e: Exception):
    return JSONResponse({"detail": explain(e)}, status_code=500)


@app.middleware("http")
async def require_login(request: Request, call_next):
    path = request.url.path
    if (not settings.app_password or not path.startswith("/api/") or path == "/api/login"
            or _same(request.cookies.get(AUTH_COOKIE, ""), _token())):
        return await call_next(request)
    return JSONResponse({"detail": "Sign in first"}, status_code=401)


class LoginBody(BaseModel):
    password: str


@app.post("/api/login")
def login(body: LoginBody, request: Request):
    if not settings.app_password or not _same(body.password, settings.app_password):
        time.sleep(WRONG_PASSWORD_DELAY)
        raise HTTPException(403, "That password is not right")
    # Behind a host such as Railway the app itself sees plain http; the proxy says what the browser used.
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    resp = JSONResponse({"ok": True})
    resp.set_cookie(AUTH_COOKIE, _token(), max_age=60 * 60 * 24 * 90, httponly=True, samesite="lax", secure=https)
    return resp


class SendBody(BaseModel):
    text: str
    action: Literal["reply", "repost"] = "reply"


def intent_url(post_id: str, post_url: str, action: str, text: str) -> str:
    """Where the person finishes on X; nothing is posted by this app."""
    if action == "repost":
        # X has no link for quoting, but shows a post that ends with another post's address as a quote of it.
        return "https://x.com/intent/tweet?" + urlencode({"text": f"{text}\n{post_url}"})
    return "https://x.com/intent/tweet?" + urlencode({"in_reply_to": post_id, "text": text})


class SkipBody(BaseModel):
    reason: str = ""


class RedraftBody(BaseModel):
    hint: str = ""


@app.get("/api/queue")
def queue(status: str = "pending"):
    spare = {name: len(posts) for name, posts in pipeline.spare_posts(db, settings).items()}
    since = pipeline.fresh_since()
    items = db.list_items("pending" if status == "older" else status)
    if status in ("pending", "older"):
        items = [i for i in items if bool(i["post_created_at"] and i["post_created_at"] < since) == (status == "older")]
    return {"items": items, "counts": db.counts(since), "spare": spare}


class MoreBody(BaseModel):
    direction: str


@app.post("/api/more")
def more(body: MoreBody):
    # One at a time, so two clicks or a running search never draft the same post twice.
    if not _run_lock.acquire(blocking=False):
        raise HTTPException(409, "Still busy with the last search. Try again in a minute.")
    try:
        return {"added": pipeline.more(db, settings, make_source(settings), make_drafter(settings, Meter()),
                                       body.direction)}
    finally:
        _run_lock.release()


@app.post("/api/items/{post_id}/send")
def send(post_id: str, body: SendBody):
    item = db.get_item(post_id)
    if item is None:
        raise HTTPException(404, "No such post in the queue")
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "The reply is empty")
    db.decide(post_id, "sent", final_text=text, action=body.action)
    return {"intent_url": intent_url(post_id, item["url"], body.action, text)}


@app.post("/api/items/{post_id}/skip")
def skip(post_id: str, body: SkipBody):
    if db.get_item(post_id) is None:
        raise HTTPException(404, "No such post in the queue")
    db.decide(post_id, "skipped", skip_reason=body.reason.strip() or None)
    return {"ok": True}


@app.post("/api/items/{post_id}/restore")
def restore(post_id: str):
    db.decide(post_id, "pending")
    return {"ok": True}


@app.post("/api/items/{post_id}/redraft")
def redraft(post_id: str, body: RedraftBody):
    try:
        drafts = pipeline.redraft(db, make_drafter(settings, Meter()), post_id, body.hint)
    except KeyError:
        raise HTTPException(404, "No such post in the queue")
    return {"drafts": drafts}


class SuggestBody(BaseModel):
    name: str = ""
    want: str
    existing: list[str] = []


@app.post("/api/directions/suggest-keywords")
def suggest_keywords(body: SuggestBody):
    if not body.want.strip():
        raise HTTPException(400, "First describe what this column is for")
    return {"queries": suggest_queries(make_drafter(settings, Meter()), body.name, body.want, body.existing)}


def searching() -> bool:
    """Also true for a search started from the command line."""
    run = db.latest_run()
    return _run_lock.locked() or bool(run and run["status"] == "running")


class RunBody(BaseModel):
    direction: str = ""  # one column, or all of them


@app.post("/api/run")
def start_run(body: RunBody = RunBody()):
    if not pipeline.directions(pipeline.load_profile(db)):
        raise HTTPException(400, "Add a column in Settings first")
    if missing := [name for name, ok in setup.keys(settings) if not ok]:
        raise HTTPException(400, f"Still missing: {', '.join(missing)}. Add it where this app runs, then restart it.")
    if searching():
        return {"started": False, "message": "It is already searching. New posts show up here when it is done."}
    threading.Thread(target=_run_once, args=(body.direction,), daemon=True).start()
    return {"started": True}


@app.get("/api/status")
def status():
    return {
        "running": searching(),
        "latest_run": db.latest_run(),
        "looking_for": _looking_for if _run_lock.locked() else "",
        "column_minutes": pipeline.column_minutes(settings),
        "searches_per_round": settings.searches_per_round,
        "score_threshold": settings.score_threshold,
        "source": settings.x_source,
        "draft_model": settings.draft_model,
        "daily_run_at": settings.daily_run_at,
        "run_every_minutes": settings.run_every_minutes,
    }


@app.get("/api/profile")
def get_profile():
    return pipeline.load_profile(db)


@app.put("/api/profile")
def put_profile(profile: dict):
    db.save_profile(profile)
    return profile


class AnswersBody(BaseModel):
    text: str


@app.post("/api/setup/answers")
def setup_answers(body: AnswersBody):
    """The profile these answers would make. Nothing is saved: the person reviews it in Settings first."""
    try:
        return setup.read_answers(body.text, pipeline.load_profile(db))
    except ValueError as e:
        raise HTTPException(400, str(e))


# The page is built from frontend/ (npm run build). Its file names carry a hash, so only index.html must
# never be served from an old cache.
@app.get("/")
def index():
    return FileResponse(ROOT / "web" / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=ROOT / "web"), name="web")

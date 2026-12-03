"""One run: for each direction, read new posts, let Jev pick the ones worth seeing, draft replies."""

import json
import logging
import random
import time
from datetime import datetime, timedelta, timezone

from . import prompts, scoring
from .config import Settings
from .db import DB
from .explain import explain, summary
from .llm import Meter, Refused
from .sources import Source

log = logging.getLogger(__name__)

QUERY_MAX_LEN = 480
FOLLOWING_LIMIT = 2_000
FOLLOWING_MAX_AGE = timedelta(days=7)
# Replying to the same person over and over reads as a reply guy; spread replies across people.
PER_AUTHOR_PER_DAY = 2
FRESH_FOR = timedelta(days=3)


def empty_profile() -> dict:
    return {"handle": "", "language": "en", "about_me": "", "background": "", "never_say": "", "voice": "", "sample_posts": [], "following": [],
            "mentions_per_day": 10, "directions": []}


def load_profile(db: DB) -> dict:
    return empty_profile() | (db.get_profile() or {})


MENTIONS = "Mentions"


def directions(profile: dict) -> list[dict]:
    """The directions to search this run, each with its own filter, sources and daily cap.

    Posts mentioning the handle are their own direction, since those are conversations the person is
    already in.
    """
    out = []
    for d in profile.get("directions") or []:
        if not d.get("enabled", True) or not (d.get("name") or "").strip():
            continue
        out.append({
            "name": d["name"].strip(),
            "want": d.get("want", ""),
            "language": profile.get("language") or "en",
            "reply_style": d.get("reply_style", ""),
            "accounts": [h for a in d.get("accounts", []) if (h := a.strip().lstrip("@"))],
            "use_following": bool(d.get("use_following")),
            "keywords": [k.strip() for k in d.get("keywords", []) if k.strip()],
            "per_day": int(d.get("per_day") or 10),
        })
    handle = (profile.get("handle") or "").lstrip("@")
    if handle and profile.get("mentions_enabled", True):
        out.append({
            "name": MENTIONS,
            "want": "Posts that mention me. I am already in these conversations; reply when there is "
                    "something to answer, thank or add.",
            "reply_style": "",
            "mentions_of": handle,
            "accounts": [],
            "keywords": [],
            "per_day": int(profile.get("mentions_per_day") or 10),
        })
    return out


def following_of(db: DB, source: Source, handle: str) -> list[str]:
    """Who `handle` follows, read again once a week, or only once if the source charges for it.
    A failed refresh falls back to the last list we had rather than dropping the direction for the day."""
    cached = db.get_following(handle)
    if cached and (getattr(source, "charges_for_following", False)
                   or datetime.now(timezone.utc) - datetime.fromisoformat(cached[1]) < FOLLOWING_MAX_AGE):
        return cached[0]
    try:
        accounts = source.following(handle, FOLLOWING_LIMIT)
    except Exception as e:
        log.warning("could not read who @%s follows: %s", handle, e)
        return cached[0] if cached else []
    db.save_following(handle, accounts)
    return accounts


PAGE = 20  # posts X returns per search request
COLUMN_SEARCHES = 6  # how many "Find more" runs, two pages each
# What a round spends its searches on first, and how often each kind is worth repeating (minutes).
MENTIONS_SEARCH, ACCOUNTS_SEARCH, KEYWORD_SEARCH, TOP_SEARCH = 0, 1, 2, 3
TOP_EVERY = 180
# A person posts a handful of times a day; checking each tracked account every two hours misses nothing
# worth replying to and leaves the round's searches for keywords, where people not yet followed show up.
ACCOUNTS_EVERY = 120


def build_queries(direction: dict) -> list[dict]:
    """A direction's searches. Original posts only, except mentions.

    Each is {key, query, top, kind, every, limit}: `key` names the search across days (the "Top" query
    text changes with its date), `every` is how many minutes apart it is worth running, `limit` the most
    posts to read from it at once.

    Accounts are read newest-first: everything they post is a candidate. Keywords are read newest-first
    and also through X's "Top" tab for the last two days, so a post that is taking off is found even
    when the newest-first window is full of noise; that ranking moves slowly, so it is checked less often.
    """
    tail = " -is:retweet -is:reply"

    def search(query, kind, top=False, every=0, limit=PAGE, key=None):
        return {"key": key or query, "query": query, "top": top, "kind": kind, "every": every, "limit": limit}

    if direction.get("mentions_of"):
        h = direction["mentions_of"]
        # Replies included: a reply that mentions me is a conversation I am already in.
        return [search(f"@{h} -from:{h} -is:retweet", MENTIONS_SEARCH)]

    def from_query(names: list[str]) -> str:
        return "(" + " OR ".join(f"from:{x}" for x in names) + ")" + tail

    queries = []
    chunk: list[str] = []
    for a in direction["accounts"]:
        if chunk and len(from_query(chunk + [a])) > QUERY_MAX_LEN:
            queries.append(search(from_query(chunk), ACCOUNTS_SEARCH, every=ACCOUNTS_EVERY, limit=2 * PAGE))
            chunk = []
        chunk.append(a)
    if chunk:
        queries.append(search(from_query(chunk), ACCOUNTS_SEARCH, every=ACCOUNTS_EVERY, limit=2 * PAGE))
    lang = direction.get("language") or "en"
    since = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%d")
    for kw in direction["keywords"]:
        queries.append(search(f"({kw}) lang:{lang}" + tail, KEYWORD_SEARCH))
        queries.append(search(f"({kw}) lang:{lang} since:{since}" + tail, TOP_SEARCH, top=True, every=TOP_EVERY,
                              key=f"top:({kw})"))
    return queries


def plan_round(plan: list[tuple[dict, list[dict]]], searched: dict[str, str], budget: int,
               now: datetime | None = None) -> list[tuple[dict, dict]]:
    """Which searches this round runs, as (direction, search), within `budget` search requests.

    Every search costs money or quota, so a round cannot run everything once the lists grow. Columns share
    the requests evenly: the next search always goes to the column that has used the fewest, and what a
    column has no search for goes to the others. A column starts with a keyword search if it has any, then
    goes in order of kind (tracked accounts, then keywords, then "Top"), and within a kind the one waited
    longest goes first, so the rest take turns over the next rounds.
    """
    now = now or datetime.now(timezone.utc)
    due = []
    for d, searches in plan:
        for s in searches:
            last = searched.get(s["key"])
            waited = (now - datetime.fromisoformat(last)).total_seconds() / 60 if last else float("inf")
            if waited >= s["every"]:
                due.append((s["kind"], -waited, d, s))
    due.sort(key=lambda x: x[:2])
    waiting: dict[str, list] = {}
    for kind, _, d, s in due:
        waiting.setdefault(d["name"], []).append((kind, d, s))
    for searches in waiting.values():
        keyword = next((x for x in searches if x[0] == KEYWORD_SEARCH), None)
        if keyword:
            searches.remove(keyword)
            searches.insert(0, keyword)
    # Between columns that have used the same, mentions go first, then the one searched longest ago.
    latest = {d["name"]: max((searched.get(s["key"], "") for s in searches), default="") for d, searches in plan}
    used = dict.fromkeys(waiting, 0)
    chosen = []
    while waiting:
        name = min(waiting, key=lambda n: (used[n], waiting[n][0][0] != MENTIONS_SEARCH, latest[n]))
        _, d, s = waiting[name].pop(0)
        if not waiting[name]:
            del waiting[name]
        cost = -(-s["limit"] // PAGE)
        if cost <= budget:
            chosen.append((d, s))
            budget -= cost
            used[name] += cost
    return chosen


def column_searches(plan: list[tuple[dict, list[dict]]], searched: dict[str, str]) -> list[tuple[dict, dict]]:
    """The searches behind "Find more" under one column: those waited longest for, whether due or not, reading further back."""
    further = [(d, [{**s, "kind": 0, "every": 0, "limit": 2 * PAGE} for s in searches]) for d, searches in plan]
    return plan_round(further, searched, 2 * COLUMN_SEARCHES)


def column_minutes(settings: Settings) -> int:
    """About how long "Find more" takes: its searches, then a draft for each post it keeps."""
    lo, _, hi = settings.search_gap_seconds.partition("-")
    wait = (float(lo or 0) + float(hi or lo or 0)) / 2
    return max(1, round((COLUMN_SEARCHES * (wait + 2) + MORE_AT_ONCE * (wait + 6) + 10) / 60))


def start_of_today() -> str:
    """Local midnight, in the UTC form the database stores times in."""
    midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone(timezone.utc).isoformat(timespec="seconds")


def gap(settings: Settings) -> float:
    """Seconds to wait between two requests to X: SEARCH_GAP_SECONDS, one number or a range."""
    lo, _, hi = settings.search_gap_seconds.partition("-")
    lo = float(lo or 0)
    return random.uniform(lo, float(hi or lo))


def run(db: DB, settings: Settings, source: Source, judge, drafter, meter: Meter, only: str = "") -> dict:
    """judge: something with judge_posts(about, posts) -> {id: answers}; drafter: ask_json(...).
    only: the one column to find more for. The person asked, so its daily cap does not apply."""
    run_id = db.start_run()
    stats = {"posts_read": 0, "posts_new": 0, "picked": 0, "x_cost_usd": 0.0}
    by_direction = {}
    try:
        profile = load_profile(db)
        handle = (profile.get("handle") or "").lstrip("@").lower()
        context = prompts.context_block(profile)
        dirs = [d for d in directions(profile) if only in ("", d["name"])]
        if handle and any(d.get("use_following") for d in dirs):
            follows = profile.get("following") or following_of(db, source, handle)
            for d in dirs:
                if d.get("use_following"):
                    d["accounts"] = list(dict.fromkeys(d["accounts"] + follows))
        plan = [(d, build_queries(d)) for d in dirs]
        chosen = (column_searches(plan, db.searched_at()) if only
                  else plan_round(plan, db.searched_at(), settings.searches_per_round))
        system = draft_system(db, profile)
        # Daily caps and "already said" count the whole day, since a day is many small rounds.
        today = start_of_today()
        picked_today = db.picked_by_direction(today)
        said_today = db.drafted_since(today)
        # Mentions are conversations I am already in, so they are neither capped nor counted.
        day_ago = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
        per_author = db.picked_by_author(day_ago, exclude_direction=MENTIONS)
        stats["searches"] = 0

        # 1. Read: every direction's searches, before any judging, so posts can be routed by content.
        # In the order chosen, so that reaching MAX_POSTS_PER_RUN does not cost the last columns their turn.
        found: dict[str, list[dict]] = {d["name"]: [] for d, _ in plan}
        ran = dict.fromkeys(found, 0)
        read_error = None
        for d, s in chosen:
            if stats["posts_read"] >= settings.max_posts_per_run:
                break
            if stats["searches"]:
                time.sleep(gap(settings))
            q, top = s["query"], s["top"]
            # "Top" results are not in time order, so they carry no cursor; dedup below handles repeats.
            try:
                res = source.search(q, None if top or only else db.get_since_id(q), s["limit"], top=top)
            except Exception as e:
                # Usually X's rate limit. The posts already read are stored as seen, so they must still
                # be judged this round or they are lost; the searches not run stay due for the next one.
                log.warning("run %s: stopped reading after %s searches: %s", run_id, stats["searches"], e)
                read_error = explain(e)
                break
            stats["searches"] += 1
            ran[d["name"]] += 1
            db.mark_searched(s["key"])
            stats["posts_read"] += len(res.posts)
            if res.newest_id and not top:
                db.set_since_id(q, res.newest_id)
            # A post already seen (by another direction or an earlier run) is not judged again.
            fresh = [p for p in db.insert_posts(res.posts) if p["author_username"].lower() != handle]
            found[d["name"]] += fresh
            stats["posts_new"] += len(fresh)

        # Posts an interrupted round left behind. They count as seen, so no search will bring them back.
        have = {p["id"] for posts in found.values() for p in posts}
        left = [] if only else [p for p in db.unscored(day_ago) if p["id"] not in have and p["author_username"].lower() != handle]
        if left and (column := next((d["name"] for d in dirs if not d.get("mentions_of")), None)):
            found[column] += left

        # A quiet search reaches back weeks. Scoring and drafting old news would be money for nothing.
        since = fresh_since()
        found = {name: [p for p in posts if not p["created_at"] or p["created_at"] >= since]
                 for name, posts in found.items()}

        # 2. Route: each post goes to exactly one column (see route()), already judged for it.
        judged = route(plan, found, profile, context, judge)
        if any(found.values()) and not any(answers for _, answers in judged.values()):
            # Otherwise the person would hear that nothing was worth their time. The next search tries these again.
            raise RuntimeError(getattr(judge, "problem", "") or "The new posts could not be scored. Try again in a few minutes")

        # 3. Pick and draft, column by column.
        for d, _ in plan:
            mine, answers = judged[d["name"]]
            if not mine:
                by_direction[d["name"]] = {"new": len(found[d["name"]]), "picked": 0}
                continue
            heats = {p["id"]: scoring.heat(p) for p in mine}
            scores = {pid: sc for pid, a in answers.items()
                      if (sc := scoring.final_score(a, heats[pid])) is not None}
            ranked = sorted((p for p in mine if p["id"] in scores), key=lambda p: scores[p["id"]], reverse=True)
            room = MORE_AT_ONCE if only else max(0, d["per_day"] - picked_today.get(d["name"], 0))
            picked, capped = [], set()
            for p in ranked:
                if scores[p["id"]] < settings.score_threshold or len(picked) >= room:
                    break
                author = p["author_username"].lower()
                if not d.get("mentions_of"):
                    if per_author.get(author, 0) >= PER_AUTHOR_PER_DAY:
                        capped.add(p["id"])
                        continue
                    per_author[author] = per_author.get(author, 0) + 1
                picked.append(p)
            picked_ids = {p["id"] for p in picked}
            name_authors(db, source, picked)
            picked = [p for p in picked if p["author_username"].lower() != handle]
            for p in ranked:
                if p["id"] not in picked_ids:
                    reason = f"Already suggested {PER_AUTHOR_PER_DAY} posts by this person today" if p["id"] in capped else ""
                    db.insert_item(p["id"], scores[p["id"]], reason, "", None, "skipped_by_ai", run_id,
                                   direction=d["name"], heat=heats[p["id"]],
                                   suggested_action=scoring.suggested_action(answers[p["id"]]))
            for post in picked:
                time.sleep(gap(settings))
                queue_post(db, settings, source, drafter, system, d, post, scores[post["id"]], heats[post["id"]],
                           scoring.suggested_action(answers[post["id"]]), run_id, said_today)
            stats["picked"] += len(picked)
            by_direction[d["name"]] = {"new": len(found[d["name"]]), "picked": len(picked)}
            log.info("run %s / %s: %s new, %s picked", run_id, d["name"], len(mine), len(picked))
        stats["x_cost_usd"] = getattr(source, "cost_usd", 0.0)
        held = sum(len(p) for name, p in spare_posts(db, settings).items() if only in ("", name))
        columns = [{"name": name, "searches": ran[name], **n} for name, n in by_direction.items()]
        db.finish_run(run_id, status="done", error=read_error, llm_cost_usd=meter.cost_usd, **stats,
                      columns=json.dumps(columns),
                      summary=summary(stats["posts_read"], stats["posts_new"], stats["picked"], held, read_error, only))
    except Exception as e:
        log.exception("run %s failed", run_id)
        stats["x_cost_usd"] = getattr(source, "cost_usd", 0.0)
        db.finish_run(run_id, status="failed", error=str(e), llm_cost_usd=meter.cost_usd, **stats,
                      summary=summary(0, 0, stats["picked"], 0, explain(e)))
        raise
    return {**stats, "run_id": run_id, "llm_cost_usd": meter.cost_usd, "directions": by_direction}


def name_authors(db: DB, source: Source, posts: list[dict]) -> None:
    """Some sources charge for author details, so they are fetched only for posts a person will see."""
    if posts and hasattr(source, "name_authors"):
        source.name_authors(posts)
        db.update_authors(posts)


def queue_post(db: DB, settings: Settings, source: Source, drafter, system: str, direction: dict, post: dict,
               score: int, heat: float | None, action: str, run_id: int, said_today: list[str]) -> None:
    """Draft replies to one post and put it in front of the person."""
    thread = fetch_thread(source, post["id"], settings.replies_per_post)
    reason, drafts = draft(post, thread, system, drafter, direction=direction, action=action, said_today=said_today)
    said_today += [x["text"] for x in drafts]
    db.insert_item(post["id"], score, reason, "", drafts, "pending", run_id, thread,
                   direction=direction["name"], heat=heat, suggested_action=action)


MORE_AT_ONCE = 5


def fresh_since() -> str:
    """Posts made before this are old news: they move out of the way, and are not offered as More."""
    return (datetime.now(timezone.utc) - FRESH_FOR).isoformat(timespec="seconds")


def spare_posts(db: DB, settings: Settings) -> dict[str, list[dict]]:
    """For each column, good posts already found and scored that went past its daily cap."""
    now = datetime.now(timezone.utc)
    seen = db.picked_by_author((now - timedelta(days=1)).isoformat(timespec="seconds"), exclude_direction=MENTIONS)
    out: dict[str, list[dict]] = {}
    for p in db.spare(settings.score_threshold, fresh_since()):
        author = p["author_username"].lower()
        if seen.get(author, 0) < PER_AUTHOR_PER_DAY:
            seen[author] = seen.get(author, 0) + 1
            out.setdefault(p["direction"], []).append(p)
    return out


def more(db: DB, settings: Settings, source: Source, drafter, name: str) -> int:
    """Draft the next few spare posts of one column. The person asked, so the daily cap does not apply."""
    profile = load_profile(db)
    direction = next((d for d in directions(profile) if d["name"] == name), None)
    posts = spare_posts(db, settings).get(name, [])[:MORE_AT_ONCE] if direction else []
    if not posts:
        return 0
    name_authors(db, source, posts)
    system, said_today = draft_system(db, profile), db.drafted_since(start_of_today())
    for p in posts:
        queue_post(db, settings, source, drafter, system, direction, p, p["score"], p["heat"],
                   p["suggested_action"] or "reply", p["run_id"], said_today)
    return len(posts)


def route(plan, found: dict, profile: dict, context: str, judge) -> dict:
    """Which column each new post belongs to, so no post shows up in two: {name: (posts, answers)}.

    - Mentions stay in mentions: I am already in that conversation.
    - Anything by someone a "people I follow" column tracks goes there, whichever search found it.
    - Everything else is judged against every topic column's "want" and goes where it scores highest;
      a tie stays with the column whose search found it.
    """
    dirs = [d for d, _ in plan]
    follow_dir = next((d for d in dirs if d.get("use_following")), None)
    tracked = {a.lower() for a in follow_dir["accounts"]} if follow_dir else set()
    topics = [d for d in dirs if not d.get("mentions_of") and d is not follow_dir]
    about = {d["name"]: prompts.profile_block(profile, d["want"]) + "\n\n" + context for d in dirs}

    fixed: dict[str, list[dict]] = {d["name"]: [] for d in dirs}
    pool: list[tuple[dict, str]] = []  # (post, name of the column that found it)
    for d in dirs:
        for p in found.get(d["name"], []):
            if d.get("mentions_of"):
                fixed[d["name"]].append(p)
            elif follow_dir and (p["author_username"].lower() in tracked
                                 # Found by name, even if the source has not said who wrote it yet.
                                 or d is follow_dir and p["matched_by"].startswith("(from:")):
                fixed[follow_dir["name"]].append(p)
            elif topics:
                pool.append((p, d["name"]))
            else:
                fixed[d["name"]].append(p)

    out = {d["name"]: ([], {}) for d in dirs}
    for d in dirs:
        if d not in topics and fixed[d["name"]]:
            out[d["name"]] = (fixed[d["name"]], judge.judge_posts(about[d["name"]], fixed[d["name"]]))

    if pool:
        posts = [p for p, _ in pool]
        per_topic = {d["name"]: judge.judge_posts(about[d["name"]], posts) for d in topics}
        for p, origin in pool:
            heat = scoring.heat(p)
            best, best_score = None, None
            for d in topics:
                a = per_topic[d["name"]].get(p["id"])
                sc = scoring.final_score(a, heat) if a is not None else None
                if sc is None:
                    continue
                if best is None or sc > best_score or (sc == best_score and d["name"] == origin):
                    best, best_score = d["name"], sc
            if best is None:
                continue  # unjudged; it stays unscored, as before
            posts_, answers = out[best]
            posts_.append(p)
            answers[p["id"]] = per_topic[best][p["id"]]
    return out


def draft_system(db: DB, profile: dict) -> str:
    """Built once per run so every draft call shares the same cached prefix."""
    return prompts.draft_system(profile, db.recent_feedback())


def fetch_thread(source: Source, post_id: str, limit: int) -> list[dict]:
    """Replies others left; a failure here should not cost us the pick."""
    if limit <= 0:
        return []
    try:
        return source.replies(post_id, limit)
    except Exception as e:
        log.warning("could not fetch replies for %s: %s", post_id, e)
        return []


def draft(post: dict, thread: list[dict], system: str, drafter, hint: str = "",
          direction: dict | None = None, action: str = "reply",
          said_today: list[str] | None = None) -> tuple[str, list[dict]]:
    """(reason, drafts)."""
    try:
        out = drafter.ask_json(system=system,
                               user=prompts.draft_user(post, thread, hint, direction, action, said_today),
                               schema=prompts.DRAFT_SCHEMA, name="reply_drafts")
    except Refused as e:
        log.warning("draft for %s declined (%s)", post["id"], e)
        return "", []
    return out["reason"], [d | {"text": d["text"].strip()} for d in out["drafts"]]


def redraft(db: DB, drafter, post_id: str, hint: str) -> list[dict]:
    item = db.get_item(post_id)
    if item is None:
        raise KeyError(post_id)
    profile = load_profile(db)
    system = draft_system(db, profile)
    post = {k: item[k] for k in ("author_username", "author_name", "author_bio", "author_followers", "text",
                                 "likes", "replies")}
    direction = next((d for d in directions(profile) if d["name"] == item.get("direction")), None)
    _, drafts = draft(post | {"id": post_id}, item["thread"], system, drafter, hint, direction,
                      item.get("suggested_action") or "reply")
    if drafts:
        db.update_drafts(post_id, drafts)
    return drafts

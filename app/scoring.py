"""Turn Jev's answers and a post's momentum into the one number the queue is sorted by.

score = 100 x worth  +  up to HEAT_POINTS x heat x on_topic

`worth` is Jev's answer to "would they be glad they saw this", asked against the direction's own
description, so it already weighs what that direction wants and skips. There is deliberately no
separate spam or self-promotion penalty: good news and launches read as "promotional" too, and for many
people those are the posts they want, while real junk already scores low on `worth`.

Relevance stays the gate: heat only adds points in proportion to how on-topic the post is, so a viral
post about something the person does not care about gains little, while a recent post that is taking
off in their area moves up the queue (a good reply there is seen by many more people).
"""

import math
from datetime import datetime, timezone

HEAT_POINTS = 25


def answer(answers: dict, key: str) -> float | None:
    v = (answers.get(key) or {}).get("noul")
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def heat(post: dict, now: datetime | None = None) -> float:
    """0-1: engagement per hour since posting, on a log scale (about 1,000 weighted/hour = 1).

    Replies weigh most because they mean a live conversation; reposts next; likes least.
    """
    now = now or datetime.now(timezone.utc)
    try:
        posted = datetime.fromisoformat(post.get("created_at", "").replace("Z", "+00:00"))
        if posted.tzinfo is None:
            posted = posted.replace(tzinfo=timezone.utc)
        hours = max(0.5, (now - posted).total_seconds() / 3600)
    except ValueError:
        return 0.0
    weighted = (post.get("likes") or 0) + 3 * (post.get("replies") or 0) + 2 * (post.get("reposts") or 0)
    return min(1.0, math.log10(1 + weighted / hours) / 3)


def final_score(answers: dict, post_heat: float) -> int | None:
    worth = answer(answers, "worth_seeing")
    if worth is None:
        return None
    on_topic = answer(answers, "on_topic")
    on_topic = worth if on_topic is None else on_topic
    return min(100, round(100 * worth + HEAT_POINTS * post_heat * on_topic))


REPOST_AT = 0.5


def suggested_action(answers: dict) -> str:
    """Repost with a take when Jev thinks the person's own followers are the better audience.

    Measured 2026-11-01 on 11 real posts: celebrations and small accounts 0.27-0.39, a 364k-follower
    interview, a 455-reply viral post, a research report and a popular open-source launch 0.51-0.57.
    """
    v = answer(answers, "repost_better")
    return "repost" if v is not None and v >= REPOST_AT else "reply"

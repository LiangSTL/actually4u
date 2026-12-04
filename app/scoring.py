"""Turn the answers about a post into its score.

A post has to pass two checks: it is what the column asks for (on_topic), and it says something concrete
(substance). Its score is the weaker of the two, so a post that is all slogan, or off topic, cannot make up
for it elsewhere. How fast a post is taking off only moves it up its column; it never gets a post in.
"""

import math
from datetime import datetime, timezone

HEAT_POINTS = 25  # how far up its column a post that is taking off can move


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


def final_score(answers: dict) -> int | None:
    checks = [answer(answers, "on_topic"), answer(answers, "substance")]
    return None if None in checks else round(100 * min(checks))


REPOST_AT = 0.5


def suggested_action(answers: dict) -> str:
    """Repost with a take when Jev thinks the person's own followers are the better audience.

    Measured 2026-11-01 on 11 real posts: celebrations and small accounts 0.27-0.39, a 364k-follower
    interview, a 455-reply viral post, a research report and a popular open-source launch 0.51-0.57.
    """
    v = answer(answers, "repost_better")
    return "repost" if v is not None and v >= REPOST_AT else "reply"

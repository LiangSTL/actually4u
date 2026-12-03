"""Fill a separate demo database with made-up posts, to look at the page without X or any model.

    DB_PATH=data/demo.db python scripts/seed_demo.py
    DB_PATH=data/demo.db python -m app.cli serve
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import load_settings  # noqa: E402
from app.db import DB  # noqa: E402
from app.setup import Direction  # noqa: E402
from app.sources.base import post  # noqa: E402

CLINICS, HIRING, FOLLOWING = "Clinic software", "People looking for work", "People I follow"

PROFILE = {
    "handle": "sam_tidepool",
    "about_me": "Founder of Tidepool. We fill cancelled clinic appointments automatically.",
    "background": "## Experience\nFive years as a nurse, then product at a health startup.\n\n"
                  "## What I believe\n- A reminder text prevents more no-shows than a cancellation fee does.",
    "never_say": "Revenue or customer names",
    "voice": "Short and plain, usually one line. Lowercase is fine.",
    "sample_posts": ["the front desk knew this three years ago"],
    "mentions_per_day": 10,
    "directions": [
        {"name": CLINICS, "want": "People who run or build software for clinics, talking about what breaks.",
         "keywords": ['"no-shows" clinic', '"front desk" (EHR OR scheduling)'], "accounts": [], "per_day": 10},
        {"name": HIRING, "want": "Engineers and designers who say they are open to a new role.",
         "keywords": ['"open to work" (engineer OR designer) health'], "accounts": [], "per_day": 10},
        {"name": FOLLOWING, "want": "News and questions from people I follow.", "use_following": True,
         "keywords": [], "accounts": [], "per_day": 10},
    ],
}


def p(id, user, name, text, hours=2.0, likes=0, replies=0, followers=2000, bio=""):
    created = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    return post(id=id, author_username=user, author_name=name, author_bio=bio, author_followers=followers,
                text=text, created_at=created, likes=likes, replies=replies)


def d(mode, text, used=""):
    return {"mode": mode, "text": text, "context_used": used}


# (column, score, heat, suggested action, why, post, replies, drafts)
SAMPLES = [
    (CLINICS, 92, 0.7, "reply", "Maya is describing the exact problem you worked on as a nurse.",
     p("1900000000000000001", "maya_runs_clinics", "Maya Chen",
       "Hot take: no-shows are not a patient problem. They are a scheduling problem.\n\nWe charged a $40 fee for a "
       "year. No-shows went down 2%. Then we texted people the day before and asked if they still wanted the slot. "
       "Down 31%.", 3, 412, 58),
     [p("1", "devon_ops", "Devon", "The fee mostly taught our patients to stop booking.", 2, 31, 2),
      p("2", "ari_k", "Ari Kaplan", "Which tool did you use for the texts?", 2, 12, 4),
      p("3", "nora_rn", "Nora", "asking instead of warning is the whole difference", 1.5, 88, 1)],
     [d("experience", "i was the nurse making those calls by hand. people were relieved someone asked",
        "Five years as a nurse"),
      d("question", "what did you do with the slots people gave back?")]),
    (CLINICS, 81, 0.3, "repost", "A clear claim about buyers and users that your own followers would argue with.",
     p("1900000000000000002", "tomas_builds", "Tomas Lind",
       "Every clinic tool is sold to the owner and used by the front desk. Those two people want opposite things.",
       6, 96, 14),
     [p("4", "lee_pm", "Lee", "same in restaurants", 5, 9, 0)],
     [d("take", "and the front desk decides whether it gets used on day two"),
      d("quick", "the demo is for one, the login is for the other")]),
    (HIRING, 78, 0.2, "reply", "A designer with clinic experience who just became available.",
     p("1900000000000000003", "ines_draws", "Ines Moreau",
       "Friday was my last day after four years designing patient intake. Taking two weeks off, then looking for "
       "a small team that ships.", 9, 140, 22),
     [],
     [d("congrats", "four years of intake forms is a rare skill. enjoy the two weeks, then i'd love to talk"),
      d("question", "what would you want the next team to look like?")]),
    (FOLLOWING, 88, 0.6, "reply", "Jules just closed a round after a long search.",
     p("1900000000000000004", "jules_founder", "Jules Ortega",
       "We just closed our seed round! 18 months of no's and finally a yes from people who get it.", 6, 980, 140),
     [p("5", "lee_vc", "Lee Park", "Well deserved, congrats Jules", 5, 40, 0)],
     [d("congrats", "congrats Jules, 18 months of no's makes this one sweeter"),
      d("quick", "huge. go build")]),
    (FOLLOWING, 71, 0.1, "reply", "An open question you have a real answer to.",
     p("1900000000000000005", "priya_writes", "Priya Nair",
       "What is one thing you stopped doing this year that made your company better?", 4, 33, 27),
     [p("6", "omar_h", "Omar", "weekly all-hands", 3, 11, 1)],
     [d("experience", "demos over video. we sit at the front desk for a morning instead", "Five years as a nurse")]),
]


def main() -> None:
    db = DB(load_settings().db_path)
    db.save_profile(PROFILE | {"directions": [Direction(**x).model_dump() for x in PROFILE["directions"]]})
    for direction, score, heat, action, why, item_post, thread, drafts in SAMPLES:
        db.insert_posts([item_post])
        db.insert_item(item_post["id"], score, why, "", drafts, "pending", 0, thread, direction=direction,
                       heat=heat, suggested_action=action)
    print(f"Added {len(SAMPLES)} made-up posts to {db.path}")


if __name__ == "__main__":
    main()

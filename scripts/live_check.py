"""Run the real judge and drafter on a JSON file of posts, without reading X. Uses your saved profile.

    JEV_API_KEY=... OPENAI_API_KEY=... python scripts/live_check.py posts.json [--draft-top 3]

Prints each post's score, the drafts for the best ones, and what the run cost. The posts file is a
list of {id, author_username, author_name, author_followers, text}; replies are not fetched.
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import pipeline, prompts, scoring  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.db import DB  # noqa: E402
from app.jev import JevTriage  # noqa: E402
from app.llm import Meter, make_drafter  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("posts")
    ap.add_argument("--draft-top", type=int, default=3)
    args = ap.parse_args()

    settings = load_settings()
    profile = pipeline.load_profile(DB(settings.db_path))
    posts = json.loads(Path(args.posts).read_text())

    judge_meter, draft_meter = Meter(), Meter()
    direction = pipeline.directions(profile)[0]
    print(f"== direction: {direction['name']}")
    about = prompts.profile_block(profile, direction["want"]) + "\n\n" + prompts.context_block(profile)
    t0 = time.time()
    answers = JevTriage(settings.jev_api_key, settings.jev_model, judge_meter).judge_posts(about, posts)
    scores = {pid: scoring.final_score(a, scoring.heat(p)) for p in posts if (pid := p["id"]) in answers
              for a in [answers[pid]]}
    judge_secs = time.time() - t0

    ranked = sorted(posts, key=lambda p: scores.get(p["id"], -1), reverse=True)
    print(f"== Jev scored {len(scores)}/{len(posts)} posts in {judge_secs:.1f}s")
    for p in ranked:
        print(f"{scores.get(p['id'], '--'):>4}  @{p['author_username']}: {' '.join(p['text'].split())[:90]}")

    drafter = make_drafter(settings, draft_meter)
    system = prompts.draft_system(profile, [])
    said_today: list[str] = []
    for p in ranked[: args.draft_top]:
        t0 = time.time()
        action = scoring.suggested_action(answers.get(p["id"], {}))
        reason, drafts = pipeline.draft(p, [], system, drafter, direction=direction, action=action,
                                        said_today=said_today)
        said_today += [d["text"] for d in drafts[:1]]
        print(f"\n== @{p['author_username']} (score {scores.get(p['id'])}, {time.time() - t0:.1f}s)"
              f"  suggested: {action}\nwhy: {reason}")
        for d in drafts:
            print(f"- [{d['mode']}] ({len(d['text'])} characters) {d['text']}\n  background used: {d['context_used'] or 'none'}")

    n = len(posts)
    d = min(args.draft_top, n)
    print(f"\n== cost: Jev ${judge_meter.cost_usd:.5f} for {n} posts "
          f"({judge_meter.input_tokens / max(1, judge_meter.calls):.0f} tokens/post); "
          f"{settings.draft_model} ${draft_meter.cost_usd:.5f} for {d} posts "
          f"({draft_meter.input_tokens / max(1, d):.0f} in / {draft_meter.output_tokens / max(1, d):.0f} out per post)")
    print(f"   per post: judge ${judge_meter.cost_usd / max(1, n):.6f}, draft ${draft_meter.cost_usd / max(1, d):.5f}")


if __name__ == "__main__":
    main()

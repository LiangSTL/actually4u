"""python -m app.cli serve | run | check | import-profile | queries"""

import argparse
import json
import logging
import os
from pathlib import Path

from . import sources
from .setup import keys


def check(settings, profile: dict) -> bool:
    """Print what is ready. Never prints a key, so the output is safe to show an AI."""
    steps = keys(settings) + [
        ("X handle", bool(profile["handle"])),
        ("Background", bool(profile["background"])),
        ("At least one column", bool(profile["directions"])),
    ]
    for name, ok in steps:
        print(f"[{'ok' if ok else 'missing'}] {name}")
    return all(ok for _, ok in steps)


def main() -> None:
    parser = argparse.ArgumentParser(prog="actually4u")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="Start the review page (and the daily run)")
    # Hosts such as Railway say which port to listen on through $PORT.
    serve.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8765)))
    sub.add_parser("run", help="Fetch, pick and draft once, then exit")
    sub.add_parser("queries", help="Print the X search queries built from your profile")
    sub.add_parser("check", help="Show what is set up and what is missing")
    imp = sub.add_parser("import-profile", help="Save the JSON answers from the setup interview")
    imp.add_argument("file")
    if mine := sources.local():
        mine.add_commands(sub)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    from . import pipeline
    from .config import load_settings
    from .db import DB

    settings = load_settings()
    db = DB(settings.db_path)

    if hasattr(args, "run"):
        args.run(args)
    elif args.cmd == "serve":
        import uvicorn
        if settings.host not in ("127.0.0.1", "localhost") and not settings.app_password:
            raise SystemExit("HOST makes the page reachable from other devices; set APP_PASSWORD first.")
        uvicorn.run("app.server:app", host=settings.host, port=args.port)
    elif args.cmd == "run":
        from .jev import JevTriage
        from .llm import Meter, make_drafter
        meter = Meter()
        judge = JevTriage(settings.jev_api_key, settings.jev_model, meter)
        stats = pipeline.run(db, settings, sources.make_source(settings), judge, make_drafter(settings, meter), meter)
        print(json.dumps(stats, indent=2))
    elif args.cmd == "check":
        raise SystemExit(0 if check(settings, pipeline.load_profile(db)) else 1)
    elif args.cmd == "import-profile":
        from .setup import read_answers
        try:
            profile = read_answers(Path(args.file).read_text(encoding="utf-8"), pipeline.load_profile(db))
        except ValueError as e:
            raise SystemExit(str(e))
        db.save_profile(profile)
        print(f"Saved. Columns: {', '.join(d['name'] for d in profile['directions']) or 'none yet'}")
    elif args.cmd == "queries":
        for d in pipeline.directions(pipeline.load_profile(db)):
            print(f"# {d['name']} (up to {d['per_day']} a day)")
            for s in pipeline.build_queries(d):
                when = f"every {s['every']} min" if s["every"] else "every round"
                print(f"{s['query']}    [{'Top' if s['top'] else 'Latest'}, {when}, up to {s['limit']} posts]")


if __name__ == "__main__":
    main()

"""Triage with Jev (TypeSafe System One): one call per post, a 0-1 answer per question.

Jev bills input only (about $0.042 per 1M tokens) and returns scores, not text, so it judges
which posts are worth seeing; app/scoring.py turns its answers into the queue order, and the drafter
writes the reply when asked.
"""

import asyncio
import logging

import httpx

from .llm import Meter

log = logging.getLogger(__name__)

ENDPOINT = "https://api.typesafe.ai/v1/systemone"
CONCURRENCY = 10
MAX_POST_CHARS = 2_000

QUESTIONS = {
    "on_topic": {
        "type": "noul",
        "instructions": (
            "The POST is what ABOUT ME asks for under what_i_want_to_see, and is not something it says to skip. "
            "Mentioning a keyword in passing is not enough."
        ),
    },
    "substance": {
        "type": "noul",
        "instructions": (
            "The POST itself gives the reader at least one concrete thing: news, a fact or number, first-hand experience, "
            "a method or resource, an event to go to, a person or job to contact, a real question about a specific problem, "
            "or an opinion with a reason behind it. A slogan, vague praise, a joke with no point, engagement bait, or a post "
            "that means nothing without its link or image gives none of these."
        ),
    },
    "repost_better": {
        "type": "noul",
        "instructions": (
            "For the person under ABOUT ME, reposting the POST to their own followers with a short take of "
            "theirs would do more good than replying under it: the post is worth their own audience seeing, "
            "and a take on it would stand on its own. A reply is better when the point is talking with the "
            "author, or when a reply would be seen (a smaller account, few replies so far)."
        ),
    },
}


def state_for(about: str, post: dict) -> str:
    # Some sources only learn who wrote a post once it has been picked.
    author = (f" by @{post['author_username']} ({post['author_name']}; bio: {post.get('author_bio', '')}; "
              f"{post.get('author_followers', 0)} followers)") if post.get("author_name") else ""
    return (
        f"ABOUT ME\n{about}\n\n"
        f"POST{author}\n"
        f"{post['text'][:MAX_POST_CHARS]}\n"
        f"So far: {post.get('likes') or 0} likes, {post.get('replies') or 0} replies"
    )


class JevTriage:
    def __init__(self, api_key: str, model: str = "jev-latest", meter: Meter | None = None,
                 transport: httpx.AsyncBaseTransport | None = None):
        if not api_key:
            raise RuntimeError("JEV_API_KEY is not set. Add it to .env.")
        self.api_key = api_key
        self.model = model
        self.meter = meter or Meter()
        self.transport = transport
        self.problem = ""

    def judge_posts(self, about: str, posts: list[dict]) -> dict[str, dict]:
        """Post id -> Jev's answers ({question: {"noul": 0-1}}). Posts Jev could not answer are left out."""
        return asyncio.run(self._judge_posts(about, posts))

    async def _judge_posts(self, about: str, posts: list[dict]) -> dict[str, dict]:
        sem = asyncio.Semaphore(CONCURRENCY)
        async with httpx.AsyncClient(timeout=30, transport=self.transport) as client:
            async def one(post):
                async with sem:
                    return post["id"], await self._ask(client, state_for(about, post))
            results = await asyncio.gather(*(one(p) for p in posts))
        return {pid: s for pid, s in results if s is not None}

    async def _ask(self, client: httpx.AsyncClient, state: str) -> dict | None:
        try:
            r = await client.post(
                ENDPOINT,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "state": state, "questions": QUESTIONS},
            )
            r.raise_for_status()
            body = r.json()
        except Exception as e:  # one bad call should not sink the run
            log.warning("jev call failed: %s", e)
            self.problem = "Jev could not score the posts. Check JEV_API_KEY and its credit, or try again in a few minutes"
            return None
        usage = body.get("usage") or {}
        self.meter.add(self.model, int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0))
        answers = body.get("answers")
        return answers if isinstance(answers, dict) and answers else None

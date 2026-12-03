"""The official X API, pay per use. https://docs.x.com/x-api/getting-started/pricing

X charges for every post and every author it returns, and an author costs twice as much as a post. So
searches ask for posts only. Authors are looked up later, for the few posts a person will see, and
remembered in a file. Until then an author is known only as "user-<id>" (no X handle contains a hyphen).
"""

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from .base import SearchResult, post

API = "https://api.x.com/2"
POST_USD, USER_USD = 0.005, 0.010
USER_FIELDS = "name,username,description,public_metrics"
# Ways to ask for posts, best first. X renamed its fields in 2026, its docs still mix both, and its definition leaves
# out author_id (which its own examples use). If one is refused the next is tried; the second also pays for authors.
POST_FIELDS = [
    {"post.fields": "created_at,public_metrics,author_id,note_post"},
    {"post.fields": "created_at,public_metrics,note_post", "expansions": "author_id", "user.fields": USER_FIELDS},
    {"tweet.fields": "created_at,public_metrics,author_id,note_tweet"},
]
SINCE = re.compile(r"\s*since:(\d{4}-\d\d-\d\d)")
SEARCHABLE = timedelta(days=6, hours=20)  # recent search covers seven days

WHAT_TO_DO = {
    401: "X did not accept the token. Check X_BEARER_TOKEN",
    402: "You are out of X credits. Add some at console.x.com",
    429: "X asks for a break. Try again in 15 minutes",
}


def _posted_at(post_id: str) -> datetime:
    """X post ids start with the time they were made."""
    return datetime.fromtimestamp(((int(post_id) >> 22) + 1288834974657) / 1000, timezone.utc)


class BadRequest(RuntimeError):
    pass


class XApiSource:
    name = "x_api"
    charges_for_following = True

    def __init__(self, token: str, authors_file: Path, client: httpx.Client | None = None):
        if not token:
            raise RuntimeError("X_BEARER_TOKEN is not set. Get one at https://console.x.com and add it to .env.")
        self.client = client or httpx.Client(timeout=30)
        self.headers = {"Authorization": f"Bearer {token}"}
        self.authors_file = authors_file
        self.authors: dict[str, dict] = json.loads(authors_file.read_text()) if authors_file.exists() else {}
        self.cost_usd = 0.0
        self.post_fields = POST_FIELDS

    def search(self, query: str, since_id: str | None, limit: int, top: bool = False) -> SearchResult:
        params = {"max_results": max(10, min(100, limit)), "sort_order": "relevancy" if top else "recency"}
        now = datetime.now(timezone.utc)
        if since := SINCE.search(query):  # the API takes dates as a parameter, not in the query
            params["start_time"] = f"{since[1]}T00:00:00Z"
        elif since_id and now - _posted_at(since_id) < SEARCHABLE:
            params["since_id"] = since_id
        params["query"] = SINCE.sub("", query)
        for i, fields in enumerate(self.post_fields):
            try:
                body = self._get("/tweets/search/recent", params | fields)
                self.post_fields = self.post_fields[i:]  # only once one works: a bad query is refused every way
                break
            except BadRequest:
                if i == len(self.post_fields) - 1:
                    raise
        self._remember(body.get("includes", {}).get("users", []))
        posts = body.get("data", [])
        self.cost_usd += len(posts) * POST_USD
        out = [self._post(t, query) for t in posts]
        return SearchResult(out, max((p["id"] for p in out), key=int, default=None))

    def replies(self, post_id: str, limit: int) -> list[dict]:
        found = self.search(f"conversation_id:{post_id} is:reply", None, limit, top=True).posts
        return found[:limit]

    def following(self, handle: str, limit: int) -> list[str]:
        me = self._get(f"/users/by/username/{handle}", {"user.fields": USER_FIELDS})["data"]
        found = self._remember([me])
        token = None
        while len(found) <= limit:
            page = self._get(f"/users/{me['id']}/following", {"max_results": min(1000, limit), "user.fields": USER_FIELDS}
                             | ({"pagination_token": token} if token else {}))
            found += self._remember(page.get("data", []))
            token = page.get("meta", {}).get("next_token")
            if not token:
                break
        return [u["username"] for u in found[1:limit + 1]]

    def name_authors(self, posts: list[dict]) -> None:
        """Fill in who wrote these posts."""
        ids = {p["author_username"].removeprefix("user-") for p in posts if p["author_username"].startswith("user-")}
        unknown = sorted(i for i in ids - self.authors.keys() if i.isdigit())
        for i in range(0, len(unknown), 100):
            self._remember(self._get("/users", {"ids": ",".join(unknown[i:i + 100]),
                                                "user.fields": USER_FIELDS}).get("data", []))
        for p in posts:
            if author := self.authors.get(p["author_username"].removeprefix("user-")):
                p.update(_author(author), url=f"https://x.com/{author['username']}/status/{p['id']}")

    def _remember(self, users: list[dict]) -> list[dict]:
        if not users:
            return users
        self.cost_usd += len(users) * USER_USD
        self.authors |= {u["id"]: u for u in users}
        self.authors_file.parent.mkdir(parents=True, exist_ok=True)
        self.authors_file.write_text(json.dumps(self.authors))
        return users

    def _post(self, t: dict, matched_by: str) -> dict:
        m = t.get("public_metrics") or {}
        author_id = t.get("author_id") or f"of-{t['id']}"
        author = self.authors.get(author_id, {"username": f"user-{author_id}"})
        return post(id=t["id"], text=(t.get("note_post") or t.get("note_tweet") or t)["text"], created_at=t.get("created_at", ""),
                    likes=m.get("like_count"), replies=m.get("reply_count"), reposts=m.get("repost_count", m.get("retweet_count")),
                    matched_by=matched_by, **_author(author))

    def _get(self, path: str, params: dict) -> dict:
        r = self.client.get(API + path, params=params, headers=self.headers)
        if r.is_error:
            try:
                body = r.json()
                detail = body.get("detail") or body.get("title") or body["errors"][0]["message"]
            except (ValueError, KeyError, IndexError):
                detail = r.reason_phrase
            said = f"X API {r.status_code}: {detail}"
            if r.status_code in WHAT_TO_DO:
                said = f"{WHAT_TO_DO[r.status_code]} ({said})"
            raise (BadRequest if r.status_code == 400 else RuntimeError)(said)
        return r.json()


def _author(u: dict) -> dict:
    return {"author_username": u["username"], "author_name": u.get("name", ""), "author_bio": u.get("description", ""),
            "author_followers": (u.get("public_metrics") or {}).get("followers_count", 0)}

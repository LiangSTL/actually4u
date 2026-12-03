from dataclasses import dataclass, field
from html import unescape
from typing import Protocol


@dataclass
class SearchResult:
    posts: list[dict] = field(default_factory=list)   # normalized post dicts, newest first
    newest_id: str | None = None


class Source(Protocol):
    name: str
    cost_usd: float  # spent so far

    def search(self, query: str, since_id: str | None, limit: int, top: bool = False) -> SearchResult:
        """Up to `limit` posts matching `query`: newest first and newer than `since_id`, or with
        `top`, X's "Top" ranking (popular first, no cursor)."""
        ...

    def replies(self, post_id: str, limit: int) -> list[dict]:
        """Return up to `limit` replies other people already left under a post."""
        ...

    def following(self, handle: str, limit: int) -> list[str]:
        """Handles the account follows, most recently followed first."""
        ...


def post(*, id, author_username, text, author_name="", author_bio="", author_followers=0,
         created_at="", likes=0, replies=0, reposts=0, matched_by="") -> dict:
    return {
        "id": str(id),
        "author_username": author_username,
        "author_name": author_name,
        "author_bio": author_bio,
        "author_followers": author_followers or 0,
        "text": unescape(text),  # X sends & < > as HTML entities
        "created_at": created_at,
        "url": f"https://x.com/{author_username}/status/{id}",
        "likes": likes or 0,
        "replies": replies or 0,
        "reposts": reposts or 0,
        "matched_by": matched_by,
    }

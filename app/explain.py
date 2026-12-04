"""What happened and why, in words for the person using the page."""

import httpx

LATER = "Try again in a few minutes"


def explain(e: Exception) -> str:
    """Why something failed, and what to do about it. No full stop: it goes into longer sentences."""
    company = type(e).__module__.split(".")[0]
    if company in ("openai", "anthropic"):
        code, text = getattr(e, "status_code", None), str(e)
        if code == 402 or "insufficient_quota" in text or "credit balance" in text:
            return "Your AI account is out of credit. Add some where you got the key"
        if code in (401, 403):
            return "Your AI key was not accepted. Check AI_API_KEY"
        if code == 404:
            return "Your AI key cannot use this model. Check DRAFT_MODEL and SCORE_MODEL"
        if code == 429:
            return f"The AI company asks for a break. {LATER}"
        if code and code < 500:
            return f"The AI company refused the request ({text[:200]})"
        return f"The AI company is not answering. {LATER}"
    if isinstance(e, httpx.TransportError):
        return f"The connection failed. {LATER}"
    if type(e) is RuntimeError and str(e):  # written by this app, for people
        return str(e)
    return f"Something unexpected happened ({type(e).__name__}: {str(e)[:200]})"


def posts(n: int, kind: str = "") -> str:
    return f"{n} {kind}{'post' if n == 1 else 'posts'}"


def summary(read: int, new: int, picked: int, error: str | None, full: bool = False) -> str:
    """One search, for the top of the page.
    `full`: every column had enough posts waiting, so X was not searched."""
    if error and not read and not picked:
        return f"The search did not work. {error}."
    if picked:
        said = (f"Read {posts(new, 'new ')}, " if new else "") + f"{picked} {'is' if picked == 1 else 'are'} worth your time."
    elif new:
        said = f"Read {posts(new, 'new ')}. Nothing in there was worth your time."
    elif full:
        said = "Every column has enough posts waiting, so there was no need to search. Press Find more under a column to search it anyway."
    else:
        said = "Nothing new on X since the search before."
    return said + (f" It stopped early. {error}." if error else "")

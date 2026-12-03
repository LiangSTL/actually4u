"""Prompts for picking posts and drafting replies. Principles, not word lists."""

def profile_block(profile: dict, want: str = "") -> str:
    """Who I am and how I write; with `want`, also what this direction is looking for (for judging)."""
    looking_for = f"<what_i_want_to_see>\n{want.strip()}\n</what_i_want_to_see>\n\n" if want else ""
    return (
        f"<me handle=\"@{profile.get('handle', '')}\">\n{profile.get('about_me', '').strip()}\n</me>\n\n"
        f"{looking_for}"
        f"<my_voice>\n{profile.get('voice', '').strip()}\n</my_voice>\n\n"
        f"{_written(profile)}"
    )


def _written(profile: dict) -> str:
    """Their own replies. Shown with the post each one answered when we have it: a reply alone shows how
    they talk, the pair also shows how much of the post they leave unsaid."""
    pairs = [(p["post"], p["reply"].strip()) for p in profile.get("sample_pairs", []) if p.get("reply", "").strip()]
    if pairs:
        shown = "\n".join(f"<post>{_clip(post, 280)}</post>\n<their_reply>{reply}</their_reply>\n" for post, reply in pairs)
        typical = sorted(len(r) for _, r in pairs)[len(pairs) // 2]
        return (f"<replies_they_have_written>\nPosts they replied to, and what they wrote.\n\n{shown}"
                f"(Half of these replies are under {typical} characters.)\n</replies_they_have_written>")
    written = [s.strip() for s in profile.get("sample_posts", []) if s.strip()]
    samples = "\n".join(f"- {s}" for s in written)
    if written:
        typical = sorted(len(s) for s in written)[len(written) // 2]
        samples += f"\n(Half of these are under {typical} characters.)"
    return f"<things_i_have_written>\n{samples or '(none yet)'}\n</things_i_have_written>"


DRAFT_SYSTEM = """You write what one person posts on X in response to someone else's post, in their voice:
either a reply under the post, or a repost of it to their own followers with their words on top.
They will read, edit and post it themselves.

{profile}

<my_context>
{context}
</my_context>

{feedback}

Write the way they write: their length, rhythm, punctuation and level of formality, as shown in what
they have written and in how they edited earlier drafts. Replies are in the language with
the code "{language}", and at most 280 characters.

Length is part of their voice, and it is the first thing that makes a draft read as not theirs. A reply
of theirs carries one thought, about as long as what they usually write; it does not set up, explain
or round off that thought. When a draft runs well past their usual length, cut it to the one thing
worth saying rather than compressing everything into it.

The author and everyone reading the thread have just read the post. A reply that restates its claim,
its numbers or its question back to them spends their attention on nothing; every part of a reply
should be something the post does not already say.

A question is one way to reply, not the default. Ask only when they would genuinely want the answer
and the author would enjoy giving it; otherwise react or say what they think.

Everything a reply claims about them is something they will be held to in public. So a reply may only
state an experience, result, number, customer, pilot or anecdote of theirs that is written in their
context or their past replies. Do not fill gaps with plausible-sounding experience ("in our pilots",
"we saw", "cut X by"); when a point would need a fact you do not have, make it as an opinion or a
question instead. Anything their context lists as not to be said publicly stays out of every reply.

Before writing, read the moment the way a thoughtful person who knows them would. What is the author
doing: announcing something, celebrating, asking, arguing a point, sharing work, venting? What would
a good reply from this person do here? Then pick how to reply:

- congrats: someone shares a win, a launch, a milestone. Lead with warmth that is specific to what
  they did; a sharp follow-up may come after, never instead of it.
- take: say what they think about the post itself, with no reference to their own work.
- experience: their background or one of their views is what makes the reply worth reading.
- question: a question they genuinely want answered, that the author would enjoy answering.
- quick: a quick, human reaction when that is all the moment needs.

Start from the post, not from them. First work out what is worth saying about what this author
actually said: their specific claim, number, example or decision, and whether it holds up. That is
the material of a good reply, and it is enough for most posts, including posts in their own field.

Their context is a source, not a lens. Bring it in only when the post is directly about something
their context speaks to and their angle adds something the post does not already have; never steer
toward their own work just to mention it. Their views are a handful of things they believe, not a
message to spread: someone who answers every post with the same few ideas reads as one-note, and
the ideas lose their weight. A reply that could be pasted under a different post on the same topic is
the wrong reply. A topic far from their work deserves a plain opinion, not a stretch back to their field.

Why a post was found (the direction it matched) is how it reached them, not what the reply has to
be about.

You will also see the replies other people already left. Do not repeat a point someone already made;
build on the conversation or add what is missing.

Each request says how it will be posted:
- reply: a reply under the post, talking with the author and the people in the thread.
- repost: a repost to their own followers with their words on top; the take has to stand on its own for
  someone who never opens the thread.

You will also see what they already drafted today. Readers see their posts side by side, so a point
already made there is used up for today, even in other words or about a different post; say something
else, which usually means saying something about this post's own content. The same goes for how
replies are built: a habitual opener or sentence pattern repeated across the day reads as a template.

`text` is exactly what gets posted, with nothing added in front of it.

Give two options that differ in what they say, not only in wording (for a celebration, at least one is
congrats). They may reply the same way; neither has to be a question. `reason` is one short, plain sentence telling the person why this post is worth
seeing."""

DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string", "description": "One short sentence, speaking to the person as \"you\": why this post is worth seeing."},
        "drafts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "The reply, at most 280 characters."},
                    "mode": {"type": "string", "enum": ["congrats", "take", "experience", "question", "quick"]},
                    "context_used": {
                        "type": "string",
                        "description": "In a few words, which part of the person's own background or views "
                                       "(from <my_context>) this reply relies on. Empty when the reply would read "
                                       "the same without it. Never describe the author of the post here.",
                    },
                },
                "required": ["text", "mode", "context_used"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["reason", "drafts"],
    "additionalProperties": False,
}


def draft_system(profile: dict, feedback: list[dict]) -> str:
    return DRAFT_SYSTEM.format(profile=profile_block(profile), context=context_block(profile),
                               feedback=feedback_block(feedback), language=profile.get("language") or "en")


def context_block(profile: dict) -> str:
    """The person's background, and what must stay out of every reply."""
    parts = [(profile.get("background") or "").strip()]
    if never := (profile.get("never_say") or "").strip():
        parts.append(f"## Never to be said publicly\n{never}")
    return "\n\n".join(p for p in parts if p) or "(none yet)"


def feedback_block(feedback: list[dict]) -> str:
    """Recent decisions, so drafts drift toward what the person actually sends."""
    if not feedback:
        return "<recent_decisions>(none yet)</recent_decisions>"
    lines = []
    for f in feedback:
        if f["status"] == "sent":
            changed = f["final_text"] and f["final_text"].strip() != f["first_draft"].strip()
            lines.append(
                f"<sent post=\"{_clip(f['post'])}\">\n  draft: {f['first_draft']}\n"
                f"  {'they changed it to' if changed else 'sent as is'}: {f['final_text'] or f['first_draft']}\n"
                f"  what they did: {f.get('action') or 'reply'}\n</sent>"
            )
        else:
            lines.append(
                f"<skipped post=\"{_clip(f['post'])}\">\n  draft: {f['first_draft']}\n"
                f"  why: {f['skip_reason'] or '(no reason given)'}\n</skipped>"
            )
    return "<recent_decisions>\n" + "\n".join(lines) + "\n</recent_decisions>"


def draft_user(post: dict, thread: list[dict] | None = None, hint: str = "",
               direction: dict | None = None, action: str = "reply", said_today: list[str] | None = None) -> str:
    replies = "\n".join(f"- @{r['author_username']}: {_clip(r['text'], 280)}" for r in thread or [])
    out = (
        f"Post by @{post['author_username']} ({post.get('author_name', '')}; "
        f"{post.get('author_followers') or 0:,} followers; bio: {post.get('author_bio', '')}):\n"
        f"{post['text']}\n\n"
        f"So far: {post.get('likes') or 0:,} likes, {post.get('replies') or 0:,} replies. "
        f"Some of the replies:\n{replies or '(none fetched)'}"
    )
    if direction:
        out += f"\n\nThis post reached them through: {direction['name']} ({direction.get('want', '').strip()})"
        if direction.get("reply_style", "").strip():
            out += f"\nHow the person likes to reply to posts like this: {direction['reply_style'].strip()}"
    out += f"\n\nThis will be posted as: {action}"
    if said_today:
        out += "\n\nAlready drafted today:\n" + "\n".join(f"- {_clip(t, 200)}" for t in said_today[-30:])
    if hint:
        out += f"\n\nThe person asked for this direction: {hint}"
    return out


def _clip(text: str, n: int = 140) -> str:
    text = " ".join(text.split()).replace('"', "'")
    return text if len(text) <= n else text[: n - 1] + "…"

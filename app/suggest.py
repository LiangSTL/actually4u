"""Turn a direction's purpose ("I'm hiring, show me hiring posts") into X search queries to start from."""

SYSTEM = """You turn what someone wants to see on X into search queries for X's search box.

Write the queries the posts they want would actually match: the words and phrases people use when
they write those posts, not the category name. Someone hiring wants posts like "we're hiring a founding
engineer" and "looking for my first designer", not posts containing the word "recruitment". Cover the
different ways such posts are written, and the different people who write them.

Use X search syntax where it helps: "exact phrase", OR inside parentheses, and -word to drop a common
kind of noise. Do not add lang:, -is:retweet or -is:reply; those are added later. Each query should be
specific enough that most of what it returns is relevant, since every result costs money to read.

For each query, `why` is a short note on what kind of post it catches."""

SCHEMA = {
    "type": "object",
    "properties": {
        "queries": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "why": {"type": "string"},
                },
                "required": ["query", "why"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["queries"],
    "additionalProperties": False,
}


def suggest_queries(drafter, name: str, want: str, existing: list[str]) -> list[dict]:
    user = f"Direction: {name}\nWhat they want to see:\n{want.strip()}\n\nWrite 8 to 12 queries."
    if existing:
        user += "\n\nThey already search for these; add different ones:\n" + "\n".join(f"- {q}" for q in existing)
    out = drafter.ask_json(system=SYSTEM, user=user, schema=SCHEMA, name="search_queries")
    seen = {q.strip().lower() for q in existing}
    result = []
    for q in out["queries"]:
        text = q["query"].strip()
        if text and text.lower() not in seen:
            seen.add(text.lower())
            result.append({"query": text, "why": q["why"].strip()})
    return result

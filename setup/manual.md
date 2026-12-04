# More ways to run it

## Look around first

No keys, made-up posts. Needs Python 3.12 or newer.

```bash
git clone https://github.com/LiangSTL/actually4u.git
cd actually4u
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
DB_PATH=data/demo.db .venv/bin/python scripts/seed_demo.py
DB_PATH=data/demo.db .venv/bin/python -m app.cli serve
```

Open http://127.0.0.1:8765.

## Install it by hand

Install it as above, then:

```bash
cp .env.example .env            # add your keys
.venv/bin/python -m app.cli check
.venv/bin/python -m app.cli serve
```

Give [the interview](interview.md) to any AI assistant, answer its questions, and paste its last message at the bottom of Settings, under Import.
Or fill in Settings yourself. To put it online, [compare the options](hosting.md).

## Choose your AI

`AI_API_KEY` takes a key from any of these, and the models follow from it:

| Key from | Best replies | Cheapest replies, and scores posts |
|---|---|---|
| OpenAI | `gpt-5.5` | `gpt-6-luna` |
| Anthropic | `claude-opus-5-5` | `claude-haiku-5-5` |
| Google | `gemini-4-hydrogen` | `gemini-3.5-flash-lite` |
| OpenRouter | `anthropic/claude-opus-5.5` | `anthropic/claude-haiku-5.5` |

- **Another model:** set `DRAFT_MODEL` and `SCORE_MODEL`. OpenRouter has hundreds.
- **Another provider, or a model on your own computer:** set `AI_BASE_URL` to its OpenAI-compatible address, and `DRAFT_MODEL`. For Ollama that is
  `http://localhost:11434/v1`. The model has to support JSON schema output.
- **Jev:** with a `JEV_API_KEY` from [TypeSafe](https://typesafe.ai), Jev scores the posts instead.

## What it costs

You pay X and the AI company directly; there is no subscription. With the official
[X API](https://docs.x.com/x-api/getting-started/pricing), a search that reads 200 posts and shows you 40 costs about $1.45:

| | |
|---|---|
| Read 200 posts | $1.00 |
| Look up who wrote the 40 you see | $0.40 |
| Score the posts | A few cents |

Depending on your usage, that is about $6 a month for a search a week, $20 for three a week, or $45 for one every day.

A reply is only written when you press Generate reply. That is about a cent with the best model and almost nothing with the cheapest. Choose in Settings.

Set a spending limit in the [X console](https://console.x.com) before your first search. To spend less, lower `MAX_POSTS_PER_RUN`, or the number of posts
each column keeps ready: a column that has enough is not searched.

A column for everyone you follow needs that list once. Your AI can read it in your browser for free, or the API does it for $0.01 a person
([the choices](following.md)).

It only searches when you press the button, unless you choose a time in Settings. Every other setting is explained in
[.env.example](../.env.example).

## Commands

| Command | What it does |
|---|---|
| `python -m app.cli serve` | Start the page |
| `python -m app.cli run` | Find posts once, then exit |
| `python -m app.cli check` | Show what is set up and what is missing |
| `python -m app.cli import-profile <file>` | Save the answers from the interview |
| `python -m app.cli queries` | Print the X searches your settings produce |

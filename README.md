# Actually 4u

**The For You feed, but actually for you.**

X picks what you see in For You. Here, you do: say what you care about in plain English, and Actually 4u reads X, scores every post it finds,
and sorts the good ones into columns. No scrolling.

When you want to answer a post, a draft in your own voice is already there. You send it yourself; nothing is ever posted without you.

![Three columns of posts from X, each with a draft reply underneath](docs/screenshot.png)

## Why it is different

- **It looks for meaning, not just keywords.** Describe a column, such as "nurses complaining about scheduling software", and every post it
  finds gets a score from 0 to 100 against that description and your background.
- **One place for each post.** Topics, people you follow and mentions of you have their own columns, and a post only shows up in one.
- **It tells you why.** Every post comes with one sentence on why it is worth your time.
- **Replying is one click away.** Drafts learn from replies you really wrote and the edits you make, and may only use experience and numbers
  you wrote down. Still read them before you send.
- **It is yours.** It runs on your computer or server with your own keys. No subscription.

## Set it up

**What to expect:** normal use costs about $15 to $60 a month, from a few searches a week to one every day ([the details](#what-it-costs)).
It can cost much less: follow me on X, [@liang_song_](https://x.com/liang_song_), and DM me, and I will tell you how little you need to spend.

**No code:** press the button, paste your keys into the form, and open the address you get. About $7 a month for hosting.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/LiangSTL/actually4u)

**With an AI:** open this folder in a coding agent such as Claude Code, Codex or Cursor, and say:

> Set this up for me.

It asks where you want to run it (your own computer is free), installs everything, interviews you about what you want to see and how you
write, and fills in your settings. You type the keys yourself: an [X API](https://console.x.com) token, which reads posts, a [TypeSafe](https://typesafe.ai) key, which scores them, and an
OpenAI or Anthropic key, which writes drafts.

<details>
<summary><b>Just look around first</b> (no keys, made-up posts)</summary>

Needs Python 3.12 or newer.

```bash
git clone https://github.com/LiangSTL/actually4u.git
cd actually4u
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
DB_PATH=data/demo.db .venv/bin/python scripts/seed_demo.py
DB_PATH=data/demo.db .venv/bin/python -m app.cli serve
```

Open http://127.0.0.1:8765.

</details>

<details>
<summary><b>Set it up by hand</b>, with any AI assistant for the interview</summary>

Install it as above, then:

```bash
cp .env.example .env            # add your keys
.venv/bin/python -m app.cli check
.venv/bin/python -m app.cli serve
```

Give [the interview](setup/interview.md) to your assistant, answer its questions, and paste its last message at the bottom of Settings, under
Import. Or fill in Settings yourself.

</details>

Press **Find posts** when you are ready, and **More** when you have finished a column. It only searches when you press the button; set
`RUN_EVERY_MINUTES=15` in `.env` to keep it running through the day. Every setting is explained in [.env.example](.env.example).

### What it costs

You pay X and the model providers directly; there is no subscription. Three columns cost about $1.90 a search, so $15 to $25 a month for two or three
searches a week and just under $60 for one a day. Hosting is extra if you put it online.

With the official [X API](https://docs.x.com/x-api/getting-started/pricing),
a search that reads 200 posts and shows you 20 of them costs about $1.60: $1.00 for the posts, $0.20 to look up who wrote the ones you see, and
$0.40 to draft replies with `gpt-5.5`. Set a spending limit in the [X console](https://console.x.com) before your first search.

A column for everyone you follow needs that list once. Your AI can read it in your browser for free, or the API does it for $0.01 a person
([the choices](setup/following.md)).

To spend less, lower `MAX_POSTS_PER_RUN` and the daily number on each column, or choose a cheaper `DRAFT_MODEL`.

### Your data

Everything is stored in SQLite files under `data/`. Posts and your settings are sent to the
model providers you configure. `.env` and `data/` are ignored by git. This project is not affiliated with X.

## Where it runs

On your own computer, at http://127.0.0.1:8765, unless you put it online. [Compare the options](setup/hosting.md): this computer, Render, Railway
or your own server.

## Commands

| Command | What it does |
|---|---|
| `python -m app.cli serve` | Start the review page |
| `python -m app.cli run` | Find and draft once, then exit |
| `python -m app.cli check` | Show what is set up and what is missing |
| `python -m app.cli import-profile <file>` | Save the answers from the interview |
| `python -m app.cli queries` | Print the X searches your settings produce |
| `python -m pytest` | Run the tests; no keys needed |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Report security problems privately, as described in [SECURITY.md](SECURITY.md).

## License

[Apache 2.0](LICENSE)

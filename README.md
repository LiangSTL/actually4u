# Actually 4u

**X, but only the posts you care about.**

Say what you want to see in plain English. Actually 4u searches X, checks every post it finds, and keeps the ones worth your time.

[![Watch the 38-second video](docs/video.jpg)](https://liangstl.github.io/actually4u/video.mp4)

- **You decide what you see.** Make a column for anything, such as "designers looking for a job", and long posts come with one sentence on
  what is in them.
- **Want to reply? Press a button.** It writes a draft in your voice. You edit and send it yourself.
- **It is yours.** It runs on your computer or server, with your own keys and the AI you choose.

![Three columns of posts from X, each with a score, and a draft reply where one was asked for](docs/screenshot.png)

## Set it up

**With an AI:** open this folder in Claude Code, Codex, Cursor or any other coding agent, and say:

> Set this up for me.

**Without one:** press the button and paste your keys into the form. Hosting is about $7 a month.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/LiangSTL/actually4u)

You need two keys:

| Key | What it does | Where to get it |
|---|---|---|
| X API | Reads posts | [console.x.com](https://console.x.com) |
| One AI key | Scores posts and drafts replies | [OpenAI](https://platform.openai.com), [Anthropic](https://platform.claude.com), [Google](https://aistudio.google.com) or [OpenRouter](https://openrouter.ai) |

Want to look around first, choose other models, or install it by hand? See [more ways to run it](setup/manual.md).

## What it costs

There is no subscription. Depending on your usage, it starts at about $6 a month for a search a week, and you set the limit.
[How that adds up](setup/manual.md#what-it-costs).

**It can cost much less.** Follow me on X, [@liang_song_](https://x.com/liang_song_), and DM me. I will tell you how little you need to spend.

## Your data

Everything stays in the `data/` folder where you run it. Posts and your settings go only to the AI you choose.

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Apache 2.0](LICENSE) · Not affiliated with X

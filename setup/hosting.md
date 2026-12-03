# Where to run it

| | Cost | Open it from | Good for |
|---|---|---|---|
| **1. This computer** | Free | This computer, while it is on | Trying it out |
| **2. Render** | About $7.25 a month | Anywhere, any time | The least setup: press a button, paste your keys |
| **3. Railway** | From $5 a month | Anywhere, any time | Letting a coding agent do it |
| **4. Your own server** | What you already pay | Anywhere, any time | People who have one |

The X, scoring and drafting costs come on top, wherever it runs.

Online, anyone with the address reaches the sign-in page. Choose a long `APP_PASSWORD` that you use nowhere else.

## 1. This computer

Run `.venv/bin/python -m app.cli serve` and open http://127.0.0.1:8765. It stops when you close the terminal.

To open it on a phone on the same Wi-Fi, set `HOST=0.0.0.0` and `APP_PASSWORD` in `.env`, then use this computer's address instead of 127.0.0.1.

## 2. Render

1. Press [Deploy to Render](https://render.com/deploy?repo=https://github.com/LiangSTL/actually4u) and sign in.
2. Make up a password and paste your keys into the form.
3. When it is live, open the address Render shows and sign in. Go to Settings to tell it who you are.

## 3. Railway

Needs a [Railway](https://railway.com) account and its [command line tool](https://docs.railway.com/cli). In this folder:

```bash
railway login
railway init --name actually4u
railway add --service actually4u --variables HOST=0.0.0.0
railway link --service actually4u
railway volume add --mount-path /app/data
```

In the Railway dashboard, open the service's Variables and add `APP_PASSWORD`, `X_BEARER_TOKEN`, `JEV_API_KEY` and `AI_API_KEY`. Then:

```bash
railway up
railway domain
```

## 4. Your own server

Needs Docker. Fill in `.env` first, including `APP_PASSWORD`, and put HTTPS in front of it.

```bash
docker build -t actually4u .
docker run -d --restart unless-stopped -p 8765:8765 --env-file .env -e HOST=0.0.0.0 -v actually4u:/app/data actually4u
```

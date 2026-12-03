# Contributing

Issues and pull requests are welcome. For anything large, open an issue first.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest
```

The tests use fakes, so they need no keys and never contact X. Add one for any behaviour you change.

The page lives in `frontend/` and needs Node 22 or newer:

```bash
.venv/bin/python -m app.cli serve      # in one terminal
cd frontend && npm ci && npm run dev   # in another
```

Run `npm run build` before you commit. The result in `web/` is part of the repository, so people who only run the app never need Node.

[AGENTS.md](AGENTS.md) describes how the code fits together.

Never include keys, cookies, your `data/` folder or real people's private details in an issue or pull request.
By contributing, you agree that your work is licensed under Apache 2.0.

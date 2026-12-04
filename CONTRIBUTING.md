# Contributing

Thanks for wanting to help. This is a small app I run for my own household, so I keep it simple on purpose.

## Before you start

- **Security problems:** don't open an issue. Use private vulnerability reporting (see SECURITY.md).
- **Bugs:** open an issue with what you did, what you expected and what happened. Leave out real money amounts and account names.
- **Bigger changes:** open an issue first, so we can agree on it before you spend time on code.

## Working on it

```bash
python3.12 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements.txt && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --port 8000 --reload
```

Both test runs have to pass:

```bash
.venv/bin/python -m pytest -q
TEST_ENCRYPTED=1 .venv/bin/python -m pytest -q
```

## How the code is kept

- Every row belongs to a household, and every query checks it. New routes need a sign-in (`ctx`, `admin_ctx` or `server_ctx`); a test fails if one doesn't.
- Money is whole cents, never floats.
- The page builds everything with `textContent`, never `innerHTML`, and loads nothing from other sites.
- Words on screen are short and plain. No jargon.
- New packages: add them to `requirements.in`, then run `pip-compile --generate-hashes --allow-unsafe --strip-extras --no-emit-index-url --output-file requirements.txt requirements.in`.

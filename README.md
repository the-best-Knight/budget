# Budget

A budget app you run on your own server. Each spending category gets a monthly limit, and the app shows how much is left to spend, what's coming up, what each card owes and how your savings are doing. You add purchases by hand from your phone. It never asks for bank logins, and nothing leaves your server.

<p>
  <img src="docs/screenshots/overview.jpg" alt="Overview: a ring showing how much of the budget is spent, then a dated list of paydays and bills" width="240">
  <img src="docs/screenshots/categories.jpg" alt="Categories: each one is a card with a monthly limit, minus and plus buttons, and switches" width="240">
  <img src="docs/screenshots/balances.jpg" alt="Update balances: checking, savings and each card in one form" width="240">
</p>

The numbers in the screenshots are made up.

## What it does

- **Overview.** A ring for how much of the month's budget is spent, then Coming up, Spending, Cards and Savings, one at a time.
- **Purchases.** Add one in a couple of taps. Split one across categories, or pay from savings so it doesn't count against the month.
- **Bills and subscriptions.** Due dates, what's paid, and checking for the next 30 days.
- **Pay.** Set your schedule once. On payday it asks if the check came in. Hourly pay works too.
- **Cards.** What each one owes, payments, and how much of your limits you're using.
- **Update balances.** On the 1st, or any time, type checking, savings and every card from your bank in one go. New purchases add on from there.
- **Plan.** Spending trends, and optional Goals, Debt payoff, Net worth and Retirement.
- **Households.** Share a budget with a partner, or give a friend their own on the same server. Invite people with a one-time link.
- **Your data.** Download all of it any time. Remove a month, start over, or delete a household or your login.

## Quick start

Put `compose.yaml` in a folder and start it:

```bash
docker compose up -d
docker compose logs budget
```

The log shows a setup code like `ABCD-EFGH-JKLM-NPQR`. Open `http://THIS-MACHINE-IP:8000` from any device on your network, enter the code, and create your account. The first person runs the server. The code means only someone who can read the server's log can claim a new install.

On first start the app also makes an encryption key. Copy it somewhere safe, like a password manager. Without it the database and backups can't be opened:

```bash
docker compose exec budget cat /secrets/budget.key
```

Everything else is optional and goes in a `.env` next to `compose.yaml`. See `.env.example`.

## Updates

Every push to `main` runs the tests, scans the image, and publishes `ghcr.io/the-best-knight/budget:latest`. Each release also gets its own tag, like `:1.0.0`.

```bash
docker compose pull && docker compose up -d
```

To stay current, run that every hour from a scheduled task. It only restarts the app when there's a new image. To stay on one version, set `BUDGET_TAG=1.0.0` in `.env`.

Before the app upgrades its database, it saves a copy in the backups folder. If an open phone has an old copy of the app, it says a newer version is ready and offers to refresh.

## On your phone

Open the site in Safari, tap Share, then **Add to Home Screen**. On Android, use Chrome's menu and **Add to Home screen**. It opens full screen with its own icon.

## Signing in

- Passwords need at least 10 characters and are stored as scrypt hashes.
- Wrong passwords lock the account for a while, longer each time.
- Two-step sign-in with any authenticator app is optional, with backup codes.
- Password reset by email is optional. It sends from a mail account you already have, set up by an admin in Settings or in `.env`. Without email, an admin resets passwords.
- `AUTH_MODE=cloudflare` lets Cloudflare Access handle sign-in instead.

If the admin is locked out:

```bash
docker exec -it budget python -m app reset-password USERNAME
```

## Outside your home

The app works on your network without any of this.

- **Cloudflare Tunnel.** If cloudflared runs in Docker, uncomment the `networks` lines in `compose.yaml`, set `TUNNEL_NETWORK` in `.env`, and point a public hostname at `http://budget:8000`. Also set `TRUSTED_PROXIES` to the tunnel network's range (`.env.example` shows how to find it). Then sign-ins show each visitor's real address. The app ignores that address from anywhere else, so a device on your network can't pretend to be another.
- **Any other reverse proxy** works too, as long as it passes the original `Host` header. The app blocks writes whose `Origin` doesn't match it.

Plain http on your home network is normal for home apps. Use HTTPS for anything outside it, and turn on two-step sign-in.

## Backups

Once a day the app makes a safe copy of the database in `data/backups` and keeps the last 14. They're encrypted with the same key. Back up that folder, not the live database.

```bash
docker exec budget python -m app backup        # a copy right now
```

To restore:

```bash
docker compose down
cp data/backups/budget-2026-11-29.db data/budget.db
rm -f data/budget.db-wal data/budget.db-shm
docker compose up -d
```

## Security

See [SECURITY.md](SECURITY.md) for what's protected, what isn't, how each release is checked, and how to report a problem.

## Running it without Docker

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --port 8000
.venv/bin/python -m pytest -q               # the tests
TEST_ENCRYPTED=1 .venv/bin/python -m pytest -q   # again, against an encrypted database
```

## Layout

```
app/main.py            app setup, security headers, daily backups
app/core.py            what every route shares: who's asking, input shapes, helpers
app/routes_auth.py     sign-in, setup, email, two-step, people
app/routes_budget.py   the month, reports, cards, update balances, export
app/routes_money.py    purchases, pay, search, bills, and add/change/remove
app/routes_guide.py    the first-run guide
app/routes_invites.py  invite links
app/routes_data.py     deleting data
app/auth.py            passwords, sessions, lockouts, two-step, Cloudflare Access
app/db.py              schema, upgrades, encryption, backups
app/budget.py          the monthly math
app/plan.py            pay schedules and the 30-day forecast
app/static/            the page: index.html, app.css, and js/ (one file per part, sent as one script)
tests/                 pytest
samples/               made-up bank CSVs for the import tests
```

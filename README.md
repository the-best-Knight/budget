# Budget

[![Test, scan and publish image](https://github.com/the-best-Knight/budget/actions/workflows/image.yml/badge.svg?branch=main)](https://github.com/the-best-Knight/budget/actions/workflows/image.yml)
[![CodeQL](https://github.com/the-best-Knight/budget/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/the-best-Knight/budget/actions/workflows/codeql.yml)
[![Latest release](https://img.shields.io/github/v/release/the-best-Knight/budget)](https://github.com/the-best-Knight/budget/releases)
[![MIT license](https://img.shields.io/github/license/the-best-Knight/budget)](LICENSE)

A budget app you run on your own server. Each spending category gets a monthly limit, and the app shows how much is left to spend, what's coming up, what each card owes and how your savings are doing. You add purchases by hand from your phone. It never asks for bank logins, and nothing leaves your server unless you turn on something that has to, like email or phone alerts.

It's one Docker container with an encrypted database. The server is Python (FastAPI and SQLCipher) and the page is plain HTML, CSS and JavaScript with no build step.

<img src="docs/screenshots/desktop.jpg" alt="Overview on a computer: how much is left to spend, then Spending with a bar for each category, Coming up with paydays and bills, what each card owes, and savings" width="820">

<p>
  <img src="docs/screenshots/phone-overview-light.jpg" alt="Overview on a phone: a ring for how much of the budget is spent and a Total budget bar split by category" width="160">
  <img src="docs/screenshots/phone-purchases.jpg" alt="Purchases: search, filters, and each purchase with its category and card" width="160">
  <img src="docs/screenshots/phone-bills.jpg" alt="Bills: checking now, the lowest point before payday, and every bill and payday for the next 30 days" width="160">
  <img src="docs/screenshots/phone-more.jpg" alt="More: a search box, Reports, Add tools, Setup, Share and Settings" width="160">
  <img src="docs/screenshots/phone-overview-dark.jpg" alt="Overview in dark mode" width="160">
</p>

The numbers in the screenshots are made up.

## What it does

- **Overview.** One card with a ring for how much of the month's budget is spent and Safe to spend: what you can spend until your next payday, the smaller of what checking has and what the budget has left for those days, with a tap to see every line that makes it up. Then Spending, Coming up, Cards and Savings. On a phone they're tabs. On a computer they sit in two columns that end on the same line.
- **Spending.** A Total budget bar split by category color, so you can see at a glance where the money goes, then a bar for each category.
- **Coming up.** Paydays and bills for this week and later, plus the bills you've already paid this month.
- **Bill calendar.** The month at a glance, with paydays, bills and subscriptions on their days.
- **Finds your bills.** When a charge repeats in your purchases, Bills suggests adding it as a bill or a subscription. Nothing is added until you say yes, and a no is remembered.
- **Purchases.** Add one in a couple of taps. Split one across categories, or pay from savings so it doesn't count against the month. Search every month at once. One Filter & sort sheet narrows the list by date, refunds, any mix of categories and a card or account, and remembers what you picked. Import your bank's CSV download: you see what it would add, rows you already have are skipped, and an import can be undone. Sort a purchase by hand and the app offers a rule for that store, or tick several and move them at once.
- **Bills and subscriptions.** Due dates, what's paid, and checking for the next 30 days, including the lowest point before payday.
- **Pay.** Set your schedule once. On payday it asks if the check came in. Hourly pay and two incomes work too.
- **Cards.** What each one owes, payments, and how much of your limits you're using.
- **Update balances.** On the 1st, or any time, type checking, savings and every card from your bank in one go. New purchases add on from there.
- **More.** Reports, optional Goals, Debt payoff, Net worth and Retirement, plus Setup, Share and Settings, with a search to jump straight to any of them.
- **Households.** Share a budget with a partner, or give a friend their own on the same server. Invite people with a one-time link.
- **Your data.** Download all of it any time. Remove a month, start over, or delete a household or your login.
- **Phones.** Add it to your Home Screen and it opens full screen. Back and forward follow you between screens, so the phone's own swipe works.

## Quick start

Get `compose.yaml` (and `.env.example`, for the optional settings) into a folder, then start it:

```bash
mkdir budget && cd budget
curl -fsSLO https://raw.githubusercontent.com/the-best-Knight/budget/main/compose.yaml
curl -fsSLO https://raw.githubusercontent.com/the-best-Knight/budget/main/.env.example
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

Every push runs the tests and scans the image. There are two ways to follow along:

- `:latest` (the default) moves only with a release, like 1.2.0. Each release also gets its own tags, like `:1.2.0` and `:1.2`.
- `:edge` follows `main`, so you get every change as soon as it's merged. Set `BUDGET_TAG=edge` in `.env`.

```bash
docker compose pull && docker compose up -d
```

To stay current, run that every hour from a scheduled task. It only restarts the app when there's a new image. To stay on one version, set `BUDGET_TAG=1.2.0` in `.env`, or `BUDGET_TAG=1.2` to get that line's fixes but nothing bigger.

If you go back to an older image after a newer one has upgraded the database, the older one stops with a message instead of opening it. Go forward again, or restore a backup from before the update.

Before the app upgrades its database, it saves a copy in the backups folder. If an open phone has an old copy of the app, it says a newer version is ready and offers to refresh.

## On your phone

Open the site in Safari, tap Share, then **Add to Home Screen**. On Android, use Chrome's menu and **Add to Home screen**. It opens full screen with its own icon.

### Alerts

Budget can tell you the day before a bill is due, and when a category goes over its limit. Turn it on in Settings, Alerts, on each phone or computer that should get them. Nothing is sent for anyone who hasn't. On an iPhone it has to be the Home Screen app, opened at your https address.

An alert goes from your server to the company behind your browser (Apple, Google, Mozilla or Microsoft), which passes it to your phone. The words are encrypted for your phone, so that company can't read them. It can see your server's internet address, which phone to reach and when. By default an alert says only something like "A bill is due tomorrow." You can turn on names and amounts, and then they show on your lock screen too.

## Signing in

- Passwords need at least 10 characters and are stored as scrypt hashes.
- Wrong passwords lock the account for a while, longer each time.
- Two-step sign-in with any authenticator app is optional, with backup codes.
- Passkeys (Face ID, a fingerprint or a phone PIN) work on the app's https address.
- Forgot password works without email. An admin taps Reset link next to the person in Settings, under People and sharing, and sends them the link however they like, like a text. It works once, for 24 hours. Security alerts, like a locked sign-in or a changed password, show in the app the next time the person opens it.
- Email is optional on top of that. It sends from a mail account you already have, set up by an admin in Settings or in `.env`. With it on, people add their email in Settings, open the link sent to it, and can then ask for their own reset link with their username. It only ever goes to that confirmed address. Alerts go there too. Everyone but the server's admin is asked for one before they can use the app.
- Sign in through your own identity provider (Authentik, Authelia, Keycloak, Pocket ID, Google and others), next to passwords. See below.
- `AUTH_MODE=cloudflare` lets Cloudflare Access handle sign-in instead.

If the admin is locked out, from the server:

```bash
docker exec -it budget python -m app unlock USERNAME           # clear a lock from wrong tries
docker exec -it budget python -m app reset-password USERNAME   # set a new password (also unlocks)
```

### Your own identity provider (OpenID Connect)

1. At your provider, add an app (an "OAuth2/OpenID client"). Set its redirect address to your `APP_URL` followed by `/api/oidc/callback`, like `https://budget.example.com/api/oidc/callback`.
2. In `.env`, set `OIDC_ISSUER` (the issuer address your provider shows), `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` and `APP_URL`. `OIDC_NAME` is the button's label, like `Authentik`. Then `docker compose up -d`.
3. Each person signs in with their password once, then links their provider account in Settings, Account. After that, "Sign in with ..." on the login page is enough.

How it stays safe:
- Accounts are matched by the provider's own id for the person, never by email, and only after the person links it with their password. Nobody gets in just because the provider knows them.
- The way back to the app comes from `APP_URL` in `.env`, never from proxy headers, so a faked header can't send your sign-in anywhere else. `APP_URL` must be https, or `http://localhost` for trying it out.
- Each sign-in is tied to the browser that started it and checked with PKCE, a one-time nonce and the provider's signing keys (with [Authlib](https://authlib.org)).
- Two-step sign-in, if you turned it on, still asks for its code. Your password keeps working, so you can't be locked out if the provider is down.

## Outside your home

The app works on your network without any of this.

- **Cloudflare Tunnel.** If cloudflared runs in Docker, uncomment the `networks` lines in `compose.yaml`, set `TUNNEL_NETWORK` in `.env`, and point a public hostname at `http://budget:8000`. Also set `TRUSTED_PROXIES` to the tunnel network's range (`.env.example` shows how to find it). Then sign-ins show each visitor's real address. The app ignores that address from anywhere else, so a device on your network can't pretend to be another.
- **Any other reverse proxy** works too, as long as it passes the original `Host` header. The app blocks writes whose `Origin` doesn't match it.

Plain http on your home network is normal for home apps. Use HTTPS for anything outside it, and turn on two-step sign-in.

### HTTPS only (LAN_BIND)

By default the app's port is open to every device on your network over plain http. To make HTTPS the only way in:

1. Make sure your HTTPS route works first: open the app through your Cloudflare Tunnel hostname or Tailscale and sign in.
2. Add `LAN_BIND=127.0.0.1` to `.env`.
3. Recreate the container: `docker compose up -d`.
4. Check it: `docker ps --format '{{.Names}} {{.Ports}}'` should show `127.0.0.1:8000->8000/tcp` for budget, and `http://THIS-MACHINE-IP:8000` from a phone on your Wi-Fi should no longer load.

The trade-off: you can't open the app by its LAN address any more, only through the tunnel or Tailscale. `.env.example` explains each choice.

## Backups

Once a day the app makes a safe copy of the database and keeps the last 14. They're encrypted with the same key. With the standard `compose.yaml` they go in their own Docker volume, `budget-backups`. Set `BUDGET_BACKUPS=./backups` in `.env` to keep them in a normal folder you can sync somewhere else. Back up those, not the live database. (Before 1.0.2 they were in the data volume, under `/data/backups`.)

```bash
docker exec budget python -m app backup                           # a copy right now
docker compose run --rm --no-deps --entrypoint ls budget /backups   # see what's there
```

### Off the disk and off-site (3-2-1)

Keep three copies, on two kinds of storage, with one somewhere else. For this app that means:

1. **Another disk.** Point `BUDGET_BACKUPS` in `.env` at a folder on a different disk or volume than the database, so one dead disk can't take both.
2. **Off-site.** `scripts/budget-offsite-backup.sh` copies the encrypted backups into a folder your off-site sync already covers (Proton Drive, another NAS, a USB disk). It only copies encrypted files and stops if it finds a key file next to them. Run it daily from your NAS's task scheduler:

   ```bash
   sudo sh /volume1/Docker/scripts/budget-offsite-backup.sh /path/to/budget-backups /path/to/synced-folder
   ```

3. **The key goes somewhere else.** Never put `budget.key` in the same place as the backups. Keep it in your password manager. Backups without the key can't be read by anyone, and that includes you.

### Monthly restore test

A backup you've never opened isn't a backup yet. Once a month:

```bash
sudo sh /volume1/Docker/scripts/budget-restore-test.sh                      # newest backup on the server
sudo sh /volume1/Docker/scripts/budget-restore-test.sh /path/to/synced-folder   # newest off-site copy
```

Each one opens the backup with your key, runs SQLite's integrity check and prints row counts, without touching the live database. Inside the container the same check is `python -m app verify-backup latest`. You want to see `OK`.

To put the newest daily backup back (one line; it stops the app, restores, and starts it again):

```bash
docker compose stop budget && docker compose run --rm --no-deps budget python -m app restore latest && docker compose start budget
```

The database it replaces is kept in the backups folder as `before-restore-DATE.db`, so a restore can be undone the same way. To pick another backup, run `python -m app restore` with no name to list them, then give the name in place of `latest`. It checks the backup opens with your key and isn't damaged before it changes anything.

## Upgrading to 1.2

The app now runs as user 1000, group 10 (the usual owner of a NAS share), not user 10001. It never changes owners itself, so an install from before 1.2 stops with a message saying which folder it can't write. Pick one:

- **Keep the old owner.** Add `PUID=10001` and `PGID=10001` to `.env`.
- **Move to the new one.** Give the folders to the new user once, then start as usual:

```bash
docker compose run --rm --no-deps --user 0 --cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add FOWNER --entrypoint chown budget -R 1000:10 /data /secrets /backups
docker compose up -d
```

Folders of your own (`BUDGET_DATA=./data` and the like) work if they belong to user 1000 and group 10, or to whatever you set `PUID` and `PGID` to.

## Secrets from files

Each of `SMTP_PASSWORD`, `SMTP_USER`, `SMTP_HOST`, `SMTP_FROM`, `APP_URL`, `CF_ACCESS_AUD`, `CF_ACCESS_TEAM_DOMAIN`, `OIDC_ISSUER`, `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET` can come from a file instead: set `NAME_FILE` to its path, like a Docker secret. That keeps the value out of `docker inspect`. For example, in a `compose.override.yaml`:

```yaml
services:
  budget:
    environment:
      SMTP_PASSWORD_FILE: /run/secrets/smtp_password
    secrets: [smtp_password]
secrets:
  smtp_password:
    file: ./smtp_password
```

## Security

See [SECURITY.md](SECURITY.md) for what's protected, what isn't, how each release is checked, and how to report a problem.

## Running it without Docker

```bash
python3.12 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements.txt && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --port 8000
.venv/bin/python -m pytest -q               # the tests
TEST_ENCRYPTED=1 .venv/bin/python -m pytest -q   # again, against an encrypted database
```

## Layout

```
app/main.py            app setup, security headers, daily backups
app/core.py            what every route shares: who's asking, input shapes, helpers
app/routes_auth.py     sign-in, setup, email, two-step, passkeys, people
app/routes_budget.py   the month, reports, cards, update balances, export
app/routes_alerts.py   phone alerts for one device
app/push.py            encrypting an alert and handing it to the push service
app/routes_bills.py    bills found in your purchases
app/routes_money.py    purchases, pay, search, bills, and add/change/remove
app/routes_guide.py    the first-run guide
app/routes_invites.py  invite links
app/routes_data.py     deleting data
app/__main__.py        server commands: add-user, reset-password, unlock, list-users, backup
app/auth.py            passwords, sessions, lockouts, two-step, passkeys, trusted proxies, Cloudflare Access
app/db.py              schema, upgrades, encryption, backups
app/domain/            business rules with no web or database code (see CLAUDE.md, "Domain-driven design")
  budget.py            the monthly math
  plan.py              pay schedules, the 30-day forecast and safe to spend
  plans.py             the starting budget styles in the setup guide
  subscriptions.py     when subscriptions charge and what they cost per month
  rules.py             store name to category matching
  spending.py          splits, Paid back and trips
  accounts.py          card payments and moves between checking and savings
app/models/            what each request may contain, one file per part
app/repos/             the SQL for each part
app/services/          each action, start to finish
app/subs.py            turns subscription charges into purchases
app/mail.py            optional email: reset links and security alerts
app/importer.py        bank CSV import: finds the columns, or uses the ones picked last time for that account
app/static/            the page: index.html, app.css, and js/ (one file per part, sent as one script)
tests/                 pytest
samples/               made-up bank CSVs for the import tests
```

## License

MIT. See [LICENSE](LICENSE).

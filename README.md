# Household budget

A small self-hosted budget app. Each category gets a monthly limit, and the page shows how much is left to spend, which bills are due, and what each card owes. Purchases are typed in by hand from a form built for a phone. Bank logins are never stored.

- Backend: Python FastAPI with one SQLite file.
- Frontend: plain HTML and JS, with a strict CSP (`script-src 'self'`, no inline code). Pages are built with `textContent` only, never `innerHTML`.
- Login: built in. Usernames and passwords, hashed with scrypt, with server-side sessions. Or put it behind Cloudflare Access and let that handle login instead.
- Households: every row carries a household ID, so a friend or family member can have their own separate budget on the same server.

## Quick start

```bash
docker compose up -d --build
docker compose logs budget
```

The log shows a setup code like `ABCD-EFGH-JKLM-NPQR`. Open http://localhost:8000, enter the code, and create the admin account. The code is there so that only the person who can read the server's log can claim a new install. It goes away once setup is done.

The port only listens on the machine running Docker. To use it from your phone or anywhere else, put HTTPS in front of it with Caddy, Traefik, Nginx Proxy Manager or a Cloudflare Tunnel. The proxy has to pass the original `Host` header through. The app blocks write requests whose `Origin` doesn't match it.

Without Docker (Python 3.9 or newer):

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --port 8000
```

Run the tests:

```bash
.venv/bin/python -m pytest -q
```

## Logins

`AUTH_MODE` picks how people sign in.

**`password` (default).** Each person has a username and password.
- Passwords need at least 10 characters. They're stored as scrypt hashes, never as plain text.
- Logging in gives the browser a random session cookie that scripts can't read, and it's only sent over HTTPS (plain `http://localhost` is the one exception). The database keeps only a hash of that cookie. Sessions last 30 days, and logging out ends the session on the server too.
- After 5 wrong passwords in 15 minutes, that username is locked for 15 minutes.
- The admin adds people in **Setup > People**. Putting someone in an existing household shares that budget with them. A new household name gives them their own, with default categories.
- Anyone can change their own password in **Setup > Your account**, which signs out their other devices.
- There's no email reset. If someone forgets their password, the admin sets a new one in People. If the admin forgets theirs:

  ```bash
  docker exec -it budget python -m app reset-password USERNAME
  ```

**`cloudflare`.** Cloudflare Access handles login, and the app checks the signed `Cf-Access-Jwt-Assertion` header on every request against your team's keys and the app's AUD tag. Usernames are email addresses, and no passwords are stored. A person needs both an Access policy that lets them in and an entry in People. Set `CF_ACCESS_TEAM_DOMAIN` and `CF_ACCESS_AUD` too.

Other commands, run with `docker exec -it budget python -m app ...`:

```
add-user USERNAME "Household" [--admin]
list-users
backup
```

## Setup guide

The first time someone in a new household logs in, a short guide asks for monthly take-home pay and a rough bills total, then offers three starting styles:

- **50/30/20:** half to needs, 30% to wants, 20% to savings.
- **Every dollar has a job:** pay minus bills minus 10% savings, split across the categories until nothing is left over.
- **Start from scratch:** every limit starts at $0.

It shows the suggested limits so they can be changed before saving. It can be skipped, and run again from Setup.

## Settings

Each person can pick a theme (match device, light or dark), an accent color, and a text size from the **Settings** button at the top. The choices are saved to their account, so they follow them to other devices.

The colors are a fixed set of presets with no free color picker. Every preset is checked for contrast in both light and dark mode by `tests/test_look.py`, so nobody can make the page unreadable and get stuck. **Reset to default** is always in the same place. A new preset only needs a block in `app.css`, a line in `app.js` and its name in `ACCENTS` in `main.py`, and the tests will fail if it isn't readable.

## Run it on a NAS

Every push to `main` runs the tests on GitHub, and if they pass, builds `ghcr.io/the-best-knight/budget:latest`. The NAS only needs `compose.nas.yaml` and `.env`, not the code.

1. While the repo is private, the image is private too. Make a GitHub token (classic) with only `read:packages`, then log the NAS in once:

   ```bash
   docker login ghcr.io -u the-best-Knight
   ```

2. Make a folder for the app with `compose.nas.yaml` and `.env` (from `.env.example`) in it. For a Cloudflare Tunnel, uncomment the networks lines in the compose file and set the Docker network your cloudflared container uses. For Cloudflare logins, also set `AUTH_MODE=cloudflare`, your team domain, and the AUD tag of a self-hosted Access application for the hostname.

3. Create the data folder and give it to the container's user (uid 10001):

   ```bash
   mkdir -p data && sudo chown 10001:10001 data
   ```

4. Start it, then read the setup code from the log:

   ```bash
   docker compose -f compose.nas.yaml up -d
   docker logs budget
   ```

5. On the LAN, open `http://NAS-IP:8000` (set `LAN_PORT` in `.env` to change it). For access from outside, add a public hostname in the tunnel that points to `http://budget:8000`.

   Plain http on the LAN means your password crosses your home network unencrypted. That's normal for home apps, but use the tunnel address on any network you don't trust.

6. Keep it current with a scheduled task that runs every hour (Task Scheduler, User Scripts or cron, whatever the NAS has). It only restarts the app when there's a new image:

   ```bash
   cd /path/to/budget && docker compose -f compose.nas.yaml pull -q && docker compose -f compose.nas.yaml up -d
   ```

Before the app upgrades its database to a new version, it saves a copy as `backups/before-vN-DATE.db`. To roll back, set `BUDGET_TAG` in `.env` to the commit SHA of the last good version, stop the app, copy that backup over `data/budget.db`, and start it again.

Using both is fine too: Access in front to keep strangers off the page entirely, with the app's own passwords behind it.

## On your phone

Open the site in Safari, tap Share, then **Add to Home Screen**. It opens full screen with its own icon. On Android, use Chrome's menu and **Add to Home screen**.

The home screen app keeps its own cookies apart from Safari, so you'll log in once more the first time you open it. After that, the session lasts 30 days. Behind Cloudflare Access, the Access session duration also applies, so set it to a week or a month for fewer sign-ins.

## CSV import (turned off in the page for now)

The import form is hidden while purchases are typed in by hand. The `/api/import` endpoint and its tests are still here, so turning it back on only means adding the form back to the page.

Most banks have a "Download transactions" button. The importer looks for a Date column, a Description (or Payee) column, and either one Amount column or separate Debit and Credit columns. It skips account info lines above the header.

- **Signs.** Many banks show purchases as negative numbers and some show them as positive. Each account has a "Purchases negative in CSV" checkbox in Setup. If an import shows purchases as refunds, remove those rows, flip the box, and import again.
- **Duplicates.** Each row is fingerprinted by account, date, amount and description. Re-importing a file, or a download that overlaps an earlier one, only adds the new rows. Two identical purchases on the same day in one file are both kept.
- **Categories.** Rules in Setup match text in the store name, and the later rule wins when two match. Picking a category by hand on a purchase always wins. Changing a rule recategorizes old purchases too.
- **Not spending.** Card payments, transfers, paychecks and bill payments go in the "Not spending" category, so they don't count toward the budget or get counted twice with the Bills tab. Add a rule for each bill's payee.

## Backups

Copying a live SQLite file can catch it halfway through a write. So the app makes its own safe copy once a day using SQLite's backup API, writes it to `data/backups/budget-YYYY-MM-DD.db`, and keeps the last 14.

Back up the `data/backups` folder, not the live `budget.db`:

- NAS snapshots on the share that holds `data/`.
- Offsite: point restic at `data/backups`. restic encrypts everything before it leaves the NAS.

To take a copy right now, for example before an upgrade:

```bash
docker exec budget python -m app backup
```

To restore:

```bash
docker compose -f compose.nas.yaml down
cp data/backups/budget-2026-11-29.db data/budget.db
rm -f data/budget.db-wal data/budget.db-shm
docker compose -f compose.nas.yaml up -d
```

Check now and then that new files show up in `data/backups`. If a backup fails, the error shows in `docker logs budget`.

## Layout

```
app/__main__.py   admin commands (add-user, reset-password, backup)
app/main.py       API routes, setup and login, security headers, daily backup thread
app/auth.py       passwords, sessions, login limits, Cloudflare Access check
app/db.py         schema, default categories, users, backup
app/importer.py   CSV parsing and duplicate fingerprints
app/rules.py      store name to category matching
app/budget.py     the monthly math
app/static/       the page (index.html, app.js, app.css)
tests/            pytest
samples/          made-up CSVs for trying it out
```

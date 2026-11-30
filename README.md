# Household budget

A small self-hosted budget app. Each category gets a monthly limit, and the page shows how much is left to spend, which bills are due, and what each card owes. Transactions come in from bank and card CSV downloads. Bank logins are never stored.

- Backend: Python FastAPI with one SQLite file.
- Frontend: plain HTML and JS, with a strict CSP (`script-src 'self'`, no inline code). Pages are built with `textContent` only, never `innerHTML`.
- Login: Cloudflare Access. The app checks the `Cf-Access-Jwt-Assertion` header against your team's signing keys. There is no password system in the app.
- Households: every row carries a household ID, so a friend or family member can have their own separate budget on the same server.

## Try it locally

With Docker:

```bash
docker compose up --build
```

Open http://localhost:8000. You're signed in as `dev@localhost`. That only works on localhost, and only when `DEV_USER` is set.

Without Docker (Python 3.9 or newer):

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
DEV_USER=dev@localhost .venv/bin/uvicorn app.main:app --port 8000
```

Then import `samples/sample-card.csv` into "Credit card" and `samples/sample-checking.csv` into "Checking" on the Purchases tab. Both files are made up and dated November 2026, so use the arrows at the top to go to that month.

Run the tests:

```bash
.venv/bin/python -m pytest -q
```

## Run it on the NAS

1. Copy the folder to the NAS, then create the data folder and give it to the container's user (uid 10001):

   ```bash
   mkdir -p data && sudo chown 10001:10001 data
   ```

2. In Cloudflare Zero Trust, add a self-hosted Access application for the hostname you want (for example `budget.example.org`). Allow only the emails that should get in. Copy the application's **AUD tag**.

3. `cp .env.example .env` and fill in your team domain, the AUD tag, and the Docker network your cloudflared container uses.

4. Start it:

   ```bash
   docker compose -f compose.nas.yaml up -d --build
   ```

5. In the tunnel, add a public hostname that points to `http://budget:8000`. No ports are published on the NAS.

6. Add yourself and pick a household name. A new household starts with default categories and rules:

   ```bash
   docker exec budget python -m app add-user you@example.com "Home"
   ```

   Run it again with someone else's email and the same household name to share a budget, or a new name to give them their own. `python -m app list-users` shows who's set up.

Access and the users table both have to say yes. Someone who gets past Access but isn't in the users table only sees an error.

## CSV import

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
app/main.py       API routes, security headers, nightly backup thread
app/auth.py       Cloudflare Access JWT check and the localhost dev login
app/db.py         schema, default categories, add-user, backup
app/importer.py   CSV parsing and duplicate fingerprints
app/rules.py      store name to category matching
app/budget.py     the monthly math
app/static/       the page (index.html, app.js, app.css)
tests/            pytest
samples/          made-up CSVs for trying it out
```

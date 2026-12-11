# Changelog

## Unreleased

Everything below is on `:edge` once merged, and on `:latest` with the next release.

**Running it (read this before updating)**
- `:latest` now moves only with a release. `:edge` follows every change on `main`; set `BUDGET_TAG=edge` to keep getting them as soon as they're merged.
- The app runs as user 1000, group 10, instead of 10001, and never changes owners itself. An older install stops with a message naming the folder; set `PUID=10001` and `PGID=10001`, or give the folders to the new user once (Upgrading to 1.2 in the README).
- An older image won't open a database a newer one has upgraded. It stops with a message and changes nothing.
- One-line restore: `python -m app restore latest`, with the database it replaces kept so the restore can be undone.
- Secrets can come from files (`SMTP_PASSWORD_FILE` and the like), for Docker secrets.

**Sign in with your own identity provider**
- Set `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` and `APP_URL`, and the login page gets a "Sign in with ..." button for Authentik, Authelia, Keycloak, Pocket ID, Google or any OpenID Connect provider.
- Each person links their provider account once in Settings, Account, after typing their password. Accounts are never matched by email. Two-step sign-in still asks for its code, and passwords keep working.
- The way back to the app comes from `APP_URL`, never from proxy headers. Sign-ins use PKCE, a nonce and the provider's keys, checked with Authlib.

**Import from your bank**
- Purchases has an Import button. Pick the account and your bank's CSV file, and you see what it would add before anything is saved. Rows already imported are marked and skipped.
- If the file's columns have names the app doesn't know, you pick the date, store and amount columns. Each account remembers them, and whether purchases are negative numbers, so next month's file needs no picking.
- Undo an import: right after it, or later from the Recent imports list in the Import sheet. Every purchase it added goes, even ones changed or split since, and importing the file again brings them back.
- After an import the list moves to the month the purchases are in.

**Sorting purchases**
- Pick a category for a purchase by hand and the app asks once whether that store should always go there. The rule uses the store's name up to its first number, so "ZESTY TACOS #4411" becomes "zesty tacos".
- Select on Purchases lets you tick several purchases and move them to one category at once, with Undo.

**Email setup**
- After the first account is made and the setup guide is done, the app offers to turn on email, with the same form and test email as Settings. Say Not now and it asks once more when you first invite someone, then never again. Email from `.env` skips the offer.

**Overview**
- On a computer, Overview is two columns that always end on the same line, however many categories, cards or savings accounts you have.
- Spending comes first. A Total budget box sits above the categories, and its bar is split into one color per category by what each has spent.
- Coming up has a Paid this month group. Paid rows are tinted green with a check.
- The ring draws itself on first open, like a clock hand running once round from 12, then fills to what you've spent. Reduce Motion skips it.

**Phones**
- The Plan tab is now More, with a search at the top that jumps to any screen or setting by plain words.
- Setup, Share and Settings are on More, and Setup is back in the phone menu.
- Back and forward follow you between screens, so the browser buttons, Android's back gesture and the iPhone edge swipe all work.

**Look**
- Soft raised cards on every screen, in light and dark.
- The percent chips on What you owe line up down the list.

**Setup and pay**
- Hourly pay with uneven hours, and couples with two incomes sharing one account.
- Moves between checking and savings are recorded.
- Passkey sign-in (Face ID, a fingerprint or a phone PIN) on the app's https address.

**Faster**
- The page's script and styles are cached until the next update, and fonts for a month. The page itself and your data are never cached, so updates still show on the next open.

**Fixes**
- A bill due the same day you type your balance, and purchases saved that day, are counted correctly.
- The app ignores faked forwarded-for headers.

## 1.1.0 (2026-12-04)

A new look and an easier start. Nothing to change on your side; pull the new image.

**Setup**
- Start any day of the month. Setup asks for checking and card balances as of today, and purchases dated before that count in spending without changing balances.
- A card's setup balance is what it owed at the end of last month, so bills added later don't stack on top of it.
- Finish later, then pick setup back up from Overview or Setup.
- Setup and Settings are centered cards with colored icons, two to a row on a computer and one on a phone.

**Look**
- A softer default look: cream light mode, grey dark mode, and a color for each kind of money (pay gold, bills blue, spending green, cards orange, savings pink). The old flat look stays as Classic in App appearance.
- Overview sections are trays with each item on its own row. Purchase rows show category and card.

**Phones**
- Hover effects only on a mouse, the right keyboard button on every field (next, go, done), number pads for due days, and touch fixes.

**Fixes**
- Update balances no longer stops when you have no savings accounts.

**Under the hood**
- About 200 fewer lines of repeated code, with no change in behavior.
- Gitleaks scans the code and its history for secrets on every push.
- The image build always reinstalls the base system's security fixes, so a cached layer can't hold back a fix like this week's openssl one.
- Build actions moved to their current major versions.

## 1.0.2 (2026-12-03)

A security release. Update soon if more than one household uses your server, or if it's reachable from the internet.

**Fixes**
- **Admins are now scoped.** Admin used to mean the whole server, and an invite to start your own budget made that person an admin, so they could reset anyone's password and sign in as them. Now the account that ran setup runs the server (email, the app's address, backups, new households). Other admins run only their own household. On upgrade, the first admin ever made keeps server rights.
- **Faked sign-in addresses.** Any device on your network could claim to be another address, which filled Recent sign-ins with made-up ones and got around the per-device limit. Set `TRUSTED_PROXIES` if you use a tunnel (see `.env.example`).
- **A used two-step code is remembered in the database,** so a restart can't let it in twice.
- **Turning two-step on or off signs out your other devices.**
- **Server commands work on encrypted installs.** `reset-password` and `list-users` used to fail with "file is not a database". New: `python -m app unlock USERNAME`.
- **A lost key file stops the app** instead of making a new key that can't open your data.
- **Request size limit counts real bytes,** and a bad `Content-Length` gets a 400 instead of a crash.
- **At most two password hashes at once,** so a burst of sign-ins can't run the container out of memory. The compose memory limit is now 512 MB.
- **Locks last at most an hour,** so a stranger can't keep you out for a day.

**Image and setup**
- Encryption is on by default in the image itself, not only through compose.
- Two-stage build, every package locked with hashes, base image pinned by digest, pip not shipped.
- Over HTTPS, the session cookie is `__Host-` only and HSTS is on. Plain http on the LAN works as before.
- compose: backups get their own volume (`/backups`), `init: true`, and optional `LAN_BIND`. If you keep your own compose file, add the backups volume from the new one. Old backups stay in the data volume under `/data/backups`.
- Requirements: `requirements.in` lists the top-level packages, `requirements.txt` is the hash-locked list the image installs.

**Checks**
- The tests that walk every route had only been seeing 7 of the 71 since the code was split into files. They see all of them again, and a test now fails if that ever slips. Nothing was exposed meanwhile.
- CI runs Bandit; CodeQL scans the code; every GitHub Action is pinned to a commit. SECURITY.md has a threat model.

## 1.0.1 (2026-12-02)

- The page's script is now one file per part of the app in `app/static/js`. The server joins them and sends the same single script as before, byte for byte, so nothing changes for anyone using the app.

## 1.0.0 (2026-12-02)

The first official release.

**Your month**
- Overview with one ring for how much of the budget is spent, then Coming up, Spending, Cards and Savings. They take turns on their own, and stay put with reduced motion.
- Coming up lists paydays, bills and subscriptions for the next 30 days, in date order.
- Update balances: type checking, savings and every card from your bank in one go. It shows up on the 1st, from Setup, and from the Cards list.
- Card balances, payments, and how much of your limits you're using. Cards with no preset limit are left out of that math.

**Setup**
- A first-run guide, one question per screen, that saves as you go. It asks for each card's balance too.
- Categories as cards, with minus and plus for the limit and switches for Counts as spending and Rolls over.
- Edit lists are compact on a phone, with the drag handle down the left edge and Add another instead of an empty form.
- Info buttons on the fields that need explaining.

**People**
- Invite links that work once, for a shared budget or someone's own. They open even in a browser that's signed in as someone else.
- Share in the menu under your name: admins invite, everyone else can pass on the app itself.
- Optional two-step sign-in and email password resets.

**Your data**
- Download everything any time.
- Remove a month, start over, delete a household, or delete your own login.
- The database and backups are encrypted on disk.

**Under the hood**
- One set of text sizes on every screen.
- The server code is split into one file per part of the API.
- The app checks for a new version when it's reopened and every 15 minutes, and offers to refresh.
- Each release is published as its own image tag, like `:1.0.0`, as well as `:latest`.

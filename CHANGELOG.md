# Changelog

## Unreleased

Everything below is on `:edge` once merged, and on `:latest` with the next release.

**Running it (read this before updating)**
- `:latest` now moves only with a release. `:edge` follows every change on `main`; set `BUDGET_TAG=edge` to keep getting them as soon as they're merged.
- The app runs as user 1000, group 10, instead of 10001, and never changes owners itself. An older install stops with a message naming the folder; set `PUID=10001` and `PGID=10001`, or give the folders to the new user once (Upgrading to 1.2 in the README).
- An older image won't open a database a newer one has upgraded. It stops with a message and changes nothing.
- `scripts/budget-restore-test.sh FOLDER` runs as the same user as the app, so it can read the key on servers that set `PUID` and `PGID`. It used to stop with "Permission denied".
- One-line restore: `python -m app restore latest`, with the database it replaces kept so the restore can be undone.
- Secrets can come from files (`SMTP_PASSWORD_FILE` and the like), for Docker secrets.

**Demo**
- Demo mode (`DEMO_MODE=1`, `compose.demo.yaml`): a public try-it copy with made-up data. Each visitor gets their own sample budget, deleted after 24 hours. Sign-in, passwords, email, admin, exports, imports and backups are off. See docs/demo.md.
- The demo can ask for one shared login (`DEMO_PASSWORD`, username `user`) that you publish for your readers, so bots and scanners don't get in. Wrong tries count per device.
- Demo visitors get a thank-you note and a short tour of the main parts, with Next, Back and Skip. "Take the tour" in the account menu replays it. The demo has Log out, and "Demo with sample data" shows once per sign-in instead of on every page.
- Demo limits so one visitor can't spoil it for others: 1,500 rows per table in each copy, 120 changes a minute per address, 64 KB requests.

**A new look**
- On a computer the menu is a slim bar on the left. Next to it, a column shows what you have, what you owe and what's coming up, on every page. Below 1180 pixels wide those lists go back on the Overview. Phones keep the tabs at the bottom.
- The Overview starts with Safe to spend and a ring split by category. Pace this month sits beside it, then Limits (it was called Spending on the Overview) and your latest purchases.
- Lists are grouped rows on a soft tray. Buttons are black in light mode and white in dark, and your accent color is on the charts and the open tab. Classic keeps its flat colors and accent buttons.
- An eye button at the top hides and shows amounts. Hiding now also covers what's left under each limit, card limits and the budget label on the chart.
- The lettering is Onest. Turning off motion still turns off all of it.

**Bills**
- A calendar on Bills shows the month at a glance: paydays, bills and subscriptions on their days. Tap a day to see what it holds. It follows the month picked at the top.
- Bills finds charges that repeat in your purchases and suggests adding them as a bill or a subscription. It needs three about a month (or three months) apart, or four weekly ones at the same price. Nothing is added until you say yes, and a no is remembered.
- A subscription added this way starts with the next charge, so nothing is logged twice. A bill moves this month's purchase to Not spending, so the money counts once.
- Phone alerts: the day before a bill is due, and when a category goes over its limit. They're off until you turn them on in Settings, Alerts, on each device. Names and amounts stay off the lock screen unless you turn them on. On an iPhone, open Budget from the Home Screen and use the https address. The README says what gets sent, and to whom.
- The database moves to version 34 (three new tables). A copy is saved first, as always.

**Email**
- Your email has to be confirmed before password reset links go to it. Add it in Settings, under Account, and open the link that arrives. Addresses saved before this update still work.
- Forgot password asks for your username only.
- If the server can send email, everyone except the server's admin adds and confirms an email before using the app. If the mail server turns the message down, they can continue for now.

**Getting back in without email**

- Forgot password no longer needs email. An admin taps Reset link next to the person in Settings, under People and sharing, then copies or shares the link, like in a text. It works once, for 24 hours, and making a new one cancels the old one. Without email, the sign-in page's Forgot password? says to ask the admin for one.
- Security alerts (a locked sign-in, a changed password, two-step turned off, a new admin, a failed backup) now also wait in the app and show the next time the person opens it, until they tap Got it. Email still sends them too when it's on.
- The app no longer asks "Turn on email?" after setup and at invites. Email is still in Settings for anyone who wants it.

**Month-end bank import**

- Importing a bank file now checks it against what you typed in. Each row is Already logged, Missing or Maybe a match. A row is Already logged when the amount matches to the cent, it's within 3 days, and the store name lines up loosely ("AMZN MKTP US*2K4" and "Amazon"). Maybe a match means the amount fits but the store or date is off, up to 7 days.
- Missing rows are picked to add, and Pick all takes a whole group. A maybe goes in only if you pick it. Rows already logged are never added again, even if picked. Each purchase matches one bank row, so two $5 coffees stay two. A split purchase matches its total.
- When the file has the bank's transaction ID (Transaction ID, Reference Number and the like), it's used to spot rows already imported, even if the bank later renames them. Files imported before this still count.
- The demo can import now, with "Try a sample bank file".
- A bank row with the same store, within 3 days, and an amount a little off (up to $5 or 10% of the bank's amount, whichever is smaller) is now a Maybe a match instead of Missing. That covers tips, gas holds and pending vs posted amounts. It shows both amounts with Use bank amount (the logged purchase takes the bank's amount), Keep mine, and Not the same (the row moves to Missing). Nothing changes until you tap one and press the button. Exact amounts are matched first, and each purchase still matches one row. A split purchase only matches its exact total.

**Read my LES**

- Setup > Pay has Read my LES. Pick the PDF from myPay and the app reads base pay, BAH, BAS, other pay, taxes, TSP traditional and Roth percents, allotments, the mid-month and end-of-month checks, and the month it covers. You check and fix the numbers, then Save sets your pay on the 1st and 15th and your TSP line, and says if your pay changed.
- The PDF is read in memory on your server and never kept. Name, SSN and address come out first. Nothing goes to an outside service. Try the sample shows how it works with made-up numbers, and that's all the demo reads.

**Trips**

- A new tool for TDY, PCS and work travel. Put purchases on a trip and they stay out of your budget. Add the money you're paid for it, like an advance or a voucher, and the trip shows what's still to come.
- When all the money is in, settle the trip. Anything extra goes in as income, and anything that wasn't covered goes in as a purchase. You can open it again to undo that.
- A trip that still has purchases, or is settled, can't be removed. The app says why, so its purchases don't quietly drop out of your budget. An empty one can still go.
- A month that holds part of a settled trip can't be removed until you open the trip again, so the trip's numbers can't change while it's settled.
- While a trip is settled, nothing else can change its numbers either: undoing a bank import with its purchases, taking the bank's amount for one, changing categories in bulk, removing or renaming Paid back, or removing the income or purchase that settling added. The app says which trip to open first. You can still pick a category for the purchase that settling added.
- Settling a trip that wasn't fully paid back needs a checking account. Without one, the app now says so instead of failing.
- When a change is turned down anywhere in the app, like editing a purchase or paying a card, the message stays up instead of vanishing as the page reloads.
- Pick a trip when you add a purchase, or later from the purchase itself.

**Pay**

- A paycheck can show base pay, BAH and BAS on their own lines, with what's left after taxes. Reading your LES fills them in. Your budget still goes by what lands in your account.

**Your data**

- Download a copy now includes pay, card payments, subscriptions, goals, debts, retirement, net worth history and trips. It used to leave those out.

**Savings buckets**

- Goals can hold set-aside money now. Say where each one is kept, in checking or a savings account, and use Add money and Take out. What's kept in checking comes off Safe to spend, with its own line under the balance card.
- What you set aside in checking this month counts toward your planned savings, so it isn't held back twice.
- The Goals page shows how much of each account is in buckets and how much isn't. A goal can have no target.
- Goals you already had don't change any number until you pick where they're kept.
- Overview's Savings has a button that opens your buckets, or starts the first one.

**Fixes**
- On a computer, Overview shows the newest 5 of Earlier this month, with a button to see them all on the calendar, so a long month doesn't leave half the page empty. Phones keep the whole list. The calendar now shows other money in too, like a payback.
- Reports no longer leaves a big empty space under the charts on a computer. In "Where your pay went", each amount now sits next to its name.
- Going back to Purchases brings back the categories you had picked there. Before, it could show every category again.
- Tapping a category on Overview shows its purchases on every card. A card or account you had filtered by earlier used to stay on, so the list could be short.
- The Total budget bar counts purchases that don't have a category yet, the same as Left to spend and Safe to spend, and says how much of it that is. Before, the bar left them out, so it could show more money left than the card above it.
- Start over is admin-only now and asks for your password, the same as deleting the household. Before, anyone who could edit could wipe all history with just the household name. Remove a month asks you to type the month again.
- Coming up on Overview shows your expected paychecks for the next 30 days, including next month's first payday. Before, it only showed paydays in the month on screen, so after the last one of the month was logged, pay vanished from the list.
- Overview category cards are all the same height on a phone. The amount stays on one line on the right, and a long name like Shopping & Household ends in an ellipsis instead of wrapping.
- A paycheck that came in early or late can have its date changed: open it in Purchases and set Came in on. It still counts as the same scheduled paycheck, so that payday isn't asked about again, and balances use the day it really came in.
- Purchases on a phone: the filter chips no longer run off the side of the screen. The row is All, Last 7 days, Refunds and one Category chip that opens a list of this month's categories (and Needs a category). The chip shows the category you picked, with its color. On a phone the four chips stay on one row (Last 7 days reads 7 days there), and a long category name shortens with an ellipsis.
- Asking for a password reset link no longer clears the wrong-password count. Anyone can ask for a link, so someone guessing could ask after every 4 tries and never get locked out. Now only a good sign-in, a finished email reset or an admin unlock clears it.
- The sign-in page now opens in the theme you picked, light or dark, instead of the device's. Since Dec 8 the app wasn't saving your look on the device, so sign-in fell back to the device setting. The first sign-in on a new device still follows the device until you've signed in once.
- Add a purchase picks the card you used last again, which the same bug had stopped.
- A bill due the same day you type your balance, and purchases saved that day, are counted correctly.
- The app ignores faked forwarded-for headers.

**Sign-in**
- A new sign-in screen. On a computer it's two halves, a colored panel with the app's promise on the left and the form on the right. On a phone the panel is a short band above the form.
- Moving between sign-in screens (log in, code, reset, invite) a liquid wave rises over the card, swaps the screen under it and runs off the top. Reduce Motion fades instead.
- A wrong password, code or a typo in a form shakes the card, marks the field in red and shows the message in a red box. Reduce Motion skips the shake.
- Bigger fields and buttons, and a 44-point show/hide eye on every password field.

**Security**
- Turning on encryption no longer keeps an unencrypted copy of the database. The app checks that the encrypted copy opens and has the same rows in every table, then deletes the plain file. If the check fails, nothing changes and the app says so.
- Unencrypted copies left by older versions can be removed in Settings > Your data (server admin only) or with `python -m app remove-plain-copies`.
- New headers on every response: Permissions-Policy (unused browser features off, passkeys still on), Cross-Origin-Opener-Policy and Cross-Origin-Resource-Policy. Refused requests get the full set of headers too.
- Email without encryption (`SMTP_SECURITY=none`) is refused unless the mail server is on this machine, your home network or a tailnet. A misspelled setting no longer falls back to plain text. Certificate checks stay on, with TLS 1.2 or newer.
- Passwords follow NIST SP 800-63B-4: at least 15 characters, or 8 if you use two-step sign-in or a passkey, up to 256. No rules about numbers or symbols. Common and leaked passwords, and passwords containing your username, are refused.
- If your current password is shorter than that, the app asks once after you sign in whether you want to pick a longer one. Later skips it for good.
- Sign-ins end after 14 days without a visit, and after 30 days however active.
- Changing the server's settings, turning off someone's two-step sign-in and downloading a full export ask for your password again if you haven't typed it in the last 15 minutes. Wrong tries count toward the usual lock.
- Changing your password gives this device a new session and signs out the rest. Changing someone's role signs them out.
- A security log in Settings > Your data (server admin only): lockouts, password and two-step changes, people and access changes, and server settings, with who and when. It never records what was typed.
- The server's admin gets an email when someone becomes an admin, including a new household's owner, and when a daily backup fails.
- CSV import errors are fixed sentences, like "Line 4: the date isn't one we can read." They never repeat what was in the file or an error's internals. A file the CSV reader can't handle gets a plain message instead of a server error.

**Backups**
- `python -m app verify-backup` is a restore test: it opens a backup with the key, checks it and counts rows, without touching the live database.
- `scripts/budget-offsite-backup.sh` copies encrypted backups to a folder you sync off-site, and never sends an unencrypted file or the key. `scripts/budget-restore-test.sh` runs the monthly restore test, on the server's backups or on the off-site copies. The README has a 3-2-1 section.

**Docs**
- The README and `.env.example` explain `LAN_BIND=127.0.0.1`, which closes the plain-http port to your network so only HTTPS routes (Cloudflare Tunnel, Tailscale) reach the app. The default is unchanged.
**Accessibility**
- Checked every screen with axe-core against WCAG 2.2 AA, in light and dark, on a phone and a computer. Two fixes: the profile button on phones now has a name screen readers can say, and the bars on the Reports chart start their name with the month as shown, so voice control can find them.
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
- After the first account is made and the setup guide is done, the app offers to turn on email, with the same form and test email as Settings. Say Not now and it asks again each time you invite someone, until password resets by email work. Email from `.env` skips the offer.
- Household admins see a line under each invite link saying that the person who runs the server resets passwords.
- The email form has plain numbered steps with buttons to the right Google, Apple or Yahoo page, a How does this work? card, and a hint under each box.

**Overview**
- On a computer, Overview is two balanced columns under the Left to spend card. Each card goes into the shorter column, so a long Coming up or a long Spending list doesn't leave an empty gap beside it, at any window size. From 1440px wide every tab uses a wider page.
- Spending comes first. A Total budget box sits above the categories, and its bar is split into one color per category by what each has spent.
- Coming up has an Earlier this month group: every bill paid, paycheck received and subscription charged so far this month, newest first. Paid bills are tinted green with a check, and pay shows in green with a + amount.
- The ring draws itself on first open, like a clock hand running once round from 12, then fills to what you've spent. Reduce Motion skips it.

**Phones**
- The Plan tab is now More, with a search at the top that jumps to any screen or setting by plain words.
- Setup, Share and Settings are on More, and Setup is back in the phone menu.
- Back and forward follow you between screens, so the browser buttons, Android's back gesture and the iPhone edge swipe all work.

**Look**
- Colors are more consistent. The amber is warmer and the red leans toward brick. Amber now only marks things to look at, so ordinary upcoming bills are gray, and a budget that's on track is always green, whatever accent you pick. Emails use the app's cream and dark cards.
- One size standard across every page: text comes in seven sizes instead of 37, buttons and fields in three heights, and corners in four. Small grey text (the second line of a purchase, hints) is 14px instead of 13, and row text is 16px instead of 15. The standard is written down in docs/size-standard.md.
- Soft raised cards on every screen, in light and dark.
- The percent chips on What you owe line up down the list.

**Setup and pay**
- Hourly pay with uneven hours, and couples with two incomes sharing one account.
- Moves between checking and savings are recorded.
- Passkey sign-in (Face ID, a fingerprint or a phone PIN) on the app's https address.

**Faster**
- The page's script and styles are cached until the next update, and fonts for a month. The page itself and your data are never cached, so updates still show on the next open.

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

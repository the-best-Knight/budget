# Demo mode

`DEMO_MODE=1` runs the app as a public try-it demo with made-up data.

- Each visitor gets their own sample budget: about three months of paychecks, bills,
  subscriptions, cards and purchases.
- With `DEMO_PASSWORD` set, the page asks for one shared demo login first: username `user`
  (or `DEMO_USER`) and that password. Publish them where your readers will see them, so people
  get in and bots and scanners don't. Every sign-in gets a fresh copy. Wrong tries count per
  device: 20 in 15 minutes and that device waits. Without `DEMO_PASSWORD`, opening the page
  signs the visitor straight in.
- Visitors can change anything in their copy. Nobody sees anyone else's changes.
- Copies are deleted after 24 hours. At most 300 exist at once (`DEMO_MAX_COPIES`), and one
  address can start at most 20 an hour (`DEMO_PER_IP_HOUR`).
- Turned off: real accounts, sign-up and invites, passwords and resets, email, two-step and passkeys,
  admin and People, deleting the account, exports and signing in through an identity provider.
  Backups are off.
- CSV import is on, inside the visitor's copy and under the same row limits. "Try a sample bank
  file" builds a made-up bank download from that copy's own purchases, so the matching has
  something to show: rows already logged, a couple of maybes, one with a tip on top of what was
  logged, and a few missing.
- So one visitor can't spoil it for others: each copy's tables stop at 1,500 rows
  (`DEMO_MAX_ROWS`, enforced by the database), one address makes at most 120 changes a
  minute (`DEMO_WRITES_PER_MIN`), and requests are at most 64 KB. A full copy says so and
  only that visitor is affected. Keep the `/data` tmpfs size and the memory limit from
  `compose.demo.yaml`.
- The sign-in page shows "Demo with sample data. Changes reset." Inside, the same words show once
  per sign-in as a note that goes away. With a demo login, Log out in the account menu goes back
  to the sign-in page.
- A new copy opens with a thank-you note, then a six-step tour: Left to spend, categories,
  Coming up, logging a purchase, Purchases, and a last word. Next, Back and Skip move through it,
  Escape closes it, and "Take the tour" in the account menu plays it again. The real app has no tour.
- The demo won't start on a database that has real accounts in it.

Run it with `compose.demo.yaml`. Its database is in memory, so restarting the container starts
fresh. Behind Cloudflare Tunnel, put the demo on the tunnel's Docker network and set
`TRUSTED_PROXIES` to that network's range, so the limits see each visitor's own address.

Read my LES works only with the bundled sample (`app/samples/les-sample.pdf`, made-up numbers). Uploading a real LES answers 403 in the demo.

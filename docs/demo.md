# Demo mode

`DEMO_MODE=1` runs the app as a public try-it demo with made-up data.

- Opening the page signs the visitor in to their own sample budget: about three months of
  paychecks, bills, subscriptions, cards and purchases. There is no sign-in screen.
- Visitors can change anything in their copy. Nobody sees anyone else's changes.
- Copies are deleted after 24 hours. At most 300 exist at once (`DEMO_MAX_COPIES`), and one
  address can start at most 20 an hour (`DEMO_PER_IP_HOUR`).
- Turned off: sign-in, sign-up and invites, passwords and resets, email, two-step and passkeys,
  admin and People, deleting the account, exports and CSV import. Backups are off.
- Every page shows "Demo with sample data. Changes reset."
- The demo won't start on a database that has real accounts in it.

Run it with `compose.demo.yaml`. Its database is in memory, so restarting the container starts
fresh. Behind Cloudflare Tunnel, put the demo on the tunnel's Docker network and set
`TRUSTED_PROXIES` to that network's range, so the limits see each visitor's own address.

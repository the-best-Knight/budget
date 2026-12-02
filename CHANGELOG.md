# Changelog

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

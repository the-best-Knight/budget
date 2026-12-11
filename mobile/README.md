# Budget for iPhone

The Budget app on an iPhone, with no server. It's built from the same code the server runs:

- **The screens** are app/static, wrapped as an iPhone app with Capacitor.
- **The money math and the data** are the server's own Python code (app/), run inside the app with
  [Pyodide](https://pyodide.org) (Python built for the browser). web/phone.js hands each of the
  screens' /api requests to that code, in memory, instead of sending it over the network.
- **The budget** is one SQLite file in the app's Library folder, saved after every change. iOS
  keeps the app's files encrypted while the phone is locked. There's one person on the phone and
  no password.

## Build and run

    cd mobile
    npm ci                 # Capacitor 9 and Pyodide; needs Node 24 or later
    npm run build          # builds www/ (downloads the Python packages in py/wheels.json once)
    npm test               # runs the phone's request handler in Node against the built www/
    npx cap sync ios       # copies www/ into the Xcode project in ios/
    npx cap open ios       # opens it in Xcode (or: npm run ios to run on a simulator or phone)

The Xcode project in ios/ is kept in git, so there's no need to run `npx cap add ios`.

## Files

- web/phone.js: starts Pyodide, loads the Python code, answers /api requests, saves the budget file
- py/phone.py: the Python side: one signed-in person, no threads, requests run in place
- py/wheels.json: the Python packages, at the versions and SHA-256 hashes in requirements.txt
- scripts/build-web.mjs: builds www/
- test/: tests for the above, run with Node

# Security

Budget is meant to run on your own server, like a NAS, with nothing sent to anyone else.

## What's protected

- **Data on disk.** The database and every backup are encrypted with SQLCipher (AES-256). The key is a separate file, made the first time the app starts. Someone who copies the data folder or a backup can't read it without that file. Keep a copy of the key somewhere safe, because the data can't be opened without it. When an existing database is encrypted, the app checks the encrypted copy and then deletes the plain file, so no unencrypted copy is left behind.
- **Passwords.** Stored as scrypt hashes, never in a form that can be read back. New passwords follow NIST SP 800-63B-4: at least 15 characters, or 8 for someone with two-step sign-in or a passkey, up to 256, with no rules about character types. They can't contain the username or be on a list of about 38,000 common and leaked passwords, checked on the server with nothing sent anywhere. People whose older password falls short are asked once, after signing in, to pick a longer one.
- **Signing in.** Five wrong tries lock the account for 15 minutes, and every five after that for an hour. An admin can unlock it in Settings, or run `python -m app unlock USERNAME` on the server. One device guessing at many accounts gets slowed down too. Only a good sign-in, a finished reset or an unlock clears the count. Asking for a reset link does not. Every try is logged, and you can see your recent ones in Settings.
- **Phone alerts.** Off until someone turns them on for their own device. The words are encrypted for that device, messages go only to the known push services, and signing out stops them.
- **Two-step sign-in.** Optional, with any authenticator app, plus one-time backup codes. It runs inside the app with no outside service.
- **Passkeys.** Sign in with Face ID, a fingerprint or a phone PIN. A passkey can't be guessed, phished or reused from another site's leak, so it skips the password and the two-step code. Adding one asks for your password first. Wrong password guesses don't lock out passkey sign-in. Browsers only allow passkeys on https or localhost, so on a plain http LAN address people keep using passwords.
- **Your own identity provider (OpenID Connect).** Off unless `OIDC_ISSUER` is set. A provider account opens a budget account only after its owner links it in Settings with their password, and it's matched by the provider's id for the person, never by email. The way back to the app is built from `APP_URL`, never from `Host` or `X-Forwarded-*` headers. Each sign-in is tied to the browser that started it by a cookie and carries PKCE and a one-time nonce. The ID token's signature is checked against the provider's published keys (asymmetric only, never `none` or a shared secret), then its issuer, audience, expiry and nonce, with Authlib. Failed sign-ins count against the device like wrong passwords. Two-step sign-in still asks for its code.
- **Reset links from an admin.** An admin can make a one-time reset link for someone in their household (the server's admin, for anyone) and send it however they like. It works once, for 24 hours, and a new one cancels the old. Only a hash of it is stored, it's never made for your own account, and making one goes in the security log. Anyone holding the link can set that person's password until it's used, so send it somewhere only they read.
- **Alerts in the app.** Every security alert is also kept for the person in the app (the last 50, for 90 days) and shown the next time they open it, so alerts work without email. An alert can't reach someone who's locked out of the app until they're back in.
- **Password reset by email.** Optional. It sends from a mail account you already have (Gmail, iCloud, Yahoo or any SMTP server), set up by an admin in Settings or in `.env`. The app password is kept in the encrypted database and never shown again. The reset screen takes a username, never an email, and answers the same whether or not the account exists. Links go only to an address the person confirmed by opening a link sent to it while signed in. Changing the address means confirming again. Reset links work once and expire after 30 minutes. Mail goes over TLS 1.2 or newer with certificate and hostname checks. Sending without encryption is refused unless the mail server is on the same machine, the home network or a tailnet.
- **The container.** Runs as a normal user with a read-only filesystem, no Linux capabilities and no privilege escalation. The compose file caps it at 512 MB of memory, one CPU core and 200 processes, and keeps its log to three 10 MB files.
- **Two kinds of admin.** The account that ran setup runs the server: email, the app's address, backups and new households. Anyone else made an admin, like someone invited to start their own budget, runs only their own household. They can't see, change or reset anyone else's account.
- **Guessing addresses or IDs.** Every request is checked on the server: signed in, in the right household, and allowed to do it (admin, editor or view only). Rows from another household answer "not found", the same as rows that don't exist. A test walks every route the server has, including new ones, and fails if any of them lets someone through. The automatic API map (/docs) is turned off.
- **The browser.** Strict Content Security Policy, HttpOnly session cookies, and requests from other sites are blocked. Every response also sends Permissions-Policy (camera, microphone, location, payments and similar features off; passkeys on for this site only), Cross-Origin-Opener-Policy and Cross-Origin-Resource-Policy set to same-origin, no framing, no referrer and nosniff.
- **Sessions.** A sign-in lasts at most 30 days, and ends after 14 days without a visit. Changing the server's settings, turning off someone's two-step sign-in and downloading a full export need your password typed in the last 15 minutes on that device. Changing your password gives this device a new session and signs out every other one. Changing someone's role signs them out.
- **Reading an LES.** A myPay LES has your name and SSN on it. The PDF goes only to your own server, is read in memory and dropped, and is never written to disk, the database or a log. Name, SSN and address lines come out of the text before anything else reads it, and any other SSN-shaped number is blanked. What comes back is only pay and TSP numbers and the month, and nothing is saved until you check them. A test sends a made-up LES with a fake SSN and checks it shows up nowhere. The demo reads only a sample with made-up numbers.
- **Security log.** Lockouts, password and two-step changes, people and access changes, and server settings are logged with who did it and when, and kept for a year. Only the server's admin can read it (Settings > Your data). It never records what was typed, so no password, code, token, key or mail password ends up in it. The server's admin gets an email when someone becomes an admin or a daily backup fails.

## Threat model

What the app is built to hold up against, and what it isn't.

| Who | What they might try | What stops them |
| --- | --- | --- |
| A stranger on the internet (through a tunnel) | Guessing passwords, setup codes or invite links | Per-account locks, a per-device limit, scrypt hashing, optional two-step sign-in, passkeys |
| Someone on your home network | Faking their address to dodge limits, reading traffic | Only a listed proxy (`TRUSTED_PROXIES`) may say who the visitor is. Use HTTPS outside the LAN; plain http on the LAN is readable by others on it. `LAN_BIND=127.0.0.1` closes the plain-http port so only HTTPS routes reach the app |
| Another household on the same server | Reading or changing your data, taking over your account | Every row is checked against your household. Household admins can't reach anyone outside their household |
| A web page you visit | Making your browser act on the app (CSRF), framing it, running script in it | JSON-only writes with an Origin check, SameSite cookies, strict CSP, no framing |
| Someone with a copy of the data folder or a backup | Reading your budget | SQLCipher encryption; the key lives in its own file and volume |
| A dead disk, ransomware or a lost NAS | Losing your budget | Daily encrypted backups; the README's 3-2-1 steps put a copy on another disk and off-site, with a monthly restore test |
| Someone who can run commands on the server | Anything | Out of scope. They can read the key. Keep the server patched and SSH locked down |

Also out of scope: a compromised phone or browser, and the mail account used for reset links (whoever controls it can reset passwords for accounts that use it).

## What it doesn't protect against

The app has to hold the key to work. Someone with full admin access to the running server can read it. Keep the server updated, keep SSH locked down, and turn on two-step sign-in if the app can be reached from the internet.

## How each release is checked

Every push runs the tests (once against an encrypted database), checks the Python packages for known vulnerabilities, lints the Python code with Bandit, scans the image with Trivy, and only then publishes it. CodeQL scans the server and the page's script on every push and every week, and Gitleaks scans the code and its whole history for any secret that shouldn't be committed. Published images include a list of their contents (SBOM) and build provenance, and are signed with Sigstore. The published image is scanned again every week.

Every GitHub Action is pinned to a commit, and every workflow starts with a read-only token. OpenSSF Scorecard grades the repo's supply-chain habits every week and posts the results to the Security tab.

To check that an image really came from this repository:

```bash
cosign verify ghcr.io/the-best-knight/budget:latest \
  --certificate-identity-regexp 'https://github.com/the-best-Knight/budget/' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

`scripts/budget-update.sh` does this check on every update: it pulls the new image, verifies the signature, and only restarts the app if it passes.

## Supported versions

Only the latest release gets security fixes. Stay on `latest`, or move your pinned version up when a release says it fixes a security problem.

## Reporting a problem

Please don't open a public issue for a security problem. Use GitHub's private vulnerability reporting on this repository instead. I aim to answer within 7 days and to ship a fix as soon as I can after that. You'll be credited in the release notes unless you'd rather not be.

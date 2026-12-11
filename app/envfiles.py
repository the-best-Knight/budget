"""Secrets from files: for each setting below, NAME_FILE can name a file that holds the value
(a Docker secret, like /run/secrets/smtp_password) instead of putting it in NAME itself, so it
stays out of `docker inspect` and the compose file. Read once, before anything else reads the
settings. Setting both NAME and NAME_FILE is refused, since it isn't clear which one is meant.
BUDGET_KEY_FILE is different: it's where the encryption key file lives, and the app reads it."""
import os

NAMES = ("SMTP_PASSWORD", "SMTP_USER", "SMTP_HOST", "SMTP_FROM", "APP_URL", "CF_ACCESS_AUD", "CF_ACCESS_TEAM_DOMAIN",
         "OIDC_ISSUER", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET")


def load(environ=os.environ):
    for name in NAMES:
        path = environ.get(name + "_FILE", "").strip()
        if not path:
            continue
        if environ.get(name, "").strip():
            raise SystemExit(f"Both {name} and {name}_FILE are set. Keep one of them.")
        try:
            with open(path, encoding="utf-8") as f:
                environ[name] = f.read().rstrip("\r\n")   # the file's trailing newline isn't part of the secret
        except OSError as e:
            raise SystemExit(f"Can't read {name}_FILE at {path} ({e.strerror}). Check the path and that the app's user can read it.")

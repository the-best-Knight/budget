"""Admin commands, run inside the container (docker exec -it budget python -m app ...):

  add-user USERNAME "Household name" [--admin]   asks for a password in password mode; --admin runs the server
  reset-password USERNAME                        asks for the new password, signs them out, unlocks
  unlock USERNAME                                clears a lock from too many wrong tries
  list-users
  backup [folder]
  restore [latest | BACKUP-NAME]                 with the app stopped: puts a backup in place of the live
                                                 database (the current one is kept first); no name lists them
  remove-plain-copies                            deletes unencrypted copies an older version left in the backups
  verify-backup [latest|FILE]                    the monthly restore test: opens a backup with the key and checks it
"""
import getpass
import sys
from pathlib import Path

from fastapi import HTTPException

from . import auth, db
from .repos import households as households_repo


def ask_password():
    while True:
        pw = getpass.getpass("New password: ")
        try:
            auth.check_new_password(pw)
        except HTTPException as e:
            print(e.detail)
            continue
        if getpass.getpass("Again: ") == pw:
            return pw
        print("Those didn't match.")


def _user(conn, name):
    row = conn.execute("SELECT id, username FROM users WHERE username = ?", (name.strip().lower(),)).fetchone()
    if not row:
        print("No such user.")
    return row


def restore(argv):
    from .main import BACKUP_DIR
    if len(argv) == 1:
        found = sorted(Path(BACKUP_DIR).glob("*.db")) if BACKUP_DIR else []
        print("\n".join(p.name for p in found) or f"No backups in {BACKUP_DIR} yet.")
        print("\nRestore one with:  python -m app restore latest   (or a name from the list)")
        return 0
    src, kept = db.restore(argv[1], BACKUP_DIR)
    print(f"Restored {src.name}." + (f" The database it replaced is saved as {kept.name}, so this can be undone the same way." if kept else ""))
    return 0


def main(argv):
    db.load_key()   # an encrypted database can't be opened without it
    if argv[:1] == ["restore"] and len(argv) <= 2:
        return restore(argv)   # before init: the live database may be the thing that's broken
    conn = db.init()
    admin = "--admin" in argv
    argv = [a for a in argv if a != "--admin"]
    try:
        if len(argv) == 3 and argv[0] == "add-user":
            name = argv[1].strip().lower()
            auth.check_username(name)
            if conn.execute("SELECT 1 FROM users WHERE username = ?", (name,)).fetchone():
                print(f"{name} already exists. Use reset-password to change their password.")
                return 1
            pw_hash = auth.hash_password(ask_password()) if auth.MODE == "password" else None
            households_repo.add_user(conn, name, argv[2], pw_hash, admin, server_admin=admin)
            print(f"Added {name} to {argv[2]!r}{' as an admin' if admin else ''}.")
        elif len(argv) == 2 and argv[0] == "reset-password":
            row = _user(conn, argv[1])
            if not row:
                return 1
            conn.execute("UPDATE users SET password_hash = ?, pw_upgrade = 0 WHERE id = ?", (auth.hash_password(ask_password()), row["id"]))
            auth.end_other_sessions(conn, row["id"])
            auth.record(conn, row["username"], row["id"], "", "password reset on the server", 2)   # clears a lock
            print("Password changed. They've been signed out everywhere, and any lock is cleared.")
        elif len(argv) == 2 and argv[0] == "unlock":
            row = _user(conn, argv[1])
            if not row:
                return 1
            auth.record(conn, row["username"], row["id"], "", "unlocked on the server", 2)
            print(f"{row['username']} is unlocked.")
        elif argv[:1] == ["list-users"]:
            for r in conn.execute("SELECT u.username, u.is_admin, h.name FROM users u "
                                  "JOIN households h ON h.id = u.household_id ORDER BY h.name, u.username"):
                print("\t".join([r["username"], r["name"]] + (["admin"] if r["is_admin"] else [])))
        elif argv[:1] == ["backup"] and len(argv) <= 2:
            from .main import BACKUP_DIR
            print(db.backup(conn, argv[1] if len(argv) == 2 else BACKUP_DIR))
        elif argv == ["remove-plain-copies"]:
            from .main import BACKUP_DIR
            gone = db.remove_plain_copies(BACKUP_DIR, str(db.Path(db.DB_PATH).parent))
            print("Removed: " + ", ".join(gone) if gone else "No unencrypted copies found.")
        elif argv[:1] == ["verify-backup"] and len(argv) <= 2:
            from .main import BACKUP_DIR
            name = argv[1] if len(argv) == 2 else "latest"
            if name == "latest":
                daily = sorted(db.Path(BACKUP_DIR).glob("budget-*.db"))
                if not daily:
                    print(f"No daily backups in {BACKUP_DIR} yet.")
                    return 1
                target = daily[-1]
            else:
                target = db.Path(BACKUP_DIR) / db.Path(name).name   # only files in the backups folder
            r = db.verify_backup(target)
            print(f"OK: {r['file']} opens with this server's key and passes the integrity check (schema v{r['version']}).")
            for t in ("households", "users", "accounts", "transactions"):
                if t in r["rows"]:
                    print(f"  {t}: {r['rows'][t]}")
        else:
            print(__doc__)
            return 1
    except RuntimeError as e:
        print(e)
        return 1
    except HTTPException as e:
        print(e.detail)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

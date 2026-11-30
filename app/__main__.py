"""Admin commands, run inside the container:

  python -m app add-user someone@example.com "Household name"
  python -m app list-users
  python -m app backup [folder]
"""
import sys

from . import db


def main(argv):
    conn = db.init()
    if len(argv) == 3 and argv[0] == "add-user":
        hh = db.add_user(conn, argv[1], argv[2])
        print(f"{argv[1].lower()} -> household {argv[2]!r} (id {hh})")
    elif argv[:1] == ["list-users"]:
        for r in conn.execute("SELECT u.email, h.name FROM users u JOIN households h ON h.id = u.household_id "
                              "ORDER BY h.name, u.email"):
            print(f"{r['email']}\t{r['name']}")
    elif argv[:1] == ["backup"] and len(argv) <= 2:
        from .main import BACKUP_DIR
        print(db.backup(conn, argv[1] if len(argv) == 2 else BACKUP_DIR))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

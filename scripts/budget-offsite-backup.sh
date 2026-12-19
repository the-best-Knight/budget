#!/bin/sh
# Copy the budget app's encrypted backups off this disk, into a folder your off-site sync
# (Proton Drive, another NAS, a USB disk) already picks up. Run it daily, after the app's own
# backup, from the NAS's task scheduler:
#
#   sudo sh /volume1/Docker/scripts/budget-offsite-backup.sh SOURCE DEST [KEEP]
#
#   SOURCE  the folder BUDGET_BACKUPS points to
#   DEST    a folder that gets synced off-site
#   KEEP    how many daily copies to keep in DEST (default 30)
#
# Only encrypted files leave. A file that isn't encrypted is skipped and the script exits 1,
# so the scheduler can tell you. The key file never goes with the backups: keep it in your
# password manager instead. Without the key, these copies can't be read, by anyone or by you.
set -eu

SRC="${1:?Usage: budget-offsite-backup.sh SOURCE DEST [KEEP]}"
DEST="${2:?Usage: budget-offsite-backup.sh SOURCE DEST [KEEP]}"
KEEP="${3:-30}"

[ -d "$SRC" ] || { echo "No backups folder at $SRC" >&2; exit 2; }
if find "$SRC" -maxdepth 1 -name '*.key' | grep -q .; then
  echo "Found a key file in $SRC. Move it out first: the key must never travel with the backups." >&2
  exit 2
fi
mkdir -p "$DEST"

status=0 copied=0
for f in "$SRC"/*.db; do
  [ -e "$f" ] || continue
  if [ "$(head -c 15 "$f")" = "SQLite format 3" ]; then
    echo "Skipped, not encrypted: $(basename "$f")" >&2
    status=1
    continue
  fi
  to="$DEST/$(basename "$f")"
  if [ ! -e "$to" ] || ! cmp -s "$f" "$to"; then
    cp -p "$f" "$to.part" && mv "$to.part" "$to"
    copied=$((copied + 1))
  fi
done

# keep the newest KEEP daily copies; named copies (before-v15-..., before-restore-...) stay
n=$(ls -1 "$DEST"/budget-*.db 2>/dev/null | wc -l | tr -d ' ')
[ "$n" -gt "$KEEP" ] && ls -1 "$DEST"/budget-*.db | sort | sed -n "1,$((n - KEEP))p" | while read -r old; do rm -f "$old"; done

echo "Copied $copied file(s) to $DEST. $(ls -1 "$DEST"/*.db 2>/dev/null | wc -l | tr -d ' ') backup(s) there now."
exit $status

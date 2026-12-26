#!/bin/sh
# Monthly restore test for the budget app. It opens a backup with this server's key, runs
# SQLite's integrity check and prints row counts. The live database is never touched.
#
#   sudo sh /volume1/Docker/scripts/budget-restore-test.sh          # newest backup in the app's backups folder
#   sudo sh /volume1/Docker/scripts/budget-restore-test.sh DEST     # newest copy in your off-site folder
#
# "OK" means that backup can be restored. Anything else: fix it before you need it.
set -eu

if [ $# -eq 0 ]; then
  exec docker exec budget python -m app verify-backup latest
fi
[ -d "$1" ] || { echo "No folder at $1" >&2; exit 2; }
IMAGE=$(docker inspect budget --format '{{.Config.Image}}')
# The user the app runs as here (PUID and PGID can change it): the key is readable only by its owner.
RUN_AS=$(docker inspect budget --format '{{.Config.User}}')
# A throwaway container with the app's key (read-only) and the folder to check (read-only).
exec docker run --rm --network none ${RUN_AS:+--user "$RUN_AS"} --volumes-from budget:ro -v "$1":/check:ro \
  -e BUDGET_DB=/tmp/check.db -e BACKUP_DIR=/check --entrypoint python "$IMAGE" -m app verify-backup latest

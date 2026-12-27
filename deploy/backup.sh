#!/usr/bin/env bash
# Nightly backup of the database, uploaded media and .env (holds FERNET_KEY: without it stored tokens cannot be read).
# Run from cron:  15 3 * * * cd /opt/creatorflow && ./deploy/backup.sh >> /var/log/creatorflow-backup.log 2>&1
# Copy the backup folder to another machine or bucket: a backup on the same disk does not survive losing the server.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
dest="${BACKUP_DIR:-/var/backups/creatorflow}"
stamp="$(date +%F-%H%M)"
mkdir -p "$dest"
compose=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
"${compose[@]}" exec -T db pg_dump -U cf -d cf -Fc > "$dest/db-$stamp.dump.part"
mv "$dest/db-$stamp.dump.part" "$dest/db-$stamp.dump"
cp .env "$dest/env-$stamp"
if [ "${BACKUP_MEDIA:-0}" = "1" ]; then
  # tar exits 1 when a file changes while it reads (a video being rendered): the archive is still good
  rc=0; "${compose[@]}" exec -T api tar -C /data -cz media > "$dest/media-$stamp.tar.gz.part" || rc=$?
  [ "$rc" -le 1 ] || { echo "media backup FAILED ($rc)"; exit "$rc"; }
  mv "$dest/media-$stamp.tar.gz.part" "$dest/media-$stamp.tar.gz"
fi
find "$dest" -type f -mtime +14 -delete
echo "backup ok $stamp"

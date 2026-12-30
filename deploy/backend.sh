#!/usr/bin/env bash
# Deploy or update the backend by hand, on the server:  ./deploy/backend.sh
set -euo pipefail
cd "$(dirname "$0")/.."
compose=(docker compose -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.backend.yml)
python3 tools/preflight.py
if [ -n "$("${compose[@]}" ps --status running -q db)" ]; then
  ./deploy/backup.sh          # a way back, before the database is upgraded
fi
git pull --ff-only
"${compose[@]}" up -d --build --remove-orphans
domain="$(grep -E '^DOMAIN=' .env | tail -1 | cut -d= -f2)"
for _ in $(seq 1 30); do
  if curl -fsS "https://api.$domain/health" > /dev/null; then echo "Backend is up: https://api.$domain"; exit 0; fi
  sleep 5
done
echo "The API did not answer at https://api.$domain/health. Check DNS, then: ${compose[*]} logs --tail=80 caddy api migrate"
exit 1

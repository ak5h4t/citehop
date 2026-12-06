#!/usr/bin/env bash
# Card #42: one uptime probe. Exit 0 when the site and the API answer, 1 otherwise.
#   scripts/uptime_check.sh https://search.example.org
# Run it every minute from cron or an external monitor; alert on two failures in a row.
set -euo pipefail
base="${1:-http://127.0.0.1:8080}"
health="$(curl -fsS --max-time 10 "$base/api/v1/health")" || { echo "DOWN api $base"; exit 1; }
echo "$health" | grep -q '"status":"ok"' || { echo "DOWN api status $base"; exit 1; }
curl -fsS --max-time 10 -o /dev/null "$base/" || { echo "DOWN web $base"; exit 1; }
curl -fsS --max-time 15 -o /dev/null "$base/api/v1/paper/9192723" || { echo "DOWN db $base"; exit 1; }
echo "UP $base"

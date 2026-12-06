#!/usr/bin/env bash
# Card #36: restore drill. Restores a backup into a throwaway MariaDB 11.8.9 container with no
# network, checks the checksum, runs the golden queries, prints the time to restore, and
# removes the container. It never touches the dev or prod database.
#   scripts/restore_drill.sh [backups/<dir>]      (default: the newest backup)
set -euo pipefail
cd "$(dirname "$0")/.."
dir="${1:-$(ls -1d backups/*/ 2>/dev/null | sort | tail -n 1)}"
dir="${dir%/}"
[ -f "$dir/dump.sql.gz" ] || { echo "no backup found (run make backup first)" >&2; exit 1; }
(cd "$dir" && shasum -a 256 -c SHA256SUMS)
name="citehop-drill-$$"
password="drill-$RANDOM$RANDOM"
cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; }
trap cleanup EXIT
started=$SECONDS
docker run -d --name "$name" --network none -e MARIADB_ROOT_PASSWORD="$password" \
  -v "$PWD/docker/my.cnf:/etc/mysql/conf.d/citehop.cnf:ro" mariadb:11.8.9 >/dev/null
for _ in $(seq 1 60); do
  docker exec "$name" healthcheck.sh --connect --innodb_initialized >/dev/null 2>&1 && break
  sleep 2
done
gunzip -c "$dir/dump.sql.gz" | docker exec -i -e MYSQL_PWD="$password" "$name" mariadb -uroot
restored=$((SECONDS - started))
echo "restored $dir in $restored s"
.venv/bin/python scripts/golden.py check --container "$name" --password "$password"
echo "restore drill passed: $dir, restore time $restored s"

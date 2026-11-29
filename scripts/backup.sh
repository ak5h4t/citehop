#!/usr/bin/env bash
# Card #36: logical backup of the CiteHop database.
#   scripts/backup.sh [dev|prod]        (make backup DB=dev)
# Writes backups/<target>-<UTC stamp>/{dump.sql.gz, SHA256SUMS, counts.tsv}. The dump is one
# consistent snapshot (--single-transaction). Keeps the newest BACKUP_KEEP (default 7) backups
# of the same target and removes older ones. Nightly: see docs/RUNBOOK.md "Backups".
set -euo pipefail
target="${1:-dev}"
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
case "$target" in
  dev) compose=(docker compose --env-file .env -f docker/docker-compose.yml) ;;
  prod) compose=(docker compose -p citehop-prod --env-file .env -f docker/prod/docker-compose.yml) ;;
  *) echo "usage: $0 [dev|prod]" >&2; exit 2 ;;
esac
cid="$("${compose[@]}" ps -q db)"
[ -n "$cid" ] || { echo "the $target database container is not running" >&2; exit 1; }
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
out="backups/$target-$stamp"
mkdir -p "$out"
started=$SECONDS
docker exec -e MYSQL_PWD="$DB_ROOT_PASSWORD" "$cid" \
  mariadb-dump -uroot --single-transaction --quick --routines --hex-blob \
  --databases "${DB_NAME:-citehop}" | gzip -6 > "$out/dump.sql.gz"
docker exec -e MYSQL_PWD="$DB_ROOT_PASSWORD" "$cid" mariadb -uroot -N -B "${DB_NAME:-citehop}" -e "
  SELECT 'papers', COUNT(*) FROM papers UNION ALL SELECT 'citations', COUNT(*) FROM citations
  UNION ALL SELECT 'emb_bge_base', COUNT(*) FROM emb_bge_base UNION ALL SELECT 'queries', COUNT(*) FROM queries
  UNION ALL SELECT 'qrels', COUNT(*) FROM qrels UNION ALL SELECT 'authors', COUNT(*) FROM authors
  UNION ALL SELECT 'paper_authors', COUNT(*) FROM paper_authors UNION ALL SELECT 'venues', COUNT(*) FROM venues
  UNION ALL SELECT 'concepts', COUNT(*) FROM concepts UNION ALL SELECT 'paper_concepts', COUNT(*) FROM paper_concepts
  UNION ALL SELECT 'runs', COUNT(*) FROM runs" > "$out/counts.tsv"
(cd "$out" && shasum -a 256 dump.sql.gz counts.tsv > SHA256SUMS)
echo "backup $out: $(du -h "$out/dump.sql.gz" | cut -f1) in $((SECONDS - started)) s"
keep="${BACKUP_KEEP:-7}"
ls -1d backups/"$target"-* 2>/dev/null | sort -r | tail -n +"$((keep + 1))" | while read -r old; do
  echo "removing old backup $old"; rm -rf "$old"
done

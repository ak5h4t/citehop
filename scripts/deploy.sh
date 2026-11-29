#!/usr/bin/env bash
# Card #39 and #41 (human step): deploy or roll back one version on the server.
#   scripts/deploy.sh v0.9.0          deploy (backs up first)
#   scripts/deploy.sh v0.8.2          roll back: the same command with the previous version
# Needs the images citehop-api:<version> and citehop-app:<version> on the host (built there,
# or pulled from REGISTRY). Writes the deployed version to .deployed-version.
set -euo pipefail
version="${1:?usage: scripts/deploy.sh vX.Y.Z}"
cd "$(dirname "$0")/.."
compose=(docker compose -p citehop-prod --env-file .env -f docker/prod/docker-compose.yml)
[ -n "${CITEHOP_NETWORK:-}" ] && compose+=(-f docker/prod/network-external.yml)
if [ -n "${REGISTRY:-}" ]; then
  for image in api app; do
    docker pull "$REGISTRY/citehop-$image:$version"
    docker tag "$REGISTRY/citehop-$image:$version" "citehop-$image:$version"
  done
fi
for image in api app; do
  docker image inspect "citehop-$image:$version" >/dev/null || { echo "missing citehop-$image:$version" >&2; exit 1; }
done
previous="$(cat .deployed-version 2>/dev/null || echo none)"
if [ -n "$("${compose[@]}" ps -q db)" ]; then scripts/backup.sh prod; fi
CITEHOP_VERSION="$version" "${compose[@]}" up -d --no-build --wait
scripts/uptime_check.sh "${CITEHOP_URL:-http://127.0.0.1:${CITEHOP_HTTP_PORT:-8080}}"
echo "$version" > .deployed-version
echo "deployed $version (previous: $previous). Roll back with: scripts/deploy.sh $previous"

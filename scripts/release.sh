#!/usr/bin/env bash
# Card #43 (human step): build a release locally. It never pushes unless you pass --push.
#   scripts/release.sh v0.9.0 [--push]
# 1. refuses a dirty tree or an existing tag, 2. runs every check, 3. scans for secrets,
# 4. builds citehop-api:<version> and citehop-app:<version>, 5. tags git (local only).
# With --push and REGISTRY set, it pushes the two images. Pushing git tags stays manual.
set -euo pipefail
version="${1:?usage: scripts/release.sh vX.Y.Z [--push]}"
push="${2:-}"
[[ "$version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "version must look like v1.2.3" >&2; exit 2; }
cd "$(dirname "$0")/.."
[ -z "$(git status --porcelain)" ] || { echo "commit or stash your changes first" >&2; exit 1; }
git rev-parse -q --verify "refs/tags/$version" >/dev/null && { echo "tag $version exists" >&2; exit 1; }
make lint test security-check frontend-check
docker run --rm -v "$PWD:/repo:ro" ghcr.io/gitleaks/gitleaks:v8.28.0 git --no-banner /repo
CITEHOP_VERSION="$version" docker compose -p citehop-prod --env-file .env -f docker/prod/docker-compose.yml build api app
git tag -a "$version" -m "CiteHop $version"
echo "built citehop-api:$version and citehop-app:$version; tagged $version locally"
if [ "$push" = "--push" ]; then
  registry="${REGISTRY:?set REGISTRY, for example ghcr.io/<owner>}"
  for image in api app; do
    docker tag "citehop-$image:$version" "$registry/citehop-$image:$version"
    docker push "$registry/citehop-$image:$version"
  done
fi

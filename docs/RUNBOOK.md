# Runbook (cards #35 to #43)

How to run, back up, deploy, roll back and watch CiteHop. Deploy (#39) and release (#43) are
human steps: nothing here runs on its own, and no script pushes or deploys unless you run it.

## The production stack (#35)

| Service | Image | Port | Notes |
|---|---|---|---|
| db | `mariadb:11.8.9` | none (internal) | volume `prod_db`, `docker/my.cnf` mounted |
| api | `citehop-api:<version>` | none (internal 8000) | non-root, read-only root FS, BGE model baked in, 2 workers |
| app | `citehop-app:<version>` | none (internal 3000) | Next.js standalone, non-root, read-only root FS |
| caddy | `caddy:2.10.2-alpine` | `CITEHOP_HTTP_PORT` (8080), `CITEHOP_HTTPS_PORT` (8443) | the only public entry; HTTPS for `CITEHOP_DOMAIN` |

```bash
make prod-up                      # build if needed, start, wait for all four to be healthy
make prod-health                  # status of each container
make prod-db-user                 # once per database: the read-only API user
make prod-down                    # stop (volumes kept)
```

If Docker cannot create another network ("all predefined address pools have been fully
subnetted"), join an existing one: `CITEHOP_NETWORK=<name> make prod-up`.

A new prod database is empty. Load it from a backup (below), or run the loaders against it
with `DB_HOST`/`DB_PORT` pointing at the prod db.

Settings live in `.env` (see `.env.example`): `API_DB_PASS`, `SEARCH_LOG_KEY`,
`API_STATEMENT_SECONDS`, `CITEHOP_DOMAIN`, `CITEHOP_VERSION`.

After a fresh data load, build the BM25 postings once: `make load-bm25` (about 15 s). Backups
include them.

Upgrading a database that already holds the corpus: run `make schema load-bm25` once before
the version that serves config N (the default) starts. Without it, N has no keyword hits. The API image bakes in both pinned models (BGE and the config R reranker); set
`CITEHOP_WARM_RERANKER=1` in `.env` to load the reranker at startup (the compose file passes
it, and `CITEHOP_RERANK_DEVICE`, to the API container).

## Backups and the restore drill (#36)

```bash
make backup DB=dev                # or DB=prod; backups/<target>-<UTC>/dump.sql.gz + SHA256SUMS + counts.tsv
make golden                       # record the golden answers from the live dev database
make restore-drill                # newest backup into a throwaway server, then the golden queries
```

- Keeps the newest `BACKUP_KEEP` (default 7) backups per target.
- Nightly, on the server (crontab of the deploy user):
  `15 3 * * * cd /srv/citehop && scripts/backup.sh prod >> backups/backup.log 2>&1`
- Copy `backups/` off the host (object storage or another machine). A backup on the same disk
  is not a backup.
- Run the restore drill after every schema change and at least monthly.

Measured on the M8 dev data (64,183 papers, vectors, authors, venues): dump 240 MB in 39 s;
restore into a fresh 11.8.9 server in 130 s; all 7 golden queries matched.

Restore into prod (destructive for the prod database, so stop the api first):

```bash
docker compose -p citehop-prod --env-file .env -f docker/prod/docker-compose.yml stop api app
gunzip -c backups/<dir>/dump.sql.gz | docker compose -p citehop-prod --env-file .env -f docker/prod/docker-compose.yml exec -T db sh -c 'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" mariadb -uroot'
make prod-db-user && make prod-up
```

## Load test and budget (#37)

```bash
make load-test API_URL=http://127.0.0.1:8000      # 8 users, 60 s, writes results/load_test.json
```

Budget (p95 per request group, 8 concurrent users with no think time, one host):

| Group | Budget p95 | Request |
|---|---|---|
| search | 2,500 ms | `POST /papers/search`, configs E, A, B |
| paper | 300 ms | `GET /paper/{id}` |
| graph | 1,500 ms | `GET /graph/paper:{id}?hops=1` |
| list | 1,000 ms | `GET /papers?page=n` |
| errors | under 1% | any non-200 |

The run fails if any line is over budget. Measured numbers are in `docs/RESULTS.md`.

## Release (#43, human)

```bash
scripts/release.sh v0.9.0          # checks, secret scan, builds both images, local git tag
REGISTRY=ghcr.io/<owner> scripts/release.sh v0.9.0 --push   # only when you mean to publish
git push origin v0.9.0             # by hand
```

## Deploy and roll back (#39, #41, human)

On the server, with the repository checked out and `.env` filled in:

```bash
scripts/deploy.sh v0.9.0           # backs up prod, starts the version, waits for health, probes it
scripts/deploy.sh v0.8.2           # roll back: the same command with the previous version
```

`.deployed-version` holds the running version. A roll back does not undo a schema change:
restore the backup the deploy took (it is the newest `backups/prod-*`) if the new version
changed tables.

HTTPS (#40): set `CITEHOP_DOMAIN=search.example.org`, point its DNS A/AAAA record at the
server, open ports 80 and 443 (map `CITEHOP_HTTP_PORT=80`, `CITEHOP_HTTPS_PORT=443`). Caddy
gets and renews the certificate itself.

## Uptime (#42)

```bash
scripts/uptime_check.sh https://search.example.org   # UP or DOWN (api, web or db), exit code 0/1
```

Run it every minute from an external monitor or cron, and alert after two failures in a row.
`/api/v1/health` returning 200 means the API process is up; the probe also reads one paper, so
it fails when MariaDB is down.

## Incidents

| Symptom | Look at | Fix |
|---|---|---|
| HTTP 504 `query_timeout` | `docker compose ... logs api` (JSON lines) | a slow query hit `API_STATEMENT_SECONDS`; check EXPLAIN, raise only with a reason |
| HTTP 503 `mariadb_unavailable` | `make prod-health` | restart db; if data is damaged, restore the newest backup |
| Meaning search fails, keyword works | api logs: `embedder_unavailable` | the model files are missing from the image: rebuild it |
| Disk full | `docker system df`, `backups/` | move old backups off the host |

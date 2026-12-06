"""Card #12.7: authors, venues and missing years from Semantic Scholar.

    python -m citehop.enrich_s2 [--batch 500] [--pause 1.5]

Uses the Graph API batch endpoint (500 ids per call). S2_API_KEY in .env is sent when set;
without it the shared keyless rate limit applies, so the script pauses between calls and backs
off on 429 and 5xx (D-18). Every response is cached as data/raw/s2/batch_<first id>.json, so a
rerun only fetches what is missing and loading needs no network.

Safe to rerun: authors and venues are upserted, paper_authors uses INSERT IGNORE, and
papers.year is only filled where it is NULL (the S2ORC year from M3 wins).
"""

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = ("https://api.semanticscholar.org/graph/v1/paper/batch"
       "?fields=corpusId,year,venue,publicationVenue,authors")
CACHE = Path(__file__).resolve().parents[1] / "data" / "raw" / "s2"
MAX_AUTHORS = 127                     # paper_authors.position is a signed TINYINT
NAME_LEN, VENUE_LEN = 300, 200        # authors.name and venues.name column widths

AUTHOR_SQL = ("INSERT INTO authors (author_id, name) VALUES (?, ?) "
              "ON DUPLICATE KEY UPDATE name = VALUES(name)")
VENUE_SQL = "INSERT IGNORE INTO venues (name) VALUES (?)"
PAPER_AUTHOR_SQL = ("INSERT IGNORE INTO paper_authors (corpusid, author_id, position) "
                    "VALUES (?, ?, ?)")
PAPER_VENUE_SQL = ("UPDATE papers p JOIN venues v ON v.name = ? SET p.venue_id = v.venue_id "
                   "WHERE p.corpusid = ?")
PAPER_YEAR_SQL = "UPDATE papers SET year = ? WHERE corpusid = ? AND year IS NULL"


def fetch(ids, key=None, attempts=8, pause=1.5, opener=urllib.request.urlopen):
    """POST one batch; retry 429 and 5xx with exponential backoff. Returns the JSON list."""
    body = json.dumps({"ids": [f"CorpusId:{i}" for i in ids]}).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "citehop-research/0.1"}
    if key:
        headers["x-api-key"] = key
    for attempt in range(attempts):
        request = urllib.request.Request(URL, data=body, headers=headers)
        try:
            with opener(request, timeout=120) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            if error.code != 429 and error.code < 500:
                raise
            time.sleep(pause * 2 ** attempt)
    raise RuntimeError(f"Semantic Scholar kept refusing batch starting at {ids[0]}")


def venue_name(record):
    venue = (record.get("publicationVenue") or {}).get("name") or record.get("venue") or ""
    return venue.strip()[:VENUE_LEN] or None


def prepare(records, wanted):
    """(authors, venues, paper_authors, paper_venue, paper_year, report) from S2 records.

    Records for ids outside `wanted` and null records (S2 does not know the id) are skipped.
    Authors without an authorId are skipped and counted; only the first MAX_AUTHORS are kept.
    """
    authors, venues, pairs, paper_venue, paper_year = {}, set(), [], [], []
    report = {"s2_found": 0, "s2_missing": 0, "with_authors": 0, "authors_no_id": 0,
              "authors_cut": 0, "with_venue": 0, "with_year": 0}
    seen = set()
    for record in records:
        if record is None:
            report["s2_missing"] += 1
            continue
        cid = record.get("corpusId")
        if cid not in wanted or cid in seen:
            continue
        seen.add(cid)
        report["s2_found"] += 1
        people = record.get("authors") or []
        report["authors_cut"] += max(0, len(people) - MAX_AUTHORS)
        position = 0
        for person in people[:MAX_AUTHORS]:
            if not (person.get("authorId") or "").isdigit():
                report["authors_no_id"] += 1
                continue
            author_id = int(person["authorId"])
            authors[author_id] = (person.get("name") or "").strip()[:NAME_LEN]
            position += 1
            pairs.append((cid, author_id, position))
        report["with_authors"] += position > 0
        if venue := venue_name(record):
            venues.add(venue)
            paper_venue.append((venue, cid))
            report["with_venue"] += 1
        if record.get("year"):
            paper_year.append((int(record["year"]), cid))
            report["with_year"] += 1
    report["s2_missing"] += len(wanted) - len(seen) - report["s2_missing"]
    report["authors"], report["venues"] = len(authors), len(venues)
    return (sorted(authors.items()), sorted(venues), pairs, paper_venue, paper_year, report)


def download(ids, batch=500, pause=1.5, key=None, cache=CACHE, log=print):
    cache.mkdir(parents=True, exist_ok=True)
    records = []
    for start in range(0, len(ids), batch):
        chunk = ids[start:start + batch]
        path = cache / f"batch_{chunk[0]}.json"
        if path.exists():
            records.extend(json.loads(path.read_text()))
            continue
        result = fetch(chunk, key=key, pause=pause)
        if len(result) != len(chunk):
            raise RuntimeError(f"batch at {chunk[0]}: sent {len(chunk)}, got {len(result)}")
        path.write_text(json.dumps(result))
        records.extend(result)
        log(f"fetched {start + len(chunk)} / {len(ids)}")
        time.sleep(pause)
    return records


def write(connection, authors, venues, pairs, paper_venue, paper_year, batch=5000):
    cursor = connection.cursor()
    for rows, sql in ((authors, AUTHOR_SQL), ([(v,) for v in venues], VENUE_SQL),
                      (pairs, PAPER_AUTHOR_SQL), (paper_venue, PAPER_VENUE_SQL),
                      (paper_year, PAPER_YEAR_SQL)):
        for start in range(0, len(rows), batch):
            cursor.executemany(sql, rows[start:start + batch])
        connection.commit()
    cursor.execute("SELECT COUNT(*), COUNT(venue_id), COUNT(year) FROM papers")
    n_papers, n_venue, n_year = cursor.fetchone()
    cursor.execute("SELECT COUNT(DISTINCT corpusid), COUNT(*) FROM paper_authors")
    n_with_authors, n_links = cursor.fetchone()
    cursor.execute("SELECT COUNT(*) FROM authors")
    n_authors = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM venues")
    n_venues = cursor.fetchone()[0]
    cursor.close()
    return {"db_papers": n_papers, "db_papers_with_authors": n_with_authors,
            "db_paper_authors": n_links, "db_authors": n_authors, "db_venues": n_venues,
            "db_papers_with_venue": n_venue, "db_papers_with_year": n_year}


def main(batch, pause):
    from citehop.db import connect

    began = time.perf_counter()
    with connect(timeout=600) as connection:
        cursor = connection.cursor()
        cursor.execute("SELECT corpusid FROM papers ORDER BY corpusid")
        ids = [row[0] for row in cursor.fetchall()]
        cursor.close()
        records = download(ids, batch=batch, pause=pause, key=os.environ.get("S2_API_KEY"))
        *rows, report = prepare(records, set(ids))
        report.update(write(connection, *rows))
    report["seconds"] = round(time.perf_counter() - began, 1)
    for key, value in report.items():
        print(f"{key}: {value}")
    print("OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--batch", type=int, default=500)
    parser.add_argument("--pause", type=float, default=1.5)
    args = parser.parse_args()
    main(args.batch, args.pause)

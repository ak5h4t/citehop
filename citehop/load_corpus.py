"""Card #10: load LitSearch papers and in-corpus citations, then fill n_cited_by.

    python -m citehop.load_corpus

Reads the cached parquet from `make inspect`. Safe to rerun: papers are upserted, citations
use INSERT IGNORE, and n_cited_by is recomputed from the citations table. Field names and the
cleaning rules are in data/NOTES.md.
"""

import time

from citehop import litsearch

PAPER_SQL = ("INSERT INTO papers (corpusid, title, abstract, year) VALUES (?, ?, ?, ?) "
             "ON DUPLICATE KEY UPDATE title = VALUES(title), abstract = VALUES(abstract), "
             "year = VALUES(year)")
CITATION_SQL = "INSERT IGNORE INTO citations (citing_id, cited_id) VALUES (?, ?)"
CITED_BY_SQL = ("UPDATE papers p LEFT JOIN (SELECT cited_id, COUNT(*) AS n FROM citations "
                "GROUP BY cited_id) c ON c.cited_id = p.corpusid "
                "SET p.n_cited_by = COALESCE(c.n, 0)")
EXPECTED_PAPERS = 64183


def prepare(records, years):
    """(paper rows, citation pairs, report) from corpus_clean records.

    Empty abstracts become NULL. Titles stay as given ('' when empty, since title is NOT NULL).
    Self-citations and citations to ids outside the corpus are dropped and counted.
    """
    ids = [record[litsearch.CORPUS_ID] for record in records]
    if len(set(ids)) != len(ids):
        raise ValueError("corpus_clean has duplicate corpusid values")
    known = set(ids)
    papers, pairs = [], set()
    report = {"papers": len(ids), "self_citations": 0, "outside_citations": 0,
              "empty_title": 0, "empty_abstract": 0, "no_year": 0}
    for record in records:
        cid = record[litsearch.CORPUS_ID]
        title = (record[litsearch.CORPUS_TITLE] or "").strip()
        abstract = (record[litsearch.CORPUS_ABSTRACT] or "").strip() or None
        year = years.get(cid)
        report["empty_title"] += not title
        report["empty_abstract"] += abstract is None
        report["no_year"] += year is None
        papers.append((cid, title, abstract, year))
        for cited in record[litsearch.CORPUS_CITATIONS] or []:
            if cited == cid:
                report["self_citations"] += 1
            elif cited not in known:
                report["outside_citations"] += 1
            else:
                pairs.add((cid, cited))
    report["citations"] = len(pairs)
    return papers, sorted(pairs), report


def write(connection, papers, pairs, batch=2000):
    cursor = connection.cursor()
    for start in range(0, len(papers), batch):
        cursor.executemany(PAPER_SQL, papers[start:start + batch])
    connection.commit()
    for start in range(0, len(pairs), batch * 5):
        cursor.executemany(CITATION_SQL, pairs[start:start + batch * 5])
    connection.commit()
    cursor.execute(CITED_BY_SQL)
    connection.commit()
    cursor.execute("SELECT COUNT(*), SUM(n_cited_by) FROM papers")
    n_papers, n_cited = cursor.fetchone()
    cursor.execute("SELECT COUNT(*) FROM citations")
    n_citations = cursor.fetchone()[0]
    cursor.close()
    return {"db_papers": n_papers, "db_citations": n_citations, "sum_n_cited_by": int(n_cited)}


def main():
    from citehop.db import connect

    began = time.perf_counter()
    columns = [litsearch.CORPUS_ID, litsearch.CORPUS_TITLE, litsearch.CORPUS_ABSTRACT,
               litsearch.CORPUS_CITATIONS]
    records = litsearch.read_table("corpus_clean", columns=columns).to_pylist()
    papers, pairs, report = prepare(records, litsearch.years())
    if report["papers"] != EXPECTED_PAPERS:
        raise SystemExit(f"expected {EXPECTED_PAPERS} papers, got {report['papers']}")
    with connect(timeout=600) as connection:
        report.update(write(connection, papers, pairs))
    report["seconds"] = round(time.perf_counter() - began, 1)
    for key, value in report.items():
        print(f"{key}: {value}")
    if report["db_papers"] != EXPECTED_PAPERS or report["db_citations"] != report["citations"]:
        raise SystemExit("row counts in the database do not match the source")
    print("OK")


if __name__ == "__main__":
    main()

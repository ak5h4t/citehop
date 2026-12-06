"""Build the BM25 postings (citehop/bm25.py) from the papers table.

    python -m citehop.load_bm25

Writes into bm25_postings_next, then swaps it in with one RENAME TABLE, so search never sees
a half-built index. A named lock keeps two builds on one database from sharing the staging
table; the second one stops. Safe to rerun: a rebuild gives the same rows.
"""

import time

from citehop import bm25, db

INSERT_SQL = "INSERT INTO bm25_postings_next (term, corpusid, w) VALUES (?, ?, ?)"
LOCK_NAME = "citehop_bm25_build"
META_SQL = ("REPLACE INTO bm25_meta (id, n_docs, n_terms, avg_len, k1, b) "
            "VALUES (1, ?, ?, ?, ?, ?)")


class BuildRunning(RuntimeError):
    pass


def build(connection, batch=20000, log=print):
    cursor = connection.cursor()
    cursor.execute("SELECT GET_LOCK(?, 0)", (LOCK_NAME,))
    if cursor.fetchone()[0] != 1:
        raise BuildRunning("another BM25 build is running on this database")
    try:
        return _build(connection, cursor, batch, log)
    finally:
        cursor.execute("SELECT RELEASE_LOCK(?)", (LOCK_NAME,))
        cursor.fetchall()
        cursor.close()


def _build(connection, cursor, batch, log):
    started = time.perf_counter()
    cursor.execute("SELECT corpusid, title, abstract FROM papers")
    rows, stats = bm25.postings(cursor.fetchall())
    log(f"{stats['n_docs']} papers, {stats['n_terms']} terms, {len(rows)} postings")
    cursor.execute("DROP TABLE IF EXISTS bm25_postings_next")
    cursor.execute("CREATE TABLE bm25_postings_next LIKE bm25_postings")
    for start in range(0, len(rows), batch):
        cursor.executemany(INSERT_SQL, rows[start:start + batch])
        connection.commit()
    cursor.execute("DROP TABLE IF EXISTS bm25_postings_old")
    cursor.execute("RENAME TABLE bm25_postings TO bm25_postings_old, "
                   "bm25_postings_next TO bm25_postings")
    cursor.execute("DROP TABLE bm25_postings_old")
    cursor.execute(META_SQL, (stats["n_docs"], stats["n_terms"], stats["avg_len"],
                              bm25.K1, bm25.B))
    cursor.execute("ANALYZE TABLE bm25_postings")
    cursor.fetchall()
    connection.commit()
    log(f"bm25_postings rebuilt in {time.perf_counter() - started:.0f} s")
    return {**stats, "postings": len(rows)}


def main():
    with db.connect() as connection:
        build(connection)


if __name__ == "__main__":
    main()

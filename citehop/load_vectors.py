"""Card #15: bulk load paper vectors into emb_bge_base, then add the cosine HNSW index.

    python -m citehop.load_vectors [--dir data/vectors/bge_base]

Steps, in this order (rules 9 to 11):
1. Verify the .npy pair against SHA256SUMS, shapes, dtypes and finiteness.
2. Check that the id set equals the papers table exactly.
3. Insert each vector as <f4 bytes after a length check.
4. ALTER TABLE ... ADD VECTOR INDEX vx_emb (emb) M=16 DISTANCE=cosine, last.

Safe to rerun: when the table already holds every id and vx_emb exists, nothing is rewritten.
"""

import argparse
import time
from pathlib import Path

from citehop.embed import DIMENSIONS
from citehop.embed_papers import OUT_DIR, verify

INDEX_NAME = "vx_emb"
INDEX_M = 16  # starting point; the M5 sweep (card #21) may change it
INSERT_SQL = ("INSERT INTO emb_bge_base (corpusid, emb) VALUES (?, ?) "
              "ON DUPLICATE KEY UPDATE emb = VALUES(emb)")
INDEX_SQL = (f"ALTER TABLE emb_bge_base ADD VECTOR INDEX {INDEX_NAME} (emb) "
             f"M={INDEX_M} DISTANCE=cosine")
HAS_INDEX_SQL = ("SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = "
                 "DATABASE() AND TABLE_NAME = 'emb_bge_base' AND INDEX_NAME = ?")


def to_bytes(vector):
    """float32 little-endian bytes for MariaDB VECTOR. Raises on the wrong length (rule 10)."""
    import numpy as np

    array = np.asarray(vector, dtype="<f4")
    if array.shape != (DIMENSIONS,):
        raise ValueError(f"expected {DIMENSIONS} values, got shape {array.shape}")
    if not np.isfinite(array).all():
        raise ValueError("vector is not finite")
    return array.tobytes()


def has_index(cursor):
    cursor.execute(HAS_INDEX_SQL, (INDEX_NAME,))
    return cursor.fetchone()[0] > 0


def load(connection, ids, vectors, batch=1000, log=print):
    cursor = connection.cursor()
    cursor.execute("SELECT corpusid FROM papers")
    papers = {row[0] for row in cursor.fetchall()}
    given = set(ids.tolist())
    if given != papers:
        raise ValueError(f"id mismatch: {len(given - papers)} not in papers, "
                         f"{len(papers - given)} papers without a vector")
    cursor.execute("SELECT COUNT(*) FROM emb_bge_base")
    stored = cursor.fetchone()[0]
    indexed = has_index(cursor)
    report = {"vectors": len(ids), "rows_before": stored, "index_before": indexed}
    if indexed and stored == len(ids):
        log("emb_bge_base is complete and indexed; nothing to do")
        cursor.execute("ANALYZE TABLE emb_bge_base")  # repairs statistics after a crash
        cursor.fetchall()
        report.update(rows_after=stored, index_seconds=0.0, insert_seconds=0.0)
        return report
    if indexed:
        raise RuntimeError(f"{INDEX_NAME} exists but the table is incomplete; drop the index "
                           "by hand before a bulk reload (rule 9)")
    began = time.perf_counter()
    rows = [(int(cid), to_bytes(vec)) for cid, vec in zip(ids, vectors, strict=True)]
    for start in range(0, len(rows), batch):
        cursor.executemany(INSERT_SQL, rows[start:start + batch])
    connection.commit()
    report["insert_seconds"] = round(time.perf_counter() - began, 1)
    log(f"inserted {len(rows)} vectors in {report['insert_seconds']} s; building {INDEX_NAME}")
    began = time.perf_counter()
    cursor.execute(INDEX_SQL)
    connection.commit()
    report["index_seconds"] = round(time.perf_counter() - began, 1)
    cursor.execute("ANALYZE TABLE emb_bge_base")
    cursor.fetchall()
    cursor.execute("SELECT COUNT(*) FROM emb_bge_base")
    report["rows_after"] = cursor.fetchone()[0]
    cursor.close()
    return report


def main(directory: Path = OUT_DIR):
    from citehop.db import connect

    ids, vectors = verify(directory)
    with connect(timeout=3600) as connection:
        report = load(connection, ids, vectors)
    for key, value in report.items():
        print(f"{key}: {value}")
    if report["rows_after"] != len(ids):
        raise SystemExit("row count does not match the vector file")
    print("OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", type=Path, default=OUT_DIR)
    main(parser.parse_args().dir)

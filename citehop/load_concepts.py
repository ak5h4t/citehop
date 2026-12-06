"""Card #15.5: load quote-verified concepts, aliases and paper_concepts; then vx_concept.

    python -m citehop.load_concepts [--model NAME] [--device mps]

Reads the cached replies of citehop/extract_concepts.py (no model call), keeps only spans that
pass the quote check, and merges mentions that have the same kind and the same normalized name
(lower case, accents and surrounding punctuation removed, spaces collapsed). Merging by meaning
is never applied automatically: pairs of concepts whose name vectors have cosine >= 0.95 go to
results/litsearch/concept_merge_candidates.csv for a human to review (D-21). Names with Chinese
characters are left out of that file: the English model gives different ones the same vector
(docs/TRAPS.md).

Safe to rerun: concept ids are stable (an existing (kind, name) keeps its id, new ones get the
next id), rows are upserted or inserted with IGNORE, df is recomputed from paper_concepts, and
the vector index is only added when it is missing. Only new concepts are embedded.
"""

import argparse
import csv
import re
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from citehop import extract_concepts

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "results" / "litsearch" / "concept_merge_candidates.csv"
MERGE_COSINE, MAX_CANDIDATES = 0.95, 5000
INDEX_NAME = "vx_concept"
INDEX_SQL = "ALTER TABLE concepts ADD VECTOR INDEX vx_concept (emb) M=16 DISTANCE=cosine"
HAS_INDEX_SQL = ("SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = "
                 "DATABASE() AND TABLE_NAME = 'concepts' AND INDEX_NAME = ?")
CONCEPT_SQL = "INSERT IGNORE INTO concepts (concept_id, name, kind, df, emb) VALUES (?, ?, ?, 0, ?)"
ALIAS_SQL = "INSERT IGNORE INTO concept_aliases (alias, concept_id) VALUES (?, ?)"
LINK_SQL = ("INSERT IGNORE INTO paper_concepts (corpusid, concept_id, relation, evidence) "
            "VALUES (?, ?, ?, ?)")
DF_SQL = ("UPDATE concepts c LEFT JOIN (SELECT concept_id, COUNT(DISTINCT corpusid) AS n "
          "FROM paper_concepts GROUP BY concept_id) d ON d.concept_id = c.concept_id "
          "SET c.df = COALESCE(d.n, 0)")
EDGE = re.compile(r"^[\W_]+|[\W_]+$")


def normalize(name):
    text = unicodedata.normalize("NFKD", name)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return EDGE.sub("", extract_concepts.squash(text).lower())


def build(replies, abstracts):
    """Concepts, aliases and links from cached replies.

    Returns (concepts, links, report). concepts maps (kind, key) to
    {"name": most common surface form, "papers": set, "forms": Counter}; links is a list of
    (corpusid, (kind, key), relation, evidence) with one row per paper and concept.
    """
    concepts = defaultdict(lambda: {"papers": set(), "forms": Counter()})
    links, report = [], {"papers": 0, "papers_with_concepts": 0, "mentions": 0}
    for cid in sorted(replies):
        if cid not in abstracts:
            continue
        report["papers"] += 1
        kept, _ = extract_concepts.parse(replies[cid]["reply"], abstracts[cid])
        added = set()
        for kind, span in kept:
            key = normalize(span)
            if not key or (kind, key) in added:
                continue
            added.add((kind, key))
            entry = concepts[(kind, key)]
            entry["papers"].add(cid)
            entry["forms"][span] += 1
            links.append((cid, (kind, key), extract_concepts.RELATION[kind], span))
            report["mentions"] += 1
        report["papers_with_concepts"] += bool(added)
    for entry in concepts.values():
        entry["name"] = min(entry["forms"].items(), key=lambda kv: (-kv[1], kv[0]))[0]
    report["concepts"] = len(concepts)
    return dict(concepts), links, report


def assign_ids(concepts, existing):
    """Stable ids: (kind, key) already in the database keeps its id; new ones count up."""
    ids, next_id = {}, max(existing.values(), default=0) + 1
    for kind_key in sorted(concepts):
        if kind_key in existing:
            ids[kind_key] = existing[kind_key]
        else:
            ids[kind_key] = next_id
            next_id += 1
    return ids


def aliases(concepts, ids):
    """alias -> concept_id. An alias claimed by two kinds goes to the concept in more papers."""
    best = {}
    for (kind, key), entry in concepts.items():
        for form in {key, *(normalize(f) for f in entry["forms"])}:
            rank = (len(entry["papers"]), kind)
            if form and (form not in best or rank > best[form][0]):
                best[form] = (rank, ids[(kind, key)])
    return {alias: concept_id for alias, (_, concept_id) in best.items()}


def has_cjk(name):
    """True if the name has a Chinese (CJK) character. bge-base-en gives such names one vector."""
    return any(unicodedata.name(ch, "").startswith("CJK") for ch in name)


def merge_candidates(rows, vectors, threshold=MERGE_COSINE, limit=MAX_CANDIDATES, block=1024):
    """Same-kind pairs with name cosine >= threshold, best first. rows: [(id, kind, name)].

    Names with Chinese characters are skipped: their vectors collide (docs/TRAPS.md).
    """
    import numpy as np

    pairs = []
    by_kind = defaultdict(list)
    for i, (_, kind, name) in enumerate(rows):
        if not has_cjk(name):
            by_kind[kind].append(i)
    for index in by_kind.values():
        mat = vectors[index]
        for start in range(0, len(index), block):
            sims = mat[start:start + block] @ mat.T
            for a, b in zip(*np.nonzero(sims >= threshold), strict=True):
                i, j = start + a, b
                if i < j:
                    pairs.append((float(sims[a, b]), rows[index[i]], rows[index[j]]))
    pairs.sort(key=lambda p: (-p[0], p[1][0], p[2][0]))
    return pairs[:limit]


def write_candidates(pairs, path=CANDIDATES):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as handle:
        out = csv.writer(handle)
        out.writerow(["cosine", "kind", "id_a", "name_a", "id_b", "name_b", "decision"])
        for cos, (id_a, kind, name_a), (id_b, _, name_b) in pairs:
            out.writerow([f"{cos:.4f}", kind, id_a, name_a, id_b, name_b, ""])


def main(model, device):
    import numpy as np

    from citehop.db import connect
    from citehop.embed import Embedder
    from citehop.load_vectors import to_bytes

    began = time.perf_counter()
    replies = extract_concepts.load_cache(extract_concepts.model_dir(model) / "replies.jsonl")
    with connect(timeout=3600) as connection:
        cur = connection.cursor()
        cur.execute("SELECT corpusid, abstract FROM papers WHERE abstract IS NOT NULL")
        abstracts = dict(cur.fetchall())
        concepts, links, report = build(replies, abstracts)
        cur.execute("SELECT concept_id, kind, name FROM concepts")
        existing = {(kind, normalize(name)): cid for cid, kind, name in cur.fetchall()}
        ids = assign_ids(concepts, existing)
        new = [kk for kk in sorted(concepts) if kk not in existing]
        embedder = Embedder(device=device)
        for start in range(0, len(new), 256):
            chunk = new[start:start + 256]
            vectors = embedder.embed([concepts[kk]["name"] for kk in chunk])
            cur.executemany(CONCEPT_SQL, [(ids[kk], concepts[kk]["name"], kk[0], to_bytes(v))
                                          for kk, v in zip(chunk, vectors, strict=True)])
        connection.commit()
        alias_rows = sorted(aliases(concepts, ids).items())
        for start in range(0, len(alias_rows), 5000):
            cur.executemany(ALIAS_SQL, alias_rows[start:start + 5000])
        link_rows = [(cid, ids[kk], rel, ev) for cid, kk, rel, ev in links]
        for start in range(0, len(link_rows), 5000):
            cur.executemany(LINK_SQL, link_rows[start:start + 5000])
        connection.commit()
        cur.execute(DF_SQL)
        connection.commit()
        cur.execute(HAS_INDEX_SQL, (INDEX_NAME,))
        if not cur.fetchone()[0]:
            cur.execute(INDEX_SQL)
        cur.execute("ANALYZE TABLE concepts, paper_concepts")
        cur.fetchall()
        cur.execute("SELECT concept_id, kind, name, emb FROM concepts ORDER BY concept_id")
        rows, blobs = [], []
        for cid, kind, name, emb in cur.fetchall():
            rows.append((cid, kind, name))
            blobs.append(np.frombuffer(emb, dtype="<f4"))
        write_candidates(merge_candidates(rows, np.vstack(blobs)))
        cur.execute("SELECT COUNT(*), SUM(df >= 2) FROM concepts")
        report["db_concepts"], report["db_concepts_df2"] = cur.fetchone()
        cur.execute("SELECT COUNT(*), COUNT(DISTINCT corpusid) FROM paper_concepts")
        report["db_paper_concepts"], report["db_papers_with_concepts"] = cur.fetchone()
        cur.execute("SELECT COUNT(*) FROM concept_aliases")
        report["db_aliases"] = cur.fetchone()[0]
        cur.execute("SELECT kind, COUNT(*) FROM concepts GROUP BY kind ORDER BY kind")
        report["by_kind"] = dict(cur.fetchall())
        cur.close()
    report["new_concepts"] = len(new)
    report["seconds"] = round(time.perf_counter() - began, 1)
    for key, value in report.items():
        print(f"{key}: {value}")
    print(f"merge candidates: {CANDIDATES.relative_to(ROOT)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default=extract_concepts.DEFAULT_MODEL)
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()
    main(args.model, args.device)

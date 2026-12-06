"""Paper detail, paper list and the knowledge-graph view (cards #28.5, #32).

Everything here reads the LitSearch tables through SQL files in sql/graph/. Ids are bound as
JSON arrays (JSON_TABLE), never formatted into SQL. The graph walk is bounded three ways: at
most 2 hops, at most `per_node` edges per node, and at most `max_nodes` nodes in total; the
response says when a cap cut it short. Paths use a breadth-first search over the same one-hop
query with a depth limit of MAX_PATH_DEPTH.
"""

import json
import re
from functools import cache
from pathlib import Path

SQL_DIR = Path(__file__).resolve().parents[1] / "sql" / "graph"
KINDS = ("paper", "author", "concept", "venue")
NODE = re.compile(r"^(paper|author|concept|venue):([1-9][0-9]{0,18})$")
MAX_HOPS, MAX_NODES, MAX_PER_NODE, MAX_PATH_DEPTH = 2, 200, 50, 4
PATH_FRONTIER = 400  # nodes expanded per BFS level when looking for a path
MAX_PAGE_SIZE = 100


@cache
def load_sql(name):
    text = (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("--"))


def sql_text(name):
    """The file as written, comments included, for the read-only SQL panel."""
    return (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8").strip()


def parse_node(node):
    match = NODE.match(node) if isinstance(node, str) else None
    if not match:
        raise ValueError("node must look like paper:<id>, author:<id>, concept:<id> or venue:<id>")
    return match.group(1), int(match.group(2))


def by_kind(nodes):
    groups = {kind: [] for kind in KINDS}
    for node in nodes:
        kind, ident = parse_node(node)
        groups[kind].append(ident)
    return {f"{kind}s": json.dumps(sorted(set(ids))) for kind, ids in groups.items()}


def neighbors(connection, nodes, per_node=MAX_PER_NODE, cap=5000):
    """[(a, b, rel)] for every node in `nodes`, the strongest per_node edges each."""
    if not nodes:
        return []
    cursor = connection.cursor()
    cursor.execute(load_sql("neighbors"), {**by_kind(nodes), "per_node": int(per_node),
                                           "cap": int(cap)})
    rows = [tuple(row) for row in cursor.fetchall()]
    cursor.close()
    return rows


def labels(connection, nodes):
    """{node: {"kind", "label", "detail", "weight"}} for the nodes that exist."""
    if not nodes:
        return {}
    cursor = connection.cursor()
    cursor.execute(load_sql("labels"), by_kind(nodes))
    out = {}
    for kind, ident, label, detail, weight in cursor.fetchall():
        out[f"{kind}:{ident}"] = {"kind": kind, "label": label or "(untitled)",
                                  "detail": None if detail is None else str(detail),
                                  "weight": weight}
    cursor.close()
    return out


def subgraph(connection, center, hops=1, max_nodes=60, per_node=12):
    """Nodes and edges within `hops` of `center`, capped. Raises LookupError if unknown."""
    if type(hops) is not int or not 1 <= hops <= MAX_HOPS:
        raise ValueError(f"hops must be 1 to {MAX_HOPS}")
    if type(max_nodes) is not int or not 2 <= max_nodes <= MAX_NODES:
        raise ValueError(f"max_nodes must be 2 to {MAX_NODES}")
    if type(per_node) is not int or not 1 <= per_node <= MAX_PER_NODE:
        raise ValueError(f"per_node must be 1 to {MAX_PER_NODE}")
    parse_node(center)
    if center not in labels(connection, [center]):
        raise LookupError(center)
    depth, edges, truncated = {center: 0}, {}, False
    frontier = [center]
    for hop in range(1, hops + 1):
        nxt = []
        for a, b, rel in neighbors(connection, frontier, per_node):
            if b not in depth:
                if len(depth) >= max_nodes:
                    truncated = True
                    continue
                depth[b] = hop
                nxt.append(b)
            key = tuple(sorted((a, b))) + (rel if a < b else inverse(rel),)
            edges.setdefault(key, (a, b, rel))
        frontier = nxt
    info = labels(connection, list(depth))
    nodes = [{"id": n, **info.get(n, {"kind": n.split(":")[0], "label": n, "detail": None,
                                       "weight": None}), "depth": d}
             for n, d in sorted(depth.items(), key=lambda kv: (kv[1], kv[0]))]
    links = [{"source": a, "target": b, "rel": rel} for a, b, rel in edges.values()
             if a in depth and b in depth]
    return {"center": center, "hops": hops, "nodes": nodes, "edges": links,
            "truncated": truncated, "sql": sql_text("neighbors")}


INVERSE = {"cites": "cited_by", "cited_by": "cites", "wrote": "written_by",
           "written_by": "wrote"}


def inverse(rel):
    return INVERSE.get(rel, rel)


def path(connection, source, target, max_depth=MAX_PATH_DEPTH):
    """Shortest path source -> target over kg_links edges, or None within max_depth hops."""
    parse_node(source)
    parse_node(target)
    if type(max_depth) is not int or not 1 <= max_depth <= MAX_PATH_DEPTH:
        raise ValueError(f"max_depth must be 1 to {MAX_PATH_DEPTH}")
    known = labels(connection, [source, target])
    for node in (source, target):
        if node not in known:
            raise LookupError(node)
    parent = {source: None}
    frontier = [source]
    for _ in range(max_depth):
        if target in parent or not frontier:
            break
        nxt = []
        for a, b, rel in neighbors(connection, frontier[:PATH_FRONTIER], MAX_PER_NODE):
            if b not in parent:
                parent[b] = (a, rel)
                nxt.append(b)
        frontier = nxt
    if target not in parent:
        return None
    steps, node = [], target
    while parent[node] is not None:
        prev, rel = parent[node]
        steps.append({"source": prev, "target": node, "rel": rel})
        node = prev
    steps.reverse()
    ids = [source] + [s["target"] for s in steps]
    info = labels(connection, ids)
    return {"nodes": [{"id": n, **info[n]} for n in ids], "edges": steps}


def paper_detail(connection, corpusid, limit=10):
    """One paper with venue, authors, concepts (with quotes), top references and citers."""
    cursor = connection.cursor()
    cursor.execute(load_sql("paper"), {"id": int(corpusid)})
    row = cursor.fetchone()
    if row is None:
        cursor.close()
        return None
    cid, title, abstract, year, n_cited_by, venue, n_references = row
    cursor.execute("SELECT a.author_id, a.name FROM paper_authors pa "
                   "JOIN authors a ON a.author_id = pa.author_id "
                   "WHERE pa.corpusid = ? ORDER BY pa.position", (cid,))
    authors = [{"id": a, "name": n} for a, n in cursor.fetchall()]
    cursor.execute("SELECT c.concept_id, c.name, c.kind, pc.relation, pc.evidence, c.df "
                   "FROM paper_concepts pc JOIN concepts c ON c.concept_id = pc.concept_id "
                   "WHERE pc.corpusid = ? ORDER BY c.kind, c.name", (cid,))
    concepts = [{"id": i, "name": n, "kind": k, "relation": r, "evidence": e, "df": d}
                for i, n, k, r, e, d in cursor.fetchall()]
    lists = {}
    for name, sql in (
        ("references", "SELECT p.corpusid, p.title, p.year, p.n_cited_by FROM citations c "
                       "JOIN papers p ON p.corpusid = c.cited_id WHERE c.citing_id = ? "
                       "ORDER BY p.n_cited_by DESC, p.corpusid LIMIT ?"),
        ("cited_by", "SELECT p.corpusid, p.title, p.year, p.n_cited_by FROM citations c "
                     "JOIN papers p ON p.corpusid = c.citing_id WHERE c.cited_id = ? "
                     "ORDER BY p.n_cited_by DESC, p.corpusid LIMIT ?"),
    ):
        cursor.execute(sql, (cid, int(limit)))
        lists[name] = [{"corpusid": i, "title": t or "(untitled)", "year": y, "n_cited_by": n}
                       for i, t, y, n in cursor.fetchall()]
    cursor.close()
    return {"corpusid": cid, "title": title or "(untitled)", "abstract": abstract, "year": year,
            "venue": venue, "n_cited_by": n_cited_by, "n_references": n_references,
            "authors": authors, "concepts": concepts, **lists,
            "source_url": f"https://api.semanticscholar.org/CorpusID:{cid}"}


def list_papers(connection, title=None, page=1, page_size=20):
    """Papers by most cited, optionally filtered by a title substring."""
    if type(page) is not int or page < 1:
        raise ValueError("page must be a positive integer")
    if type(page_size) is not int or not 1 <= page_size <= MAX_PAGE_SIZE:
        raise ValueError(f"page_size must be 1 to {MAX_PAGE_SIZE}")
    pattern = None
    if title:
        escaped = title.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
    cursor = connection.cursor()
    cursor.execute("SELECT COUNT(*) FROM papers WHERE (? IS NULL OR title LIKE ?)",
                   (pattern, pattern))
    total = cursor.fetchone()[0]
    cursor.execute("SELECT corpusid, title, year, n_cited_by, LEFT(abstract, 300) FROM papers "
                   "WHERE (? IS NULL OR title LIKE ?) "
                   "ORDER BY n_cited_by DESC, corpusid LIMIT ? OFFSET ?",
                   (pattern, pattern, page_size, (page - 1) * page_size))
    items = [{"corpusid": i, "title": t or "(untitled)", "year": y, "n_cited_by": n,
              "snippet": s} for i, t, y, n, s in cursor.fetchall()]
    cursor.close()
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def citation_paths(connection, seeds, targets):
    """{target: path} linking each target to another seed in one or two citation hops.

    A path is a list of steps {"source", "target", "rel"} read as "source <rel> target", from the
    seed. Targets with no such link are left out. The shortest link wins, then the lowest ids.
    """
    seeds, targets = sorted(set(seeds)), sorted(set(targets))
    if not seeds or not targets:
        return {}
    cursor = connection.cursor()
    cursor.execute(load_sql("citation_path"), {"seeds": json.dumps(seeds),
                                               "targets": json.dumps(targets)})
    out = {}
    for target, seed, mid, rel1, rel2, _hops in cursor.fetchall():
        if target in out:
            continue
        if mid is None:
            out[target] = [{"source": seed, "target": target, "rel": rel1}]
        else:
            out[target] = [{"source": seed, "target": mid, "rel": rel1},
                           {"source": mid, "target": target, "rel": rel2}]
    cursor.close()
    return out


def answer_sources(connection, corpusids):
    """Search-hit-shaped rows for rag.answer: the abstract (or title) of each paper, in order.

    Returns (rows, missing). The chunk_id of a paper is "paper:<corpusid>".
    """
    ids = list(dict.fromkeys(int(i) for i in corpusids))
    cursor = connection.cursor()
    cursor.execute("SELECT p.corpusid, p.title, p.abstract "
                   "FROM JSON_TABLE(?, '$[*]' COLUMNS (id BIGINT PATH '$')) j "
                   "JOIN papers p ON p.corpusid = j.id", (json.dumps(ids),))
    found = {cid: (title, abstract) for cid, title, abstract in cursor.fetchall()}
    cursor.close()
    rows = []
    for rank, cid in enumerate((i for i in ids if i in found), 1):
        title, abstract = found[cid]
        rows.append({"chunk_id": f"paper:{cid}", "article_id": cid, "title": title or "(untitled)",
                     "source_url": f"https://api.semanticscholar.org/CorpusID:{cid}",
                     "passage": abstract or title or "", "rank": rank})
    return rows, [i for i in ids if i not in found]


def sample_questions(connection, split, limit=8):
    """LitSearch questions of one split for the Search page examples, specific ones first.

    The API only ever passes split="dev" (rule 12: test questions are never shown).
    """
    if split not in ("dev", "test"):
        raise ValueError("split must be dev or test")
    cursor = connection.cursor()
    cursor.execute("SELECT query_id, text, kind FROM queries WHERE split = ? "
                   "ORDER BY kind = 'specific' DESC, query_id LIMIT ?", (split, int(limit)))
    rows = [{"id": i, "question": t, "kind": k} for i, t, k in cursor.fetchall()]
    cursor.close()
    return rows


STATS_SQL = """
SELECT (SELECT COUNT(*) FROM papers), (SELECT COUNT(abstract) FROM papers),
       (SELECT COUNT(*) FROM citations), (SELECT COUNT(*) FROM emb_bge_base),
       (SELECT COUNT(*) FROM authors), (SELECT COUNT(*) FROM venues),
       (SELECT COUNT(*) FROM concepts), (SELECT COUNT(*) FROM paper_concepts),
       (SELECT COUNT(*) FROM queries WHERE split = 'dev'),
       (SELECT COUNT(*) FROM queries WHERE split = 'test')
"""


def corpus_stats(connection, revision):
    """Live LitSearch counts for the Dashboard (GET /stats)."""
    cursor = connection.cursor()
    cursor.execute(STATS_SQL)
    names = ("papers", "papers_with_abstract", "citations", "vectors", "authors", "venues",
             "concepts", "paper_concepts", "dev_questions", "test_questions")
    row = dict(zip(names, (int(v or 0) for v in cursor.fetchone()), strict=True))
    cursor.close()
    return {"corpus_version": "litsearch:" + revision[:12], **row}

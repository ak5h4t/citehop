-- Reciprocal rank fusion of BM25 and meaning search, in SQL. Config N, and the pool for R.
-- Same as fused.sql (config C) with bm25.sql in place of MariaDB FULLTEXT.
-- Parameters: terms (JSON array), v, depth (rows per input list), rrf_k (60), k (rows returned).
WITH
kw_hits AS (
  SELECT corpusid, ROW_NUMBER() OVER (ORDER BY s DESC, corpusid) AS r
  FROM (SELECT p.corpusid, SUM(p.w) AS s
        FROM JSON_TABLE(%(terms)s, '$[*]' COLUMNS (term VARCHAR(48) PATH '$')) t
        JOIN bm25_postings p ON p.term = CONVERT(t.term USING ascii) COLLATE ascii_bin
        GROUP BY p.corpusid
        ORDER BY s DESC, p.corpusid
        LIMIT %(depth)s) t
),
vec_hits AS (
  SELECT corpusid, ROW_NUMBER() OVER (ORDER BY d, corpusid) AS r
  FROM (SELECT corpusid, VEC_DISTANCE_COSINE(emb, %(v)s) AS d
        FROM emb_bge_base
        ORDER BY d
        LIMIT %(depth)s) t
)
SELECT corpusid,
       SUM(1e0 / (%(rrf_k)s + r)) AS rrf,
       CONCAT_WS(',', IF(MAX(src = 'kw'), 'kw', NULL), IF(MAX(src = 'vec'), 'vec', NULL))
         AS found_via
FROM (SELECT corpusid, r, 'kw' AS src FROM kw_hits
      UNION ALL
      SELECT corpusid, r, 'vec' AS src FROM vec_hits) both_lists
GROUP BY corpusid
ORDER BY rrf DESC, corpusid
LIMIT %(k)s

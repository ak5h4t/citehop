-- Step 3, reciprocal rank fusion in SQL (card #18). Config C.
-- Each paper earns 1 / (rrf_k + rank) from every list it is in. Ties break on corpusid.
-- 1e0 makes the division DOUBLE; 1 / (60 + r) would be a DECIMAL rounded to 4 places.
-- Parameters: q, v, depth (rows per input list), rrf_k (60), k (rows returned).
WITH
kw_hits AS (
  SELECT corpusid, ROW_NUMBER() OVER (ORDER BY kw DESC, corpusid) AS r
  FROM (SELECT corpusid,
               MATCH(title, abstract) AGAINST (%(q)s IN NATURAL LANGUAGE MODE) AS kw
        FROM papers
        WHERE MATCH(title, abstract) AGAINST (%(q)s IN NATURAL LANGUAGE MODE)
        ORDER BY kw DESC, corpusid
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

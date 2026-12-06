-- How a search hit is linked to the seed hits by citations (card #28, Search page).
-- For every target, the direct links (one hop) and the links through one middle paper (two
-- hops), in either direction. Both hops are bounded by the shape of the query itself, so no
-- recursion is needed. Parameters: seeds, targets (JSON arrays of corpusids).
WITH s AS (SELECT id FROM JSON_TABLE(%(seeds)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j),
     t AS (SELECT id FROM JSON_TABLE(%(targets)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j)
SELECT t.id AS target, s.id AS seed, NULL AS mid, 'cites' AS rel1, NULL AS rel2, 1 AS hops
FROM t JOIN citations c ON c.cited_id = t.id JOIN s ON s.id = c.citing_id
UNION ALL
SELECT t.id, s.id, NULL, 'cited_by', NULL, 1
FROM t JOIN citations c ON c.citing_id = t.id JOIN s ON s.id = c.cited_id
UNION ALL
SELECT t.id, s.id, m.mid, m.rel1, m.rel2, 2
FROM t
JOIN (SELECT c1.citing_id AS seed, c1.cited_id AS mid, 'cites' AS rel1,
             c2.cited_id AS target, 'cites' AS rel2
      FROM citations c1 JOIN citations c2 ON c2.citing_id = c1.cited_id
      WHERE c1.citing_id IN (SELECT id FROM s)
      UNION ALL
      SELECT c1.cited_id, c1.citing_id, 'cited_by', c2.citing_id, 'cited_by'
      FROM citations c1 JOIN citations c2 ON c2.cited_id = c1.citing_id
      WHERE c1.cited_id IN (SELECT id FROM s)) m ON m.target = t.id
JOIN s ON s.id = m.seed AND s.id <> t.id
ORDER BY target, hops, seed, mid

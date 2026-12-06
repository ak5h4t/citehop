-- Grade every configuration in `runs` against qrels for one split (card #19).
-- Recall@5 on specific questions, Recall@20 on broad questions, nDCG@10 and MRR on all.
-- Questions a configuration returned nothing for still count, with a score of 0.
-- citehop/metrics.py computes the same numbers in Python; the evaluator checks they agree.
-- Every division is DOUBLE: integer / integer is a DECIMAL rounded to 4 extra places.
-- Parameters: split ('dev' or 'test').
WITH
configs AS (                        -- configs with any result in this split
  SELECT DISTINCT r.config
  FROM runs r JOIN queries q ON q.query_id = r.query_id
  WHERE q.split = %(split)s
),
graded AS (                         -- every split query for each config, even with zero rows
  SELECT c.config, q.query_id, q.kind
  FROM configs c CROSS JOIN queries q
  WHERE q.split = %(split)s
),
n_rel AS (
  SELECT query_id, COUNT(*) AS n FROM qrels GROUP BY query_id
),
hits AS (                           -- one row per correct paper a config returned
  SELECT r.config, r.query_id, r.rnk
  FROM runs r JOIN qrels qr ON qr.query_id = r.query_id AND qr.corpusid = r.corpusid
),
ideal AS (                          -- best possible DCG@10 per query
  SELECT n.query_id, SUM(1 / LOG2(s.seq + 1)) AS idcg
  FROM n_rel n JOIN seq_1_to_10 s ON s.seq <= n.n
  GROUP BY n.query_id
),
per_query AS (
  SELECT g.config, g.query_id, g.kind,
         COALESCE(SUM(h.rnk <= 5), 0) / CAST(n.n AS DOUBLE) AS recall_5,
         COALESCE(SUM(h.rnk <= 20), 0) / CAST(n.n AS DOUBLE) AS recall_20,
         COALESCE(SUM(IF(h.rnk <= 10, 1 / LOG2(h.rnk + 1), 0)), 0) / i.idcg AS ndcg_10,
         COALESCE(1e0 / MIN(h.rnk), 0) AS rr
  FROM graded g
  JOIN n_rel n ON n.query_id = g.query_id
  JOIN ideal i ON i.query_id = g.query_id
  LEFT JOIN hits h ON h.config = g.config AND h.query_id = g.query_id
  GROUP BY g.config, g.query_id, g.kind, n.n, i.idcg
)
SELECT config,
       COUNT(*) AS queries,
       AVG(IF(kind = 'specific', recall_5, NULL)) AS recall_at_5,
       AVG(IF(kind = 'broad', recall_20, NULL)) AS recall_at_20,
       AVG(ndcg_10) AS ndcg_at_10,
       AVG(rr) AS mrr
FROM per_query
GROUP BY config
ORDER BY config

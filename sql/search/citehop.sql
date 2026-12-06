-- Steps 3 to 5 in one statement (cards #18, #22, #23, #23.5, #23.6, #24). Configs D to L.
--
--   seeds     top n_seeds of the RRF fusion of keyword and meaning search (as fused.sql)
--   walk      recursive CTE over citations, both directions, depth limit `hops` (at most 2).
--             A seed starts with its similarity (weighted = 1) or 1 (weighted = 0);
--             each hop passes on half.
--   shared    papers that cite the same work as a seed (bibliographic coupling)
--   cocited   papers that are cited next to a seed by a third paper (co-citation)
--   concept   papers that share a concept with a seed, each shared concept weighted by its
--             IDF, LOG(n_papers / df). Concepts in one paper only or in more than
--             concept_max_df papers are skipped (no signal, or too wide to help)
--   author    papers written by an author of a seed
--   graph     each enabled signal scaled to 0..1 by its max, summed, optionally divided by
--             LOG(2 + n_cited_by) so famous papers do not win every question (damp = 1)
--   rerank    a * meaning + b * graph + c * popularity, every term scaled to 0..1
--
-- Candidates are the fused lists plus the graph_cap best graph papers, so the graph can bring
-- in papers that keyword and meaning search both missed (found_via 'cite', 'concept' or
-- 'author', by the signal that reached the paper).
--
-- Parameters: q, v, depth, rrf_k, n_seeds, weighted, hops, expand, shared, cocited, concept,
--             concept_max_df, author, damp, graph_cap, a, b, c, k. Flags are 0 or 1.
WITH RECURSIVE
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
),
fused AS (
  SELECT corpusid,
         SUM(1e0 / (%(rrf_k)s + r)) AS rrf,
         MAX(src = 'kw') AS in_kw,
         MAX(src = 'vec') AS in_vec
  FROM (SELECT corpusid, r, 'kw' AS src FROM kw_hits
        UNION ALL
        SELECT corpusid, r, 'vec' AS src FROM vec_hits) both_lists
  GROUP BY corpusid
),
seeds AS (
  SELECT f.corpusid,
         CAST(IF(%(weighted)s, 1 - VEC_DISTANCE_COSINE(e.emb, %(v)s), 1) AS DOUBLE) AS w
  FROM (SELECT corpusid FROM fused ORDER BY rrf DESC, corpusid LIMIT %(n_seeds)s) f
  JOIN emb_bge_base e ON e.corpusid = f.corpusid
),
walk (id, depth, w) AS (
  SELECT corpusid, CAST(0 AS UNSIGNED), w FROM seeds WHERE %(expand)s
  UNION ALL
  SELECT c.cited_id, walk.depth + 1, walk.w * 0.5          -- what the paper cites
  FROM walk JOIN citations c ON c.citing_id = walk.id
  WHERE walk.depth < LEAST(%(hops)s, 2)                     -- hard depth limit
  UNION ALL
  SELECT c.citing_id, walk.depth + 1, walk.w * 0.5          -- who cites the paper
  FROM walk JOIN citations c ON c.cited_id = walk.id
  WHERE walk.depth < LEAST(%(hops)s, 2)
),
expand_raw AS (
  SELECT id AS corpusid, SUM(w) AS g FROM walk WHERE depth > 0 GROUP BY id
),
shared_raw AS (
  SELECT c2.citing_id AS corpusid, SUM(s.w) AS g
  FROM seeds s
  JOIN citations c1 ON c1.citing_id = s.corpusid
  JOIN citations c2 ON c2.cited_id = c1.cited_id AND c2.citing_id <> s.corpusid
  WHERE %(shared)s
  GROUP BY c2.citing_id
),
cocited_raw AS (
  SELECT c2.cited_id AS corpusid, SUM(s.w) AS g
  FROM seeds s
  JOIN citations c1 ON c1.cited_id = s.corpusid
  JOIN citations c2 ON c2.citing_id = c1.citing_id AND c2.cited_id <> s.corpusid
  WHERE %(cocited)s
  GROUP BY c2.cited_id
),
concept_raw AS (
  SELECT pc2.corpusid, SUM(s.w * LOG((SELECT COUNT(*) FROM papers) / c.df)) AS g
  FROM seeds s
  JOIN paper_concepts pc1 ON pc1.corpusid = s.corpusid
  JOIN concepts c ON c.concept_id = pc1.concept_id AND c.df BETWEEN 2 AND %(concept_max_df)s
  JOIN paper_concepts pc2 ON pc2.concept_id = c.concept_id AND pc2.corpusid <> s.corpusid
  WHERE %(concept)s
  GROUP BY pc2.corpusid
),
author_raw AS (
  SELECT pa2.corpusid, SUM(s.w) AS g
  FROM seeds s
  JOIN paper_authors pa1 ON pa1.corpusid = s.corpusid
  JOIN paper_authors pa2 ON pa2.author_id = pa1.author_id AND pa2.corpusid <> s.corpusid
  WHERE %(author)s
  GROUP BY pa2.corpusid
),
signals AS (
  SELECT corpusid, g / MAX(g) OVER () AS g, 'cite' AS src FROM expand_raw
  UNION ALL
  SELECT corpusid, g / MAX(g) OVER () AS g, 'cite' AS src FROM shared_raw
  UNION ALL
  SELECT corpusid, g / MAX(g) OVER () AS g, 'cite' AS src FROM cocited_raw
  UNION ALL
  SELECT corpusid, g / MAX(g) OVER () AS g, 'concept' AS src FROM concept_raw
  UNION ALL
  SELECT corpusid, g / MAX(g) OVER () AS g, 'author' AS src FROM author_raw
),
graph AS (
  SELECT s.corpusid,
         SUM(s.g) / IF(%(damp)s, LOG(2 + p.n_cited_by), 1) AS g,
         MAX(s.src = 'cite') AS by_cite,
         MAX(s.src = 'concept') AS by_concept,
         MAX(s.src = 'author') AS by_author
  FROM signals s JOIN papers p ON p.corpusid = s.corpusid
  GROUP BY s.corpusid, p.n_cited_by
),
candidates AS (
  SELECT corpusid FROM fused
  UNION
  SELECT corpusid FROM (SELECT corpusid FROM graph ORDER BY g DESC, corpusid
                        LIMIT %(graph_cap)s) top_graph
),
scored AS (
  SELECT c.corpusid,
         1 - VEC_DISTANCE_COSINE(e.emb, %(v)s) AS cos,
         COALESCE(g.g, 0) AS g,
         COALESCE(g.by_cite, 0) AS by_cite,
         COALESCE(g.by_concept, 0) AS by_concept,
         COALESCE(g.by_author, 0) AS by_author,
         LOG(1 + p.n_cited_by) AS pop,
         COALESCE(f.in_kw, 0) AS in_kw,
         COALESCE(f.in_vec, 0) AS in_vec
  FROM candidates c
  JOIN emb_bge_base e ON e.corpusid = c.corpusid
  JOIN papers p ON p.corpusid = c.corpusid
  LEFT JOIN graph g ON g.corpusid = c.corpusid
  LEFT JOIN fused f ON f.corpusid = c.corpusid
),
normed AS (
  SELECT corpusid, in_kw, in_vec, by_cite, by_concept, by_author,
         COALESCE((cos - MIN(cos) OVER ()) / NULLIF(MAX(cos) OVER () - MIN(cos) OVER (), 0), 0)
           AS meaning,
         COALESCE(g / NULLIF(MAX(g) OVER (), 0), 0) AS graph,
         COALESCE(pop / NULLIF(MAX(pop) OVER (), 0), 0) AS popularity
  FROM scored
)
SELECT corpusid,
       %(a)s * meaning + %(b)s * graph + %(c)s * popularity AS score,
       CONCAT_WS(',', IF(in_kw, 'kw', NULL), IF(in_vec, 'vec', NULL),
                 IF(by_cite, 'cite', NULL), IF(by_concept, 'concept', NULL),
                 IF(by_author, 'author', NULL)) AS found_via,
       meaning, graph, popularity
FROM normed
ORDER BY score DESC, corpusid
LIMIT %(k)s

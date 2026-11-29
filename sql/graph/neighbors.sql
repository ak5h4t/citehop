-- One hop of the knowledge graph for a set of nodes (card #28.5).
--
-- The edges are exactly the rows of the kg_links view (sql/kg_schema.sql). The view itself
-- cannot be filtered fast: its node ids are CONCAT strings, so `WHERE a = 'paper:1'` scans
-- every branch (about 0.9 s). Here each branch filters its own indexed column instead, so a
-- hop costs index lookups only. Node ids come in as JSON arrays, one per node kind.
--
-- Each node keeps its per_node strongest edges (most cited neighbour first; authors in byline
-- order), so one famous paper cannot fill the whole view.
--
-- Parameters: papers, authors, concepts, venues (JSON arrays of ids), per_node, cap.
SELECT a, b, rel FROM (
SELECT a, b, rel, weight,
       ROW_NUMBER() OVER (PARTITION BY a ORDER BY weight DESC, b, rel) AS rn
FROM (
  SELECT CONCAT('paper:', c.citing_id) AS a, CONCAT('paper:', c.cited_id) AS b, 'cites' AS rel,
         p.n_cited_by AS weight
  FROM JSON_TABLE(%(papers)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j
  JOIN citations c ON c.citing_id = j.id
  JOIN papers p ON p.corpusid = c.cited_id
  UNION ALL
  SELECT CONCAT('paper:', c.cited_id), CONCAT('paper:', c.citing_id), 'cited_by', p.n_cited_by
  FROM JSON_TABLE(%(papers)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j
  JOIN citations c ON c.cited_id = j.id
  JOIN papers p ON p.corpusid = c.citing_id
  UNION ALL
  SELECT CONCAT('paper:', pa.corpusid), CONCAT('author:', pa.author_id), 'written_by',
         1000000 - pa.position
  FROM JSON_TABLE(%(papers)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j
  JOIN paper_authors pa ON pa.corpusid = j.id
  UNION ALL
  SELECT CONCAT('author:', pa.author_id), CONCAT('paper:', pa.corpusid), 'wrote', p.n_cited_by
  FROM JSON_TABLE(%(authors)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j
  JOIN paper_authors pa ON pa.author_id = j.id
  JOIN papers p ON p.corpusid = pa.corpusid
  UNION ALL
  SELECT CONCAT('paper:', pc.corpusid), CONCAT('concept:', pc.concept_id), pc.relation, c.df
  FROM JSON_TABLE(%(papers)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j
  JOIN paper_concepts pc ON pc.corpusid = j.id
  JOIN concepts c ON c.concept_id = pc.concept_id
  UNION ALL
  SELECT CONCAT('concept:', pc.concept_id), CONCAT('paper:', pc.corpusid), pc.relation,
         p.n_cited_by
  FROM JSON_TABLE(%(concepts)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j
  JOIN paper_concepts pc ON pc.concept_id = j.id
  JOIN papers p ON p.corpusid = pc.corpusid
  UNION ALL
  SELECT CONCAT('paper:', p.corpusid), CONCAT('venue:', p.venue_id), 'published_in', 1000000
  FROM JSON_TABLE(%(papers)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j
  JOIN papers p ON p.corpusid = j.id
  WHERE p.venue_id IS NOT NULL
  UNION ALL
  SELECT CONCAT('venue:', p.venue_id), CONCAT('paper:', p.corpusid), 'published_in',
         p.n_cited_by
  FROM JSON_TABLE(%(venues)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j
  JOIN papers p ON p.venue_id = j.id
) edges
) ranked
WHERE rn <= %(per_node)s
ORDER BY a, rn
LIMIT %(cap)s

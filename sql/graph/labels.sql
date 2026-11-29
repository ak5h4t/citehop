-- Display labels for graph nodes (card #28.5). Node ids come in as JSON arrays per kind.
-- Parameters: papers, authors, concepts, venues.
SELECT 'paper' AS kind, p.corpusid AS id, p.title AS label, p.year AS detail, p.n_cited_by AS weight
FROM JSON_TABLE(%(papers)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j
JOIN papers p ON p.corpusid = j.id
UNION ALL
SELECT 'author', a.author_id, a.name, NULL, NULL
FROM JSON_TABLE(%(authors)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j
JOIN authors a ON a.author_id = j.id
UNION ALL
SELECT 'concept', c.concept_id, c.name, c.kind, c.df
FROM JSON_TABLE(%(concepts)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j
JOIN concepts c ON c.concept_id = j.id
UNION ALL
SELECT 'venue', v.venue_id, v.name, NULL, NULL
FROM JSON_TABLE(%(venues)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j
JOIN venues v ON v.venue_id = j.id

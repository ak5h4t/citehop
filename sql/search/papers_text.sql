-- Title and abstract for a list of papers, for the reranker (config R).
-- Parameters: ids (JSON array of corpusids).
SELECT p.corpusid, p.title, p.abstract
FROM JSON_TABLE(%(ids)s, '$[*]' COLUMNS (id BIGINT PATH '$')) j
JOIN papers p ON p.corpusid = j.id

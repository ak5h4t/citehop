-- One paper with its venue (card #32, GET /api/v1/paper/{id}). Parameter: id.
SELECT p.corpusid, p.title, p.abstract, p.year, p.n_cited_by, v.name AS venue,
       (SELECT COUNT(*) FROM citations c WHERE c.citing_id = p.corpusid) AS n_references
FROM papers p
LEFT JOIN venues v ON v.venue_id = p.venue_id
WHERE p.corpusid = %(id)s

-- Keyword search with BM25 (citehop/bm25.py). Config M, and the keyword list of N and R.
-- The query terms come in as one JSON array, tokenized in Python exactly like the papers.
-- Parameters: terms (JSON array of strings), k (rows, at most 100).
SELECT p.corpusid, SUM(p.w) AS s
FROM JSON_TABLE(%(terms)s, '$[*]' COLUMNS (term VARCHAR(48) PATH '$')) t
JOIN bm25_postings p ON p.term = CONVERT(t.term USING ascii) COLLATE ascii_bin
GROUP BY p.corpusid
ORDER BY s DESC, p.corpusid
LIMIT %(k)s

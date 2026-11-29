-- Step 1, keyword search (card #16). Config A.
-- MariaDB full-text, natural language mode, over title and abstract. Not BM25.
-- Parameters: q (question text), k (rows, at most 100).
SELECT corpusid,
       MATCH(title, abstract) AGAINST (%(q)s IN NATURAL LANGUAGE MODE) AS kw
FROM papers
WHERE MATCH(title, abstract) AGAINST (%(q)s IN NATURAL LANGUAGE MODE)
ORDER BY kw DESC, corpusid
LIMIT %(k)s

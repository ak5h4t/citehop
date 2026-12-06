-- Step 2, meaning search (card #17). Config B.
-- The exact shape the HNSW index needs: ORDER BY VEC_DISTANCE_COSINE(col, ?) LIMIT k.
-- Similarity is 1 - d, computed outside this query.
-- Parameters: v (768 float32 little-endian bytes), k (rows, at most 100).
SELECT corpusid, VEC_DISTANCE_COSINE(emb, %(v)s) AS d
FROM emb_bge_base
ORDER BY d
LIMIT %(k)s

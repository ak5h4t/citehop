-- Exact meaning search: the same query as vector.sql with the HNSW index ignored, so MariaDB
-- compares the question with all 64,183 vectors. The reference for the index sweep (card #21).
-- Parameters: v (768 float32 little-endian bytes), k.
SELECT corpusid, VEC_DISTANCE_COSINE(emb, %(v)s) AS d
FROM emb_bge_base IGNORE INDEX (vx_emb)
ORDER BY d
LIMIT %(k)s

"""A deterministic stand-in for the BGE query embedder (CITEHOP_EMBEDDER=fake).

CI and the load test run the API without torch and without the 440 MB model. The same text
always gives the same unit vector, so results are stable, but they carry no meaning: never use
it for numbers in RESULTS.
"""

import hashlib

import numpy as np

DIMENSIONS = 768
CONFIG = "fake-sha256"


def embed_query(text):
    seed = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "little")
    vector = np.random.default_rng(seed).standard_normal(DIMENSIONS).astype("<f4")
    return (vector / np.linalg.norm(vector)).tolist()


def embedder():
    """Same shape as citehop.search.default_embedder: (embed_query, embedding_config)."""
    return embed_query, CONFIG

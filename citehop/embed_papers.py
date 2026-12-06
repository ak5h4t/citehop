"""Card #13: one BGE vector per LitSearch paper, written as an .npy pair plus checksums.

    python -m citehop.embed_papers [--device mps|cpu|cuda] [--limit 100] [--out data/vectors]

Same model, revision, pooling and normalisation as citehop/embed.py, so query vectors from the
API match these paper vectors. The Colab notebook (notebooks/embed_colab.ipynb) runs this same
module; a local run on Apple MPS or CPU is equally valid and costs nothing.

Output, in --out (default data/vectors/bge_base/):
    ids.npy        int64, shape (n,)        corpusid, in the order of vectors.npy
    vectors.npy    float32 <f4, shape (n, 768), L2-normalised
    SHA256SUMS     sha256 of both files, `sha256sum -c` format
    manifest.json  model, revision, versions, device, counts, input rule
"""

import argparse
import hashlib
import json
import time
from pathlib import Path

from citehop import litsearch
from citehop.embed import DIMENSIONS, MAX_INPUT_TOKENS, MODEL_ID, MODEL_REVISION

DOC_FORMAT = "{title}\n\n{abstract}"
FALLBACK_CHARS = 2000  # used only when title and abstract are both empty
OUT_DIR = Path(__file__).resolve().parents[1] / "data" / "vectors" / "bge_base"
FILES = ("ids.npy", "vectors.npy")


def doc_text(title, abstract, full_paper=None):
    """(text, source) for one paper. source is 'title_abstract' or 'full_paper'.

    Title and abstract are the input LitSearch uses. About 6,200 papers have neither; they get
    the opening of full_paper instead, so they do not all collapse onto one identical vector.
    """
    title, abstract = (title or "").strip(), (abstract or "").strip()
    if title and abstract:
        return DOC_FORMAT.format(title=title, abstract=abstract), "title_abstract"
    if title or abstract:
        return title or abstract, "title_abstract"
    return (full_paper or "").strip()[:FALLBACK_CHARS], "full_paper"


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def verify(out=OUT_DIR):
    """Raise unless SHA256SUMS matches both files. Returns (ids, vectors) as numpy arrays."""
    import numpy as np

    out = Path(out)
    sums = dict(reversed(line.split(maxsplit=1)) for line in
                (out / "SHA256SUMS").read_text().splitlines() if line.strip())
    for name in FILES:
        if sums.get(name) != sha256(out / name):
            raise ValueError(f"{out / name} does not match SHA256SUMS")
    ids, vectors = np.load(out / "ids.npy"), np.load(out / "vectors.npy")
    if ids.dtype != np.int64 or vectors.dtype != np.dtype("<f4"):
        raise ValueError(f"unexpected dtypes {ids.dtype}, {vectors.dtype}")
    if vectors.shape != (len(ids), DIMENSIONS) or len(set(ids.tolist())) != len(ids):
        raise ValueError(f"bad shapes {ids.shape}, {vectors.shape} or duplicate ids")
    if not np.isfinite(vectors).all():
        raise ValueError("vectors contain NaN or infinity")
    return ids, vectors


def run(device="cpu", limit=None, out=OUT_DIR, batch_size=32, log=print):
    import numpy as np
    import tokenizers
    import torch
    import transformers

    columns = [litsearch.CORPUS_ID, litsearch.CORPUS_TITLE, litsearch.CORPUS_ABSTRACT,
               "full_paper"]
    records = litsearch.read_table("corpus_clean", columns=columns).to_pylist()
    records.sort(key=lambda r: r[litsearch.CORPUS_ID])
    if limit:
        records = records[:limit]
    ids = np.asarray([r[litsearch.CORPUS_ID] for r in records], dtype=np.int64)
    texts, sources = zip(*(doc_text(r[litsearch.CORPUS_TITLE], r[litsearch.CORPUS_ABSTRACT],
                                    r["full_paper"]) for r in records), strict=True)
    del records

    tokenizer = transformers.AutoTokenizer.from_pretrained(MODEL_ID, revision=MODEL_REVISION)
    model = transformers.AutoModel.from_pretrained(MODEL_ID, revision=MODEL_REVISION,
                                                   dtype=torch.float32).to(device).eval()
    lengths = [len(tokenizer(t, truncation=False, verbose=False)["input_ids"]) for t in texts]
    truncated = sum(n > MAX_INPUT_TOKENS for n in lengths)
    order = sorted(range(len(texts)), key=lambda i: lengths[i])  # less padding per batch
    vectors = np.zeros((len(texts), DIMENSIONS), dtype="<f4")
    began = time.perf_counter()
    for done, start in enumerate(range(0, len(order), batch_size)):
        rows = order[start:start + batch_size]
        batch = tokenizer([texts[i] for i in rows], padding=True, truncation=True,
                          max_length=MAX_INPUT_TOKENS, return_tensors="pt").to(device)
        with torch.inference_mode():
            cls = model(**batch).last_hidden_state[:, 0]
            vectors[rows] = torch.nn.functional.normalize(cls, p=2, dim=1).cpu().numpy()
        if done % 200 == 0:
            log(f"{start + len(rows)}/{len(order)} papers, {time.perf_counter() - began:.0f} s")
    seconds = time.perf_counter() - began
    if not np.isfinite(vectors).all() or not np.allclose(np.linalg.norm(vectors, axis=1), 1,
                                                         atol=1e-3):
        raise ValueError("vectors are not finite unit vectors")

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "ids.npy", ids)
    np.save(out / "vectors.npy", vectors)
    (out / "SHA256SUMS").write_text("".join(f"{sha256(out / n)}  {n}\n" for n in FILES))
    manifest = {
        "model": MODEL_ID, "model_revision": MODEL_REVISION, "dimensions": DIMENSIONS,
        "pooling": "cls", "normalization": "l2", "dtype": "float32",
        "doc_format": DOC_FORMAT, "fallback": f"full_paper[:{FALLBACK_CHARS}] when title and "
                                              "abstract are both empty",
        "max_input_tokens": MAX_INPUT_TOKENS, "truncated_inputs": truncated,
        "fallback_inputs": sources.count("full_paper"), "papers": len(ids),
        "litsearch_revision": litsearch.REVISION, "device": device, "seconds": round(seconds, 1),
        "versions": {"torch": torch.__version__, "transformers": transformers.__version__,
                     "tokenizers": tokenizers.__version__},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    verify(out)
    log(json.dumps(manifest, indent=2))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args()
    run(args.device, args.limit, args.out, args.batch_size)

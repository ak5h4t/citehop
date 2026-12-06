"""Card #20: SciFact sanity check for the pinned BGE model. Target nDCG@10 near 74.04.

    python scripts/scifact_check.py [--device mps|cpu]

Downloads BEIR SciFact (5,183 abstracts, 300 test questions) at pinned revisions into
data/raw/scifact/, embeds the corpus with the same model, revision, CLS pooling and L2 norm as
citehop/embed.py, and ranks exactly (brute-force cosine in numpy, no index). Documents are
"title text", as in the MTEB evaluation that reported 74.04. Questions get the BGE query
instruction. If the score is more than 5 points off, stop and debug (handoff M5).
"""

import argparse
import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from citehop.embed import MAX_INPUT_TOKENS, MODEL_ID, MODEL_REVISION, QUERY_INSTRUCTION  # noqa: E402
from citehop.metrics import ndcg_at  # noqa: E402

CORPUS = ("BeIR/scifact", "b3b5335604bf5ee3c4447671af975ea25143d4f5")
QRELS = ("BeIR/scifact-qrels", "2938d17dc3b09882fdb8c12bbbe2e2dc0e75a029")
TARGET, TOLERANCE = 74.04, 5.0
OUT = ROOT / "data" / "raw" / "scifact"


def fetch(repo, revision, name):
    from huggingface_hub import hf_hub_download

    return Path(hf_hub_download(repo, name, repo_type="dataset", revision=revision,
                                local_dir=OUT / repo.split("/")[1]))


def encode(texts, tokenizer, model, torch, device, batch_size=32):
    import numpy as np

    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    out = np.zeros((len(texts), 768), dtype="<f4")
    for start in range(0, len(order), batch_size):
        rows = order[start:start + batch_size]
        batch = tokenizer([texts[i] for i in rows], padding=True, truncation=True,
                          max_length=MAX_INPUT_TOKENS, return_tensors="pt").to(device)
        with torch.inference_mode():
            cls = model(**batch).last_hidden_state[:, 0]
            out[rows] = torch.nn.functional.normalize(cls, p=2, dim=1).cpu().numpy()
    return out


def main(device="cpu"):
    import numpy as np
    import pyarrow.parquet as pq
    import torch
    import transformers

    corpus = pq.read_table(fetch(*CORPUS, "corpus/corpus-00000-of-00001.parquet")).to_pylist()
    queries = pq.read_table(fetch(*CORPUS, "queries/queries-00000-of-00001.parquet")).to_pylist()
    qrels = {}
    with open(fetch(*QRELS, "test.tsv"), newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            if int(row["score"]) > 0:
                qrels.setdefault(str(row["query-id"]), set()).add(str(row["corpus-id"]))
    text_of = {str(q["_id"]): q["text"] for q in queries}
    test = sorted(qrels, key=int)
    doc_ids = [str(d["_id"]) for d in corpus]
    docs = [f"{d['title']} {d['text']}".strip() for d in corpus]

    tokenizer = transformers.AutoTokenizer.from_pretrained(MODEL_ID, revision=MODEL_REVISION)
    model = transformers.AutoModel.from_pretrained(MODEL_ID, revision=MODEL_REVISION,
                                                   dtype=torch.float32).to(device).eval()
    started = time.perf_counter()
    doc_vectors = encode(docs, tokenizer, model, torch, device)
    query_vectors = encode([QUERY_INSTRUCTION + text_of[q] for q in test], tokenizer, model,
                           torch, device)
    seconds = time.perf_counter() - started
    scores = query_vectors @ doc_vectors.T
    ndcg = [ndcg_at([doc_ids[i] for i in np.argsort(-row)[:10]], qrels[q])
            for q, row in zip(test, scores, strict=True)]
    value = 100 * sum(ndcg) / len(ndcg)
    report = {"dataset": "BEIR SciFact test", "corpus": len(docs), "queries": len(test),
              "ndcg_at_10": round(value, 2), "target": TARGET, "tolerance": TOLERANCE,
              "model": MODEL_ID, "model_revision": MODEL_REVISION, "device": device,
              "embed_seconds": round(seconds, 1), "corpus_revision": CORPUS[1],
              "qrels_revision": QRELS[1], "ranking": "exact cosine (numpy)"}
    print(json.dumps(report, indent=2))
    out = ROOT / "results" / "litsearch" / "scifact.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    if abs(value - TARGET) > TOLERANCE:
        raise SystemExit(f"SciFact nDCG@10 {value:.2f} is more than {TOLERANCE} from {TARGET}")
    print("OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--device", default="cpu")
    main(parser.parse_args().device)

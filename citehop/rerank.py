"""Cross-encoder reranker for the final step of config R.

One model, one revision: BAAI/bge-reranker-base at MODEL_REVISION (MIT licence). It reads the
question and a paper's title and abstract together and returns one relevance score. That is
slower than comparing two stored vectors, so it only reorders the top POOL papers of config N.

Weights download to the Hugging Face cache on first use (about 1.1 GB, safetensors only).
A pair longer than MAX_TOKENS is cut from the longer side first: in practice the end of the
abstract, and the question too only if it alone is very long (the API allows 1,000 characters).
On a GPU (CITEHOP_RERANK_DEVICE=mps or cuda) the model runs in half precision.
"""

from __future__ import annotations

import os

MODEL_ID = "BAAI/bge-reranker-base"
MODEL_REVISION = "2cfc18c9415c912f9d8155881c133215df768a70"  # Hugging Face commit, 2024-06-24
MAX_TOKENS = 512
BATCH = 16


class RerankError(RuntimeError):
    """The model ran but returned unusable scores (not a problem with the request)."""


def device_from_env() -> str:
    """CITEHOP_RERANK_DEVICE (cpu, mps, cuda); unset or auto picks cuda, then mps, then cpu."""
    chosen = os.getenv("CITEHOP_RERANK_DEVICE", "auto")
    if chosen != "auto":
        return chosen
    import torch

    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def passage(title: str | None, abstract: str | None) -> str:
    return f"{title or ''}. {abstract or ''}".strip()


class Reranker:
    def __init__(self, device: str | None = None):
        import torch
        import transformers

        self.torch, self.device = torch, device or device_from_env()
        self.tokenizer = transformers.AutoTokenizer.from_pretrained(
            MODEL_ID, revision=MODEL_REVISION)
        self.model = transformers.AutoModelForSequenceClassification.from_pretrained(
            MODEL_ID, revision=MODEL_REVISION, use_safetensors=True,
            dtype=torch.float32).to(self.device).eval()
        if self.device != "cpu":
            self.model.half()  # same dev scores as float32 on MPS, about 3 times faster

    def scores(self, query: str, passages: list[str]) -> list[float]:
        out: list[float] = []
        for start in range(0, len(passages), BATCH):
            chunk = passages[start:start + BATCH]
            batch = self.tokenizer([query] * len(chunk), chunk, padding=True,
                                   truncation="longest_first", max_length=MAX_TOKENS,
                                   return_tensors="pt").to(self.device)
            with self.torch.inference_mode():
                logits = self.model(**batch).logits.view(-1).float().cpu()
            if not bool(self.torch.isfinite(logits).all()):
                raise RerankError("reranker output is not finite")
            out.extend(logits.tolist())
        return out

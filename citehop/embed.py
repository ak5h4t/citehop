"""The pinned BGE query and passage embedder (card #14).

One model, one revision: BAAI/bge-base-en-v1.5 at MODEL_REVISION, CLS pooling, L2 norm, 768
dimensions. Paper vectors come from citehop/embed_papers.py and queries from
citehop/paper_search.py, both through this class, so they always match. Inputs longer than the
model limit raise ModelLimitError; nothing is truncated here. (The prototype's Wikipedia chunk
embedding runner was removed in M8.)
"""

import json
import math

MODEL_ID = "BAAI/bge-base-en-v1.5"
MODEL_REVISION = "a5beb1e3e68b9ab74eb54cfd186867f64f240e1a"  # Hugging Face commit, 2024-02-21
DIMENSIONS = 768
MAX_INPUT_TOKENS = 512  # model position limit, including [CLS] and [SEP]
# BGE v1.5 recommends this instruction for short retrieval queries; passages get none.
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


class ModelLimitError(ValueError):
    pass


class Embedder:
    """Pinned BGE tokenizer and model. Weights download to the Hugging Face cache and load on
    first use, so a rerun with nothing to embed needs only the tokenizer."""

    def __init__(self, device="cpu"):
        import tokenizers
        import torch
        import transformers

        self.torch, self.transformers, self.device = torch, transformers, device
        self.tokenizer = transformers.AutoTokenizer.from_pretrained(
            MODEL_ID, revision=MODEL_REVISION)
        self._model = None
        self.versions = {"torch": torch.__version__, "transformers": transformers.__version__,
                         "tokenizers": tokenizers.__version__}

    @property
    def model(self):
        if self._model is None:
            model = self.transformers.AutoModel.from_pretrained(
                MODEL_ID, revision=MODEL_REVISION, dtype=self.torch.float32)
            if model.config.hidden_size != DIMENSIONS:
                raise ValueError(f"{MODEL_ID} has {model.config.hidden_size} dimensions")
            self._model = model.to(self.device).eval()
        return self._model

    def tokenize(self, text):
        encoding = self.tokenizer(text, add_special_tokens=False, return_offsets_mapping=True,
                                  truncation=False, verbose=False)
        return [(start, end, word) for (start, end), word
                in zip(encoding["offset_mapping"], encoding.word_ids(), strict=True)]

    def count(self, text):
        return len(self.tokenizer(text, add_special_tokens=False, truncation=False,
                                  verbose=False)["input_ids"])

    def input_length(self, text):
        return len(self.tokenizer(text, truncation=False, verbose=False)["input_ids"])

    def embed(self, texts):
        batch = self.tokenizer(texts, padding=True, truncation=False, return_tensors="pt",
                               verbose=False).to(self.device)
        if batch["input_ids"].shape[1] > MAX_INPUT_TOKENS:
            raise ModelLimitError(f"batch input of {batch['input_ids'].shape[1]} tokens")
        with self.torch.inference_mode():
            cls = self.model(**batch).last_hidden_state[:, 0]
            vectors = self.torch.nn.functional.normalize(cls, p=2, dim=1).cpu()
        if vectors.shape[1] != DIMENSIONS or not bool(self.torch.isfinite(vectors).all()):
            raise ValueError("embedding output is not finite or has the wrong dimension")
        return vectors.tolist()

    def embed_query(self, query):
        return self.embed([QUERY_INSTRUCTION + query])[0]


def check_vector(vector):
    if len(vector) != DIMENSIONS or not all(math.isfinite(value) for value in vector):
        raise ValueError("vector is not finite or has the wrong dimension")
    return json.dumps(vector)

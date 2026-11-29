"""Unit tests for the M3 LitSearch loaders. No database, no model, no download."""

import json
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from citehop import embed_papers, load_corpus, load_questions, load_vectors

ROOT = Path(__file__).resolve().parents[1]


def paper(cid, title="T", abstract="A", citations=()):
    return {"corpusid": cid, "title": title, "abstract": abstract, "citations": list(citations)}


def test_prepare_corpus_drops_self_and_outside_citations():
    records = [paper(1, citations=[1, 2, 3, 99]), paper(2, " ", "", [1]), paper(3)]
    papers, pairs, report = load_corpus.prepare(records, {1: 2020, 2: None})
    assert papers == [(1, "T", "A", 2020), (2, "", None, None), (3, "T", "A", None)]
    assert pairs == [(1, 2), (1, 3), (2, 1)]
    assert report["self_citations"] == 1 and report["outside_citations"] == 1
    assert report["empty_title"] == 1 and report["empty_abstract"] == 1
    assert report["no_year"] == 2 and report["citations"] == 3


def test_prepare_corpus_rejects_duplicate_ids():
    with pytest.raises(ValueError, match="duplicate"):
        load_corpus.prepare([paper(1), paper(1)], {})


def query(text, specificity=1, query_set="inline_acl", ids=(7,)):
    return {"query": text, "specificity": specificity, "query_set": query_set,
            "quality": 2, "corpusids": list(ids)}


def test_prepare_questions_maps_labels_and_dedupes_qrels():
    queries, qrels = load_questions.prepare([
        query(" a ", 1, "inline_nonacl", [5, 5, 6]), query("b", 0, "manual_iclr")])
    assert queries == [(0, "a", "specific", "inline"), (1, "b", "broad", "author")]
    assert qrels == [(0, 5), (0, 6), (1, 7)]


@pytest.mark.parametrize("record", [query("x", 2), query("x", 1, "other"), query("x", ids=[])])
def test_prepare_questions_rejects_unknown_labels(record):
    with pytest.raises(ValueError):
        load_questions.prepare([record])


def test_split_is_stratified_and_reproducible():
    queries = [(i, "q", "specific" if i % 4 else "broad", "inline" if i % 3 else "author")
               for i in range(200)]
    first, second = load_questions.split(queries, 42), load_questions.split(queries, 42)
    assert first == second
    assert first != load_questions.split(queries, 7)
    strata = Counter((q[2], q[3]) for q in queries)
    dev = Counter((q[2], q[3]) for q in queries if first[q[0]] == "dev")
    for key, size in strata.items():
        assert dev[key] == round(size * 0.2)


@pytest.mark.parametrize(("title", "abstract", "full", "expected"), [
    ("T", "A", "F", ("T\n\nA", "title_abstract")),
    ("T", "", "F", ("T", "title_abstract")),
    ("", " A ", "F", ("A", "title_abstract")),
    ("", "", " " + "F" * 3000, ("F" * 2000, "full_paper")),
    ("", "", None, ("", "full_paper")),
])
def test_doc_text(title, abstract, full, expected):
    assert embed_papers.doc_text(title, abstract, full) == expected


def write_pair(folder, ids, vectors):
    np.save(folder / "ids.npy", np.asarray(ids, dtype=np.int64))
    np.save(folder / "vectors.npy", np.asarray(vectors, dtype="<f4"))
    (folder / "SHA256SUMS").write_text("".join(
        f"{embed_papers.sha256(folder / n)}  {n}\n" for n in embed_papers.FILES))


def test_verify_accepts_a_good_pair_and_rejects_tampering(tmp_path):
    vectors = np.eye(2, 768, dtype="<f4")
    write_pair(tmp_path, [10, 11], vectors)
    ids, loaded = embed_papers.verify(tmp_path)
    assert ids.tolist() == [10, 11] and loaded.shape == (2, 768)
    np.save(tmp_path / "vectors.npy", vectors * 2)
    with pytest.raises(ValueError, match="SHA256SUMS"):
        embed_papers.verify(tmp_path)


def test_verify_rejects_wrong_dimension(tmp_path):
    write_pair(tmp_path, [1], np.ones((1, 767)))
    with pytest.raises(ValueError, match="shapes"):
        embed_papers.verify(tmp_path)


def test_to_bytes_checks_length_and_values():
    data = load_vectors.to_bytes([0.5] * 768)
    assert len(data) == 768 * 4 and np.frombuffer(data, "<f4")[0] == 0.5
    with pytest.raises(ValueError, match="768"):
        load_vectors.to_bytes([0.5] * 767)
    with pytest.raises(ValueError, match="finite"):
        load_vectors.to_bytes([float("nan")] * 768)


def test_vector_index_ddl_is_cosine():
    assert "DISTANCE=cosine" in load_vectors.INDEX_SQL
    assert "vx_emb" in load_vectors.INDEX_SQL


def test_colab_notebook_runs_the_shared_module():
    notebook = json.loads((ROOT / "notebooks" / "embed_colab.ipynb").read_text())
    source = "".join("".join(cell["source"]) for cell in notebook["cells"])
    assert "citehop.embed_papers" in source and "verify(OUT_DIR)" in source
    lock = (ROOT / "uv.lock").read_text()
    for pin in ("torch==2.15.0", "transformers==5.22.1", "pyarrow==26.0.1"):
        name, version = pin.split("==")
        assert pin in source
        assert f'name = "{name}"\nversion = "{version}"' in lock

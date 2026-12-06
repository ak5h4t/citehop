"""Unit tests for citehop/load_concepts.py (no database, no model)."""


def test_normalize_folds_case_accents_space_and_edge_punctuation():
    from citehop.load_concepts import normalize

    assert normalize("  Naïve   Bayes, ") == "naive bayes"
    assert normalize("(BERT)") == "bert" and normalize("F1-score") == "f1-score"


def test_build_merges_same_kind_and_name_and_keeps_one_link_per_paper():
    from citehop.load_concepts import aliases, assign_ids, build

    abstracts = {1: "We use BERT and bert models on SQuAD.", 2: "BERT on SQuAD, and Squad.",
                 3: "Nothing here."}
    replies = {1: {"reply": "method|BERT\nmethod|bert\ndataset|SQuAD\nmethod|GPT-9"},
               2: {"reply": "method|BERT\ndataset|SQuAD\ndataset|Squad\nmethod|SQuAD"},
               3: {"reply": ""}, 9: {"reply": "method|x"}}
    concepts, links, report = build(replies, abstracts)
    assert set(concepts) == {("method", "bert"), ("dataset", "squad"), ("method", "squad")}
    assert concepts[("method", "bert")]["papers"] == {1, 2}
    assert concepts[("method", "bert")]["name"] == "BERT"
    assert report == {"papers": 3, "papers_with_concepts": 2, "mentions": 5, "concepts": 3}
    assert all(ev in abstracts[cid] for cid, _, _, ev in links)
    assert {(cid, kk) for cid, kk, _, _ in links} == {
        (1, ("method", "bert")), (1, ("dataset", "squad")), (2, ("method", "bert")),
        (2, ("dataset", "squad")), (2, ("method", "squad"))}
    ids = assign_ids(concepts, {("dataset", "squad"): 7})
    assert ids[("dataset", "squad")] == 7 and sorted(ids.values()) == [7, 8, 9]
    alias = aliases(concepts, ids)
    assert alias["squad"] == 7        # dataset (2 papers) beats method (1 paper)


def test_merge_candidates_only_pair_same_kind_above_threshold():
    import numpy as np

    from citehop.load_concepts import merge_candidates

    v = np.array([[1, 0], [0.99, 0.141], [1, 0], [0, 1]], dtype="<f4")
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    rows = [(1, "method", "a"), (2, "method", "b"), (3, "task", "c"), (4, "method", "d")]
    pairs = merge_candidates(rows, v, threshold=0.95)
    assert [(p[1][0], p[2][0]) for p in pairs] == [(1, 2)]


def test_merge_candidates_skip_chinese_names():
    import numpy as np

    from citehop.load_concepts import has_cjk, merge_candidates

    assert has_cjk("功能语言学") and not has_cjk("Naïve Bayes") and not has_cjk("SENĆOŦEN")
    v = np.array([[1, 0], [1, 0], [0, 1], [0, 1]], dtype="<f4")
    rows = [(1, "method", "功能语言学"), (2, "method", "形式语言学"),
            (3, "metric", "P @1"), (4, "metric", "P@1")]
    pairs = merge_candidates(rows, v, threshold=0.95)
    assert [(p[1][0], p[2][0]) for p in pairs] == [(3, 4)]

"""Weight tuning, freeze guard and bootstrap of citehop/experiment.py (no services)."""

import json


def test_experiment_rerank_matches_sql_order_and_tie_break():
    from citehop import experiment

    pool = [(5, 0.9, 0.0, 0.0), (3, 0.5, 1.0, 0.0), (4, 0.5, 1.0, 0.0), (9, 0.0, 0.0, 1.0)]
    assert experiment.rerank(pool, 1.0, 0.0, 0.0, k=3) == [5, 3, 4]
    assert experiment.rerank(pool, 0.5, 0.5, 0.0, k=4) == [3, 4, 5, 9]   # tie: lower id first
    assert experiment.rerank(pool, 0.0, 0.0, 1.0, k=1) == [9]


def test_experiment_grid_and_choice_follow_the_rule():
    from citehop import experiment

    assert len(experiment.grid("E")) == 13 and all(c == 0 for _, _, c in experiment.grid("E"))
    assert len(experiment.grid("J")) == 13 * 4
    assert all(abs(a + b + c - 1) < 1e-9 for a, b, c in experiment.grid("J"))
    s = lambda r5, r20: {"recall_at_5": r5, "recall_at_20": r20}  # noqa: E731
    scored = [((0.9, 0.1, 0.0), s(0.5, 0.5)), ((0.8, 0.2, 0.0), s(0.6, 0.4)),
              ((0.7, 0.3, 0.0), s(0.4, 0.4))]
    assert experiment.choose(scored)[0] == (0.9, 0.1, 0.0)    # tie on J: smaller b wins
    assert "test split is not read" in experiment.RULE


def test_paired_bootstrap_is_seeded_and_brackets_the_delta():
    from citehop import experiment

    sys_ = {q: {"m": 1.0 if q % 2 else 0.0} for q in range(40)}
    base = {q: {"m": 0.0} for q in range(40)}
    one = experiment.paired_bootstrap(sys_, base, "m", n=2000)
    assert one == experiment.paired_bootstrap(sys_, base, "m", n=2000)
    assert one["delta"] == 0.5 and one["low"] < 0.5 < one["high"] and one["n"] == 40


def test_experiment_guards_refuse_out_of_order(tmp_path):
    from citehop import experiment

    assert experiment.test(tmp_path) == 1                       # not frozen
    best = {"best": {"a": 0.8, "b": 0.2, "c": 0.0}}
    (tmp_path / "tuning_dev.json").write_text(json.dumps({"configs": {"E": best}}))
    assert experiment.freeze(tmp_path) == 1                     # D, F to L not tuned yet
    (tmp_path / "tuning_dev.json").write_text(json.dumps(
        {"configs": {c: best for c in experiment.TUNED}}))
    assert experiment.freeze(tmp_path) == 0
    assert experiment.freeze(tmp_path) == 1                     # already frozen
    assert experiment.tune(tmp_path) == 1                       # no tuning after freeze
    (tmp_path / "test_run.json").write_text("{}")
    assert experiment.test(tmp_path) == 1                       # never twice

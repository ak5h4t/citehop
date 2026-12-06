"""Unit tests for search_log hashing and JSON logs (card #34). No database."""

import json
import logging

from citehop import db_users, observability


class Recorder:
    def __init__(self, fail=False):
        self.rows, self.fail, self.commits = [], fail, 0

    def cursor(self):
        return self

    def execute(self, sql, params=()):
        if self.fail:
            raise RuntimeError("down")
        self.rows.append((sql, params))

    def commit(self):
        self.commits += 1

    def close(self):
        pass


def test_query_hash_is_keyed_and_normalized():
    a = observability.query_hash("  Contrastive   LEARNING ", "k1")
    assert a == observability.query_hash("contrastive learning", "k1")
    assert a != observability.query_hash("contrastive learning", "k2")
    assert len(a) == 32
    try:
        observability.query_hash("q", "")
    except ValueError:
        pass
    else:
        raise AssertionError("an empty key must be refused")


def test_log_search_stores_only_the_hash():
    rec = Recorder()
    assert observability.log_search(rec, "secret question", "E", 10, 12.6, key="k")
    sql, params = rec.rows[0]
    assert "search_log" in sql and "secret" not in repr(params)
    assert params == (observability.query_hash("secret question", "k"), "E", 10, 13)
    assert rec.commits == 1


def test_log_search_without_key_or_with_a_broken_db_never_raises():
    assert not observability.log_search(Recorder(), "q", "E", 1, 1, key="")
    assert not observability.log_search(Recorder(fail=True), "q", "E", 1, 1, key="k")


def test_json_formatter_emits_one_object_with_request_fields():
    record = logging.LogRecord("citehop.api", logging.INFO, __file__, 1, "request", (), None)
    record.method, record.path, record.status, record.ms = "GET", "/api/v1/papers", 200, 3.2
    body = json.loads(observability.JsonFormatter().format(record))
    assert body["msg"] == "request" and body["path"] == "/api/v1/papers" and body["status"] == 200
    assert body["level"] == "info" and body["ts"].endswith("Z")


def test_api_user_statements_use_validated_names_and_bound_values():
    sql = db_users.statements("citehop_api", "citehop")
    assert all("?" in s for s, needs in sql if needs)
    assert any(s.startswith("GRANT INSERT ON `citehop`.search_log") for s, _ in sql)
    assert not any("ALL" in s or "UPDATE" in s or "DELETE" in s for s, _ in sql)
    assert db_users.NAME.match("citehop_api") and not db_users.NAME.match("x'; DROP")
    assert not db_users.SECRET.match("short") and db_users.SECRET.match("a" * 16)


def test_pool_checkout_waits_for_a_free_connection_then_gives_up():
    import mariadb
    import pytest

    from citehop import db

    class Pool:
        def __init__(self, busy):
            self.busy, self.calls = busy, 0

        def get_connection(self):
            self.calls += 1
            if self.calls <= self.busy:
                raise mariadb.PoolError("No connection available")
            return "conn"

    pool = Pool(busy=3)
    assert db.checkout(pool, wait=1) == "conn" and pool.calls == 4
    with pytest.raises(mariadb.PoolError):
        db.checkout(Pool(busy=10**6), wait=0.05)

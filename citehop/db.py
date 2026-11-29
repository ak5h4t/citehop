"""Host-side database connections; never imported by browser code."""
import os
import threading
from contextlib import contextmanager

import mariadb
from dotenv import load_dotenv
from neo4j import GraphDatabase


def configure():
    load_dotenv()


@contextmanager
def connect(database=None, timeout=5):
    """Yield a MariaDB connection from .env. autocommit is off: call commit() yourself.

    `timeout` is the read/write timeout in seconds. Bulk loaders raise it; request paths keep
    the short default.
    """
    configure()
    connection = mariadb.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "citehop"),
        password=os.environ["DB_PASS"],
        database=database or os.getenv("DB_NAME", "citehop"),
        autocommit=False, connect_timeout=3, read_timeout=timeout, write_timeout=timeout,
    )
    try:
        yield connection
    finally:
        connection.close()


_pool = None
_pool_lock = threading.Lock()


def statement_seconds():
    """API_STATEMENT_SECONDS (default 5): the longest one API query may run."""
    value = float(os.getenv("API_STATEMENT_SECONDS", "5"))
    if not 0 < value <= 60:
        raise ValueError("API_STATEMENT_SECONDS must be in (0, 60]")
    return value


def api_pool():
    """One connection pool per API process (card #33).

    It signs in as API_DB_USER / API_DB_PASS, the read-only user from `make db-api-user`, and
    falls back to DB_USER / DB_PASS for local development. Every pooled session gets
    max_statement_time, so one slow query cannot hold a connection for long.
    """
    global _pool
    with _pool_lock:
        if _pool is None:
            configure()
            seconds = statement_seconds()
            _pool = mariadb.ConnectionPool(
                pool_name="citehop_api",
                pool_size=int(os.getenv("API_DB_POOL_SIZE", "8")),
                pool_reset_connection=True,
                host=os.getenv("DB_HOST", "127.0.0.1"),
                port=int(os.getenv("DB_PORT", "3306")),
                user=os.getenv("API_DB_USER") or os.getenv("DB_USER", "citehop"),
                password=os.getenv("API_DB_PASS") or os.environ["DB_PASS"],
                database=os.getenv("DB_NAME", "citehop"),
                autocommit=True, connect_timeout=3,
                read_timeout=int(seconds) + 2, write_timeout=int(seconds) + 2,
            )
        return _pool


@contextmanager
def pooled():
    """Yield a pooled API connection; it goes back to the pool on exit."""
    connection = api_pool().get_connection()
    try:
        cursor = connection.cursor()
        cursor.execute("SET SESSION max_statement_time = ?", (statement_seconds(),))
        cursor.close()
        yield connection
    finally:
        connection.close()


def graph_driver():
    configure()
    return GraphDatabase.driver(
        os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687"),
        auth=(os.getenv("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"]),
        connection_timeout=3, connection_acquisition_timeout=5,
        max_transaction_retry_time=0,
    )

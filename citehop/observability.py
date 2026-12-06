"""Card #34: search_log rows and JSON logs for the API.

search_log never stores the query. It stores HMAC-SHA256(SEARCH_LOG_KEY, normalized query): a
keyed hash, so short common queries cannot be guessed back from the table by hashing a word
list (M2 decision 1). Without SEARCH_LOG_KEY nothing is logged. A failed log write never fails
the request.

Logs are one JSON object per line on stderr (CITEHOP_LOG_FORMAT=json, the default in the
containers) or plain text. Request lines carry method, path (never the query string), status
and milliseconds.
"""

import hashlib
import hmac
import json
import logging
import os
import re
import sys
import time

SPACE = re.compile(r"\s+")
LOG_SQL = ("INSERT INTO search_log (query_hash, config, n_results, latency_ms) "
           "VALUES (?, ?, ?, ?)")
log = logging.getLogger("citehop.api")


def query_hash(query, key):
    """32-byte keyed hash of the query after trimming, lower-casing and collapsing spaces."""
    if not key:
        raise ValueError("SEARCH_LOG_KEY is empty")
    normalized = SPACE.sub(" ", query).strip().lower()
    return hmac.new(key.encode(), normalized.encode("utf-8"), hashlib.sha256).digest()


def log_search(connection, query, config, n_results, latency_ms, key=None):
    """Insert one search_log row; returns True if written. Never raises."""
    key = key if key is not None else os.getenv("SEARCH_LOG_KEY", "")
    if not key:
        return False
    try:
        cursor = connection.cursor()
        cursor.execute(LOG_SQL, (query_hash(query, key), config, int(n_results),
                                 int(round(latency_ms))))
        connection.commit()
        cursor.close()
        return True
    except Exception as exc:  # logging must not break search
        log.warning("search_log write failed: %s", type(exc).__name__)
        return False


class JsonFormatter(logging.Formatter):
    FIELDS = ("method", "path", "status", "ms", "config", "n_results")

    def format(self, record):
        body = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created))
                + f".{int(record.msecs):03d}Z",
                "level": record.levelname.lower(), "logger": record.name,
                "msg": record.getMessage()}
        for field in self.FIELDS:
            if hasattr(record, field):
                body[field] = getattr(record, field)
        if record.exc_info:
            body["error"] = record.exc_info[0].__name__ if record.exc_info[0] else None
        return json.dumps(body, ensure_ascii=False)


def setup_logging():
    """Configure the citehop loggers once; CITEHOP_LOG_FORMAT=json or text."""
    root = logging.getLogger("citehop")
    if getattr(root, "_citehop_configured", False):
        return
    handler = logging.StreamHandler(sys.stderr)
    if os.getenv("CITEHOP_LOG_FORMAT", "text") == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root.addHandler(handler)
    root.setLevel(os.getenv("CITEHOP_LOG_LEVEL", "INFO"))
    root.propagate = False
    root._citehop_configured = True

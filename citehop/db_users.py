"""Card #33: create or update the read-only database user the API signs in as.

    python -m citehop.db_users            (make db-api-user)

Signs in as root (DB_ROOT_PASSWORD) and makes API_DB_USER (default citehop_api) with
API_DB_PASS: SELECT on DB_NAME, INSERT on DB_NAME.search_log only, and a per-user
MAX_STATEMENT_TIME of API_STATEMENT_SECONDS. Safe to rerun: the user is created if missing, its
password and limit are reset, and grants are idempotent. Names are checked against a strict
pattern and values are bound, so no SQL is built from text.
"""

import os
import re

NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{2,31}$")
SECRET = re.compile(r"^[A-Za-z0-9_.~-]{16,128}$")


def settings():
    from citehop.db import configure, statement_seconds

    configure()
    user = os.getenv("API_DB_USER", "citehop_api")
    password = os.getenv("API_DB_PASS", "")
    database = os.getenv("DB_NAME", "citehop")
    if not NAME.match(user) or not NAME.match(database):
        raise SystemExit("API_DB_USER and DB_NAME must match [A-Za-z][A-Za-z0-9_]{2,31}")
    if not SECRET.match(password):
        raise SystemExit("set API_DB_PASS in .env: 16 to 128 characters of A-Z a-z 0-9 _ . ~ -")
    if user == os.getenv("DB_USER", "citehop"):
        raise SystemExit("API_DB_USER must differ from DB_USER (the loader account)")
    return user, password, database, statement_seconds()


def statements(user, database):
    """(sql, needs_password) in order. Identifiers come only from the validated names."""
    quoted_user = "'" + user + "'@'%'"
    quoted_db = "`" + database + "`"
    return [
        ("CREATE USER IF NOT EXISTS " + quoted_user + " IDENTIFIED BY ?", True),
        ("ALTER USER " + quoted_user + " IDENTIFIED BY ?", True),
        ("ALTER USER " + quoted_user + " WITH MAX_STATEMENT_TIME ?", False),
        ("GRANT SELECT ON " + quoted_db + ".* TO " + quoted_user, False),
        ("GRANT INSERT ON " + quoted_db + ".search_log TO " + quoted_user, False),
    ]


def main():
    import mariadb

    user, password, database, seconds = settings()
    connection = mariadb.connect(host=os.getenv("DB_HOST", "127.0.0.1"),
                                 port=int(os.getenv("DB_PORT", "3306")), user="root",
                                 password=os.environ["DB_ROOT_PASSWORD"], connect_timeout=3)
    try:
        cursor = connection.cursor()
        for sql, needs_password in statements(user, database):
            if needs_password:
                cursor.execute(sql, (password,))
            elif "?" in sql:
                cursor.execute(sql, (seconds,))
            else:
                cursor.execute(sql)
        cursor.execute("SHOW GRANTS FOR " + "'" + user + "'@'%'")
        for (grant,) in cursor.fetchall():
            print(re.sub(r"PASSWORD '[^']*'", "PASSWORD '***'", grant))
    finally:
        connection.close()
    print("OK")


if __name__ == "__main__":
    main()

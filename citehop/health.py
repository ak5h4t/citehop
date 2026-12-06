"""Read-only readiness probes, with redacted failures."""
from citehop.db import connect


def maria_ready():
    with connect() as connection:
        cursor = connection.cursor()
        cursor.execute("SELECT 1")
        return cursor.fetchone()[0] == 1


def service_status():
    result = {}
    for name, probe in (("mariadb", maria_ready),):
        try:
            result[name] = "ready" if probe() else "unavailable"
        except Exception:
            result[name] = "unavailable"
    return result

"""Card #9: download LitSearch at a pinned revision and print its real fields.

    python scripts/inspect_litsearch.py

Files land in data/raw/litsearch/<revision>/ (gitignored). A rerun reuses them when their
size matches the Hub metadata. Only the `query` and `corpus_clean` configs are fetched;
`corpus_s2orc` (full text) is not needed. Record what this prints in data/NOTES.md.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from citehop.litsearch import (  # noqa: E402
    REPO_ID,
    REVISION,
    download,
    download_years,
    read_table,
    years,
)


def preview(value):
    if isinstance(value, str):
        return value[:160]
    if isinstance(value, list):
        return value[:8] + (["..."] if len(value) > 8 else [])
    return value


def main():
    paths = download(log=print)
    print(f"\n{REPO_ID} @ {REVISION}")
    for name in ("query", "corpus_clean"):
        table = read_table(name, paths=paths)
        print(f"\n=== {name}: {table.num_rows} rows ===")
        print(table.schema)
        for row in table.slice(0, 2).to_pylist():
            print({key: preview(value) for key, value in row.items()})
    download_years(log=print)
    known = [year for year in years().values() if year is not None]
    print(f"\n=== corpus_s2orc years: {len(known)} known, range {min(known)} to {max(known)} ===")
    print("\nNow fill data/NOTES.md (card #9).")


if __name__ == "__main__":
    main()

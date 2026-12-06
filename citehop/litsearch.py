"""LitSearch download cache and readers (cards #9, #10, #12).

The dataset is pinned to one Hugging Face commit. Files are checked against the Hub's recorded
size and SHA-256 (LFS) before use, so a partial or swapped file is never loaded. Field names
come from data/NOTES.md; the constants below repeat them in one place for the loaders.
"""

import hashlib
from pathlib import Path

REPO_ID = "princeton-nlp/LitSearch"
REVISION = "9573fb284a1026c998df47024b888a163f0f0e25"
CONFIGS = ("query", "corpus_clean")
DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "litsearch"

# Field names recorded in data/NOTES.md (card #9). Change them there first.
CORPUS_ID, CORPUS_TITLE, CORPUS_ABSTRACT, CORPUS_CITATIONS = (
    "corpusid", "title", "abstract", "citations")
QUERY_TEXT, QUERY_SET, QUERY_SPECIFICITY, QUERY_QUALITY, QUERY_IDS = (
    "query", "query_set", "specificity", "quality", "corpusids")


def _sha256(path, chunk=1 << 20):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(chunk):
            digest.update(block)
    return digest.hexdigest()


def download(configs=CONFIGS, root=DATA_DIR, log=lambda message: None):
    """Fetch the parquet shards for `configs` at REVISION; return {config: [paths]}."""
    from huggingface_hub import HfApi, hf_hub_download

    info = HfApi().dataset_info(REPO_ID, revision=REVISION, files_metadata=True)
    if info.sha != REVISION:
        raise RuntimeError(f"Hub returned revision {info.sha}, expected {REVISION}")
    target = Path(root) / REVISION
    paths = {}
    for config in configs:
        files = sorted((s for s in info.siblings if s.rfilename.startswith(f"{config}/")),
                       key=lambda s: s.rfilename)
        if not files:
            raise RuntimeError(f"no files for config {config!r} at {REVISION}")
        paths[config] = []
        for sibling in files:
            path = target / sibling.rfilename
            expected = sibling.lfs.sha256 if sibling.lfs else None
            if not (path.exists() and path.stat().st_size == sibling.size):
                log(f"download {sibling.rfilename} ({sibling.size / 1e6:.0f} MB)")
                hf_hub_download(REPO_ID, sibling.rfilename, repo_type="dataset",
                                revision=REVISION, local_dir=target)
            if expected and _sha256(path) != expected:
                raise RuntimeError(f"{path} does not match its SHA-256; delete it and rerun")
            paths[config].append(path)
    return paths


YEARS_FILE = "s2orc_years.parquet"


def download_years(root=DATA_DIR, log=lambda message: None):
    """corpusid and year from corpus_s2orc, read column-wise over HTTP (about 1 minute).

    corpus_clean has no year. Only two columns of the 1.6 GB S2ORC shards are read, and the
    result is cached as one small parquet file next to the other shards.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq
    from huggingface_hub import HfApi, HfFileSystem

    path = Path(root) / REVISION / YEARS_FILE
    if path.exists():
        return path
    info = HfApi().dataset_info(REPO_ID, revision=REVISION)
    names = sorted(s.rfilename for s in info.siblings if s.rfilename.startswith("corpus_s2orc/"))
    fs, tables = HfFileSystem(), []
    for name in names:
        log(f"read corpusid, year from {name}")
        with fs.open(f"datasets/{REPO_ID}@{REVISION}/{name}") as handle:
            tables.append(pq.read_table(handle, columns=["corpusid", "year"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.concat_tables(tables), path)
    return path


def years():
    """{corpusid: year or None} from the cached S2ORC year file."""
    import pyarrow.parquet as pq

    path = DATA_DIR / REVISION / YEARS_FILE
    if not path.exists():
        raise FileNotFoundError("S2ORC years are not cached; run make inspect")
    table = pq.read_table(path)
    return {cid: (int(year) if year is not None else None) for cid, year in
            zip(table.column("corpusid").to_pylist(), table.column("year").to_pylist(),
                strict=True)}


def local_paths(config, root=DATA_DIR):
    """Cached shard paths for one config, without network access."""
    paths = sorted((Path(root) / REVISION / config).glob("*.parquet"))
    if not paths:
        raise FileNotFoundError(f"LitSearch {config!r} is not downloaded; run make inspect")
    return paths


def read_table(config, columns=None, paths=None):
    """One pyarrow Table for a config, reading only `columns` when given."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    files = (paths or {}).get(config) or local_paths(config)
    return pa.concat_tables(pq.read_table(path, columns=columns) for path in files)

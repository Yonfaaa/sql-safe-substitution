"""Regenerate the complete sets of DuckDB's TPC-derived analytical queries."""

import argparse
import hashlib
import importlib.metadata as meta
import json
from pathlib import Path

import _duckdb
import duckdb


HERE = Path(__file__).resolve().parent
VERSION = "1.4.4"
SOURCES = {"tpch": ("dbgen", 22, 8), "tpcds": ("dsdgen", 99, 24)}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def generate(suite, out, scale):
    command, n, tables = SOURCES[suite]
    out.mkdir(exist_ok=True, parents=True)
    ext = meta.distribution("duckdb_extension_" + suite)
    if duckdb.__version__ != VERSION or ext.version != VERSION:
        raise ValueError("Install the pinned DuckDB and extensions first")
    path = next(f for f in ext.files if f.name == f"{suite}.duckdb_extension").locate()
    db = duckdb.connect(config={"threads": 1})
    db.execute(f"LOAD '{path}'")
    ver = db.execute("PRAGMA version").fetchone()
    manifest = {
        "suite": suite, "duckdb_version": ver[0], "source_id": ver[1],
        "engine_sha256": digest(Path(_duckdb.__file__)),
        "extension_sha256": digest(path), "scale_factor": scale, "threads": 1,
    }
    raw = out / "raw"
    dest = out / "queries"
    raw.mkdir(exist_ok=True)
    dest.mkdir(exist_ok=True)
    queries = db.execute(f"SELECT * FROM {suite}_queries() ORDER BY query_nr").fetchall()
    if [i for i, _ in queries] != list(range(1, n + 1)):
        raise ValueError(f"Unexpected {suite} template numbers")
    qrows = []
    for i, src in queries:
        name = f"{i:03}.sql"
        (raw / name).write_bytes(src.encode())
        (dest / name).write_bytes(src.encode())
        qrows.append(dict(number=i, source=digest(raw / name), postgres=digest(dest / name)))
    manifest["queries"] = qrows
    db.execute(f"CALL {command}(sf={scale})")
    ddl = db.execute("SELECT table_name, sql FROM duckdb_tables() ORDER BY 1").fetchall()
    if len(ddl) != tables:
        raise ValueError(f"Unexpected {suite} table count")
    trows = []
    cmds = [r"\set ON_ERROR_STOP on", "BEGIN;", "SET LOCAL DateStyle = 'ISO, YMD';"]
    for table, sql in ddl:
        csv = out / f"{table}.csv"
        target = str(csv).replace("'", "''")
        count = db.execute(f"COPY {table} TO '{target}' (FORMAT CSV, HEADER FALSE)").fetchone()[0]
        print(suite, table, count, flush=True)
        cmds.extend((sql, rf"\copy {table} FROM '{csv.name}' WITH (FORMAT csv)"))
        trows.append(dict(table=table, rows=count, sha256=digest(csv)))
    cmds.extend(("COMMIT;", "ANALYZE;"))
    load = out / "load.sql"
    load.write_bytes(("\n".join(cmds) + "\n").encode())
    manifest.update(tables=trows, load=digest(load))
    db.close()
    (out / "manifest.json").write_bytes((json.dumps(manifest, indent=2) + "\n").encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=HERE / "data")
    parser.add_argument("--scale", choices=["0.1", "1"], default="0.1")
    parser.add_argument("--suite", choices=list(SOURCES))
    args = parser.parse_args()
    for suite in [args.suite] if args.suite else SOURCES:
        generate(suite, args.data / suite, args.scale)


if __name__ == "__main__":
    main()

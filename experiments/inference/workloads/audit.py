"""Check every input hash and archive the standalone PostgreSQL smoke runs."""

import argparse
import csv
import gzip
import hashlib
import json
import re
from pathlib import Path

import pgexercises


HERE = Path(__file__).resolve().parent
INPUTS = {"tpch": (22, 8, "0.1"), "tpcds": (99, 24, "0.1"), "sf1/tpcds": (99, 24, "1"),
          "pgexercises": (62, 3, None)}
RUNS = {"stock": ["tpch", "tpcds"], "indexed": ["tpch", "tpcds"], "indexed1": ["sf1/tpcds"],
        "exercises": ["pgexercises"]}


def check(condition, detail):
    if not condition:
        raise ValueError(detail)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inputs(path, expected):
    n, tables, scale = expected
    doc = json.loads((path / "manifest.json").read_bytes())
    check(doc["suite"] == path.name and doc.get("scale_factor") == scale, path)
    check(doc["load"] == sha(path / "load.sql"), path)
    check(len({t["table"] for t in doc["tables"]}) == len(doc["tables"]) == tables, path)
    if path.name == "pgexercises":
        check(sha(path.parent / "pgexercises.zip") == doc["sha256"] == pgexercises.DIGEST, path)
        check(len(doc["excluded_writes"]) == 9 and len(doc["queries"]) == 62, path)
    else:
        check(doc["duckdb_version"] == "v1.4.4" and doc["source_id"] == "6ddac802ff", path)
        for t in doc["tables"]:
            data = path / (t["table"] + ".csv")
            check(t["rows"] > 0 and t["sha256"] == sha(data), data)
    check([q["number"] for q in doc["queries"]] == list(range(1, n + 1)), path)
    for q in doc["queries"]:
        name = f"{q['number']:03}.sql"
        query = path / "queries" / name
        check(q["postgres"] == sha(query), name)
        stripped = query.read_text(encoding="utf8").strip().rstrip(";")
        q["statement"] = hashlib.sha256(stripped.encode()).hexdigest()
        if path.name != "pgexercises":
            check(q["source"] == q["postgres"] == sha(path / "raw" / name), name)
    print(path, sum(t["rows"] for t in doc["tables"]), "table rows")
    return doc


def results(path, directories):
    with (path / "runs.tsv").open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    names = [(Path(d).name, f"{i:03}") for d in directories for i in range(1, INPUTS[d][0] + 1)]
    check([(r["suite"], r["query"]) for r in rows] == names, path)
    for r in rows:
        stem = f"{r['suite']}-{r['query']}"
        plan = path / (stem + ".json.gz")
        if r["status"] == "ok":
            check(int(r["rows"]) >= 0 and re.fullmatch("[0-9a-f]{64}", r["bag_sha256"]), stem)
        else:
            check(r["rows"] == "NA" and r["bag_sha256"] == "NA", stem)
            r["error"] = (path / (stem + ".err")).read_text().strip()
        if plan.exists():
            doc = gzip.decompress(plan.read_bytes())
            check(json.loads(doc)[0]["Plan"]["Node Type"], plan)
            r["plan_sha256"] = hashlib.sha256(doc).hexdigest()
        else:
            check(r["status"] != "ok", stem)
    ok = [r for r in rows if r["status"] == "ok"]
    print(path, "ok", len(ok), "nonempty", sum(int(r["rows"]) > 0 for r in ok))
    return {"environment": (path / "environment.txt").read_text().splitlines(), "runs": rows}


def check_planner(frozen, results):
    for suite, source in frozen["inputs"].items():
        file = results / (suite.replace("/", "_") + ".jsonl")
        expected = [(f"{q['number']:03}", q["statement"]) for q in source["queries"]]
        rows = [json.loads(line) for line in file.read_bytes().splitlines()]
        actual = [(r["id"], r["sql"]) for r in rows]
        check(actual == expected, f"Template mismatch in {file}")
        print(suite, "matching planner inputs", len(rows))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=HERE / "data")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--inputs-only", action="store_true")
    parser.add_argument("--planner", type=Path, help="Compare planner input hashes offline")
    args = parser.parse_args()
    if args.planner:
        check_planner(json.loads((HERE / "stock.json").read_bytes()), args.planner)
        return
    sources = {d: inputs(args.data / d, params) for d, params in INPUTS.items()}
    check(sources["tpcds"]["queries"] == sources["sf1/tpcds"]["queries"], "DS templates")
    doc = {"inputs": sources}
    if not args.inputs_only:
        doc["observations"] = {d: results(args.data / d, dirs) for d, dirs in RUNS.items()}
    if args.output:
        args.output.write_bytes((json.dumps(doc, indent=2) + "\n").encode())
    else:
        frozen = json.loads((HERE / "stock.json").read_bytes())
        for key, value in doc.items():
            check(frozen[key] == value, key)


if __name__ == "__main__":
    main()

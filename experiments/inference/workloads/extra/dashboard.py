"""Extract and bind the raw SQL slots of all six pg_profile dashboards."""

import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path
from urllib.request import urlopen


HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
COMMIT = "0e80bd0251cf1603b72504dc693f78382563495f"
BASE = f"https://codeload.github.com/zubkov-andrei/pg_profile/zip/{COMMIT}"
RELEASE = "https://github.com/zubkov-andrei/pg_profile/releases/download/4.16/pg_profile--4.16.tar.gz"
ARCHIVE_HASH = "6ca5db49e2595646c4fe185200e92a84b25a9f92d3a90ba9414f9e1b28a8d18f"
RELEASE_HASH = "7c415215681521a2fdbdbe4621add054f9f3f1ce4bd22e7aa7ef7a838de2385f"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fetch(filename, url, expected):
    path = DATA / filename
    if path.exists():
        raw = path.read_bytes()
    else:
        with urlopen(url, timeout=90) as response:
            raw = response.read()
    if sha(raw) != expected:
        raise ValueError(f"Unexpected digest for {filename}")
    if not path.exists():
        path.write_bytes(raw)
    return raw


def raw_slots(item, path=()):
    if isinstance(item, dict):
        if "rawSql" in item:
            yield {"slot": list(path) + ["rawSql"], "raw": item["rawSql"]}
        for key, value in item.items():
            yield from raw_slots(value, path + (key,))
    if isinstance(item, list):
        for i, value in enumerate(item):
            yield from raw_slots(value, path + (i,))


def extract():
    archive = fetch("profile.zip", BASE, ARCHIVE_HASH)
    rows = []
    prefix = f"pg_profile-{COMMIT}/"
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        (HERE / "LICENSE.pg_profile").write_bytes(z.read(prefix + "LICENSE"))
        files = sorted(f for f in z.namelist() if f.startswith(prefix + "grafana/") and f.endswith(".json"))
        for f in files:
            raw = z.read(f)
            for record in raw_slots(json.loads(raw)):
                rows.append(dict(id=f"{len(rows)+1:03}", source=f[len(prefix):],
                                 source_sha256=sha(raw), **record))
    if len(files) != 6 or len(rows) != 163 or len({r["raw"] for r in rows}) != 104:
        raise ValueError("Dashboard inventory changed")
    return rows


def bind(sql, start, end, times):
    # The dashboard chooses the last sample strictly before each boundary.
    def boundary(i):
        moment = times[i] + dt.timedelta(milliseconds=500)
        return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    a = boundary(start)
    b = boundary(end)
    replacements = {
        "$__timeFilter(smpe.sample_time)": f"smpe.sample_time BETWEEN '{a}' AND '{b}'",
        "$__timeFrom()": f"'{a}'",
        "$__timeTo()": f"'{b}'",
        "${__from:date:iso}": a,
        "${__to:date:iso}": b,
        "${profile_servers}": "1",
        "$profile_servers": "1",
        "$startid": str(start),
        "$endid": str(end),
        "${database}": "",
        "${usename}": "",
        "${app}": "",
        "${host}": "",
        "${we_types:singlequote}": "'IO'",
    }
    for macro, value in replacements.items():
        sql = sql.replace(macro, value)
    if "$" in sql or not re.match(r"\s*(SELECT|WITH)\b", sql, re.I):
        raise ValueError(sql)
    return sql


def prepare(load, queries, output):
    target = output / "profile"
    target.mkdir(parents=True, exist_ok=True)
    (target / "load.sql").write_bytes(load)
    text = load.decode()
    rows = text.split("COPY samples FROM stdin;\n")[1].split("\\.\n")[0].splitlines()
    times = {}
    for line in rows:
        server, i, ts = line.split("\t")
        if server != "1":
            raise ValueError("Multiple servers")
        times[int(i)] = dt.datetime.fromisoformat(ts)
    if set(times) != set(range(1, 202)) or any(times[i] >= times[i+1] for i in range(1, 201)):
        raise ValueError("Invalid sample times")
    manifest = {"load": sha(load), "server": 1, "slots": []}
    for name, start in [("profile", 1), ("narrow", 181)]:
        qdir = output / name / "queries"
        qdir.mkdir(parents=True, exist_ok=True)
        for i, row in enumerate(queries):
            sql = bind(row["raw"], start, 201, times)
            (qdir / f"{row['id']}.sql").write_bytes(sql.encode())
            if name == "profile":
                manifest["slots"].append({"id": row["id"], "source": row["source"],
                                          "slot": row["slot"], "raw": sha(row["raw"].encode())})
            manifest["slots"][i][name] = sha(sql.strip().rstrip(";").encode())
    return manifest


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--download", action="store_true", help="Fetch pinned release and source")
    p.add_argument("--snapshot", type=Path, help="Export archive from a newly sampled fixture")
    p.add_argument("--output", type=Path, default=DATA)
    p.add_argument("--planner", type=Path, help="Check the main planner's statement hashes")
    args = p.parse_args()
    DATA.mkdir(exist_ok=True)
    if args.download:
        fetch("pg_profile.tar.gz", RELEASE, RELEASE_HASH)
        fetch("profile.zip", BASE, ARCHIVE_HASH)
        return
    if args.snapshot:
        slots = extract()
        load = args.snapshot.read_bytes()
        (HERE / "slots.json.gz").write_bytes(gzip.compress(json.dumps(slots).encode(), mtime=0))
        (HERE / "snapshot.sql.gz").write_bytes(gzip.compress(load, mtime=0))
        manifest = prepare(load, slots, args.output)
        (HERE / "manifest.json").write_bytes((json.dumps(manifest, indent=2) + "\n").encode())
    else:
        slots = json.loads(gzip.decompress((HERE / "slots.json.gz").read_bytes()))
        load = gzip.decompress((HERE / "snapshot.sql.gz").read_bytes())
        manifest = prepare(load, slots, args.output)
        if manifest != json.loads((HERE / "manifest.json").read_bytes()):
            raise ValueError("Unexpected snapshot or dashboard query")
    print(len(slots), "slots,", len(set(q["raw"] for q in slots)), "source strings")
    if args.planner:
        for name in ("profile", "narrow"):
            rows = [json.loads(line) for line in (args.planner / f"{name}.jsonl").read_bytes().splitlines()]
            if [(r["id"], r["sql"]) for r in rows] != [(r["id"], r[name]) for r in manifest["slots"]]:
                raise ValueError(name)
            print(name, "matched", len(rows), "planner records")


if __name__ == "__main__":
    main()

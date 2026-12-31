"""Fetch the official PGExercises archive and use every read-only answer."""

import argparse
import hashlib
import io
import json
import re
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
COMMIT = "c226557fd393c6c977d4ec398caa5a4cec2089c4"
SOURCE = f"https://codeload.github.com/AlisdairO/pgexercises/zip/{COMMIT}"
DIGEST = "2ca89ecdebd25431f2a95209d6ca92c2009a00d4e0115b668a2165ccb1c8bc23"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def prepare(data):
    data.mkdir(parents=True, exist_ok=True)
    cache = data / "pgexercises.zip"
    if cache.exists():
        payload = cache.read_bytes()
    else:
        with urlopen(SOURCE, timeout=90) as response:
            payload = response.read()
    if sha(payload) != DIGEST:
        raise ValueError("PGExercises source archive does not match the pinned digest")
    if not cache.exists():
        cache.write_bytes(payload)
    out = data / "pgexercises"
    dest = out / "queries"
    dest.mkdir(exist_ok=True, parents=True)
    with ZipFile(io.BytesIO(payload)) as package:
        prefix = f"pgexercises-{COMMIT}/"
        (out / "LICENSE").write_bytes(package.read(prefix + "LICENSE"))
        names = sorted(x[len(prefix):] for x in package.namelist()
                       if x.startswith(prefix + "questions/") and x.endswith(".ex"))
        qrows = []
        skip = []
        for name in names:
            if name.startswith("questions/updates/"):
                skip.append(name)
                continue
            src = package.read(prefix + name)
            fields = re.findall(rb"\|QUERY\|(.*?)\|ANSWER\|", src, re.S)
            if len(fields) != 1 or not re.match(rb"\s*(select|with)\b", fields[0], re.I):
                raise ValueError(name)
            number = len(qrows) + 1
            (dest / f"{number:03}.sql").write_bytes(fields[0])
            qrows.append(dict(number=number, path=name, exercise=sha(src), postgres=sha(fields[0])))
        if len(qrows) != 62 or len(skip) != 9:
            raise ValueError("Unexpected exercise count")

        def db(part):
            return package.read(prefix + f"database/clubdata-{part}.sql").decode()

        def clean(script):
            return "\n".join(line for line in script.splitlines()
                             if not line.lower().startswith(("grant ", "alter database ",
                                                             "set default_with_oids")))

        sql = [r"\set ON_ERROR_STOP on", "BEGIN;", clean(db("schemaonly"))]
        tables = []
        for table in ("members", "facilities", "bookings"):
            rows = db(table).splitlines()
            if rows[0].startswith("COPY "):
                sql.append(rows.pop(0))
            else:
                sql.append(f"COPY {table} FROM stdin;")
            sql.extend(rows)
            sql.append(r"\.")
            tables.append(dict(table=table, rows=len(rows), sha256=sha(db(table).encode())))
        sql.extend((clean(db("finalise")), "COMMIT;"))
        load = ("\n".join(sql) + "\n").encode()
        (out / "load.sql").write_bytes(load)
        manifest = dict(suite="pgexercises", archive=SOURCE, sha256=DIGEST, load=sha(load),
                        queries=qrows, excluded_writes=skip, tables=tables)
        (out / "manifest.json").write_bytes((json.dumps(manifest, indent=2) + "\n").encode())
        print(f"Extracted {len(qrows)} queries and {sum(t['rows'] for t in tables)} table rows")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=HERE / "data")
    prepare(parser.parse_args().data)

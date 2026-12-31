"""Trace PostgreSQL regression scripts on a private cluster with JSON logging."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from run import digest, installcheck, save
from compare import compare, MODES


def extract(logdir, target, mode, summary):
    sessions, queries, events = {}, {}, []
    for path in sorted(logdir.glob("*.json")):
        with path.open("rb") as log:
            for line in log:
                if b'"obs ' not in line:
                    continue
                row = json.loads(line.decode("utf8", errors="replace"))
                if row["error_severity"] != "NOTICE" or not row["message"].startswith("obs "):
                    continue
                app = row.get("application_name", "")
                test = app.removeprefix("pg_regress/")
                if not test or "statement" not in row:
                    raise RuntimeError(f"unattributed {row['message']} from {app}")
                # Preserve literal bytes and spacing inside SQL expressions.
                text = row["statement"].strip().replace("\r\n", "\n")
                key = hashlib.sha256(text.encode()).hexdigest()
                queries[key] = text
                session = sessions.setdefault((row["session_id"], row["pid"]), len(sessions) + 1)
                _, site, allowed, visits, joint, detail = row["message"].split()
                events.append([test, session, row["line_num"], key, site, int(allowed),
                               int(visits), int(joint), detail])
    if not events:
        raise RuntimeError("trace contains no decisions")
    save(target / f"{mode}.json", {
        "mode": mode, "tests": summary["tests"], "schedule_sha256": summary["schedule_sha256"],
        "binary_sha256": summary["binary_sha256"], "sessions": len(sessions),
        "events": len(events), "statements": len(queries),
    })
    with (target / f"{mode}.jsonl").open("w") as file:
        for event in events:
            file.write(json.dumps(event, separators=(",", ":")) + "\n")
    return queries, Counter((row[4], row[5]) for row in events)


def collect(build, mode, target):
    src = build / "src/src/test/regress"
    bindir = build / "binroot/bin"
    sudo = [shutil.which("gosu") or "su-exec", "postgres"] if os.getuid() == 0 else []
    with tempfile.TemporaryDirectory(prefix="tracecg-", dir="/tmp") as path:
        work = Path(path)
        if sudo:
            shutil.chown(work, user="postgres")
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        env.update(HOME=path, LC_ALL="C", TZ="UTC", PGHOST=path, PGPORT="56794",
                   PGUSER="postgres", PATH=f"{bindir}:{env['PATH']}",
                   LD_LIBRARY_PATH=str(build / "binroot/lib"))

        def run(*cmd, check=True):
            result = subprocess.run([*sudo, *cmd], cwd=work, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT)
            if check and result.returncode:
                raise RuntimeError(result.stdout.decode(errors="replace"))
            return result

        run(bindir / "initdb", "-D", "data", "-U", "postgres", "-A", "trust", "-E", "UTF8",
            "--locale=C", "--no-sync")
        pgctl = (bindir / "pg_ctl", "-D", "data", "-w")
        opts = (f"-k {path} -p 56794 -c listen_addresses='' -c logging_collector=on "
                "-c log_destination=jsonlog -c log_min_messages=notice "
                "-c log_min_error_statement=notice -c log_rotation_age=0 -c log_rotation_size=0 "
                f"-c congru.mode={mode} -c congru.trace=on")
        run(*pgctl, "-l", "postmaster.log", "-o", opts, "start")
        try:
            env["PGOPTIONS"] = f"-c congru.mode={mode} -c congru.trace=on"
            installcheck(run, src, bindir, work, work, dict(mode=mode, binary_sha256=digest(bindir / "postgres")))
        finally:
            run(*pgctl, "-m", "fast", "stop")
        return extract(work / "data/log", target, mode, json.loads((work / "regression.json").read_text()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, default=Path(os.getenv("LAB", "/tmp/obs")))
    parser.add_argument("--out", type=Path, default=HERE / "results")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    statements = {}
    for mode in MODES:
        sql, counts = collect(args.lab.resolve() / "inferred", mode, args.out)
        print(mode, len(sql), counts, flush=True)
        statements.update(sql)
    src = args.lab / "inferred/src/src/test/regress/sql"
    save(args.out / "summary.json", compare(args.out, src, statements))

"""Run upstream PostgreSQL tests and published examples in a private cluster."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
MODES = ("stock", "full", "single", "uniform", "off")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2) + "\n")


def public_cases(run, psql, out, config):
    sql, oracle = HERE / "public.sql", HERE / "public.json"
    setup, *items = re.split(r"^-- case ([\w.-]+)\n", sql.read_text(), flags=re.M)
    queries = list(zip(items[::2], items[1::2]))
    cases = json.loads(oracle.read_text())
    if [key for key, _ in queries] != list(cases):
        raise RuntimeError("Mismatched or duplicate public case identifiers")
    script = ["BEGIN;", setup]
    for key, query in queries:
        script.extend([rf"\echo CASE {key}", query, r"\echo PLAN",
                       "EXPLAIN (FORMAT JSON, COSTS OFF)", query, r"\echo ENDCASE"])
    script.append("ROLLBACK;")
    raw = run(*psql, input=("\n".join(script) + "\n").encode()).stdout.decode()
    if raw.count("ENDCASE\n") != len(cases):
        raise RuntimeError(f"Unexpected number of case results\n{raw}")
    for key, spec in cases.items():
        rows, plan = raw.split(f"CASE {key}\n", 1)[1].split("ENDCASE\n", 1)[0].split("PLAN\n")
        spec["rows"] = rows.splitlines()
        spec["valid"] = spec["rows"] in spec["allowed"]
        spec["plan"] = json.loads(plan)[0]["Plan"]
    failures = [key for key, spec in cases.items() if not spec["valid"]]
    save(out / "public.json", dict(config, sql_sha256=digest(sql), oracle_sha256=digest(oracle),
                                   cases=cases, failures=failures))
    print(f"{config['mode']} outside the allowed set {len(failures)}/{len(cases)} {failures}")


def installcheck(run, src, bindir, work, out, config):
    # Equivalent to src/test/regress/GNUmakefile's serial installcheck target.
    schedule = src / "parallel_schedule"
    names = [name for line in schedule.read_text().splitlines()
             if line.startswith("test:") for name in line.split()[1:]]
    cmd = [src / "pg_regress", f"--inputdir={src}", f"--bindir={bindir}",
           f"--dlpath={src}", "--max-concurrent-tests=20",
           f"--schedule={schedule}", "--max-connections=1"]
    trial = run(*cmd, check=False)
    (out / "schedule.tap").write_bytes(trial.stdout)
    diffs = work / "regression.diffs"
    data = diffs.read_bytes() if diffs.exists() else b""
    (out / "regression.diffs").write_bytes(data)
    rows = re.findall(rb"^(not ok|ok)\s+(\d+)\s+(?:[-+]\s+)?(\S+)", trial.stdout, re.M)
    if (trial.returncode not in (0, 1) or
            [int(r[1]) for r in rows] != list(range(1, len(names) + 1)) or
            [r[2].decode() for r in rows] != names):
        raise RuntimeError(f"Incomplete schedule ({len(rows)}/{len(names)}). See {out}/schedule.tap")
    failed = [name.decode() for status, _, name in rows if status == b"not ok"]
    if bool(failed) != bool(trial.returncode) or bool(failed) != bool(data):
        raise RuntimeError("Inconsistent pg_regress exit status or difference log")
    with (out / "tests.csv").open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["id", "name", "status", "sql_sha256", "output_sha256"])
        for n, name in enumerate(names, 1):
            writer.writerow([n, name, "diff" if name in failed else "pass",
                             digest(src / "sql" / f"{name}.sql"),
                             digest(work / "results" / f"{name}.out")])
    expected = hashlib.sha256()
    for path in sorted((src / "expected").glob("*.out")):
        expected.update((path.name + " " + digest(path) + "\n").encode())
    report = dict(config, schedule_sha256=digest(schedule), expected_sha256=expected.hexdigest(),
                  runner_sha256=digest(src / "pg_regress"), status=trial.returncode,
                  tests=len(names), passed=len(names) - len(failed), differences=failed)
    save(out / "regression.json", report)
    print(f"{config['mode']} passed {report['passed']}/{len(names)}, differences {failed}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("--out", type=Path, default=HERE / "results")
    parser.add_argument("--lab", type=Path, default=Path(os.environ.get("LAB", "/tmp/obs")))
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--public-only", action="store_true")
    scope.add_argument("--regression-only", action="store_true")
    args = parser.parse_args()
    build = args.lab.resolve() / ("stock" if args.mode == "stock" else "inferred")
    src = build / "src/src/test/regress"
    bindir = build / "binroot/bin"
    out = args.out.resolve() / args.mode
    out.mkdir(exist_ok=True, parents=True)
    privilege = []
    if os.getuid() == 0:
        privilege = [shutil.which("gosu") or "su-exec", "postgres"]
    with tempfile.TemporaryDirectory(prefix="regcg-", dir="/tmp") as path:
        work = Path(path)
        if privilege:
            shutil.chown(work, user="postgres")
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        env.update(HOME=path, LC_ALL="C", TZ="UTC", PGHOST=path, PGPORT="56795",
                   PGUSER="postgres", PATH=f"{bindir}:{env['PATH']}",
                   LD_LIBRARY_PATH=str(build / "binroot/lib"))

        def run(*cmd, check=True, input=None):
            trial = subprocess.run([*privilege, *cmd], cwd=work, env=env, input=input,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if check and trial.returncode:
                raise RuntimeError(f"{cmd} exited {trial.returncode}\n"
                                   f"{trial.stdout.decode(errors='replace')}")
            return trial

        run(bindir / "initdb", "-D", "data", "-U", "postgres", "-A", "trust", "-E", "UTF8",
            "--locale=C", "--no-sync")
        pgctl = (bindir / "pg_ctl", "-D", "data", "-w")
        opts = f"-k {path} -p 56795 -c listen_addresses='' -c max_connections=100"
        run(*pgctl, "-l", "postmaster.log", "-o", opts, "start")
        try:
            if args.mode != "stock":
                env["PGOPTIONS"] = f"-c congru.mode={args.mode}"
            psql = (bindir / "psql", "-X", "-v", "ON_ERROR_STOP=1", "-qAt", "-d", "postgres")
            version = run(*psql, "-c", "SHOW server_version").stdout.decode().strip()
            if not version.startswith("18.6"):
                raise RuntimeError(f"Expected PostgreSQL 18.6, found {version}")
            if args.mode != "stock":
                actual = run(*psql, "-c", "SHOW congru.mode").stdout.decode().strip()
                if actual != args.mode:
                    raise RuntimeError(f"Expected {args.mode}, saw {actual}")
            config = dict(mode=args.mode, version=version, binary_sha256=digest(bindir / "postgres"),
                          pgoptions=env.get("PGOPTIONS", ""), locale="C", encoding="UTF8")
            if not args.public_only:
                installcheck(run, src, bindir, work, out, config)
            if not args.regression_only:
                public_cases(run, psql, out, config)
        finally:
            run(*pgctl, "-m", "fast", "stop")


if __name__ == "__main__":
    main()

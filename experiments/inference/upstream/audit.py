"""Recheck archived regression differences and published examples offline."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent


def require(test, description):
    if not test:
        raise ValueError(description)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def plan_diffs(path):
    """Require both sides of every edit to lie inside a complete EXPLAIN result."""
    result = {}
    prefix, *blocks = re.split("^diff -U3 ", path.read_text(), flags=re.M)
    require(not prefix, f"{path}: unknown difference format")
    for block in blocks:
        name = Path(block.split()[0]).name.removesuffix(".out")
        hunks = re.split("^@@ [^\n]+\n", block, flags=re.M)[1:]
        require(hunks and name not in result, f"{path}: unexpected file {name}")
        for hunk in hunks:
            raw = hunk.splitlines()
            has_header = any(x and x[0] in (" ", "+", "-") and x[1:].strip() == "QUERY PLAN" for x in raw)
            if has_header:
                for sign in "+-":
                    lines = [x for x in raw if x and x[0] in (" ", sign)]
                    spans = []
                    i = 0
                    while i < len(lines):
                        if lines[i][1:].strip() == "QUERY PLAN":
                            header = i
                            require(header + 1 < len(lines) and set(lines[header + 1][1:]) == {"-"}, name)
                            footer = next(j for j in range(header + 2, len(lines))
                                          if re.fullmatch(r"\(\d+ rows?\)", lines[j][1:]))
                            require(lines[footer][1:].split()[0] == "(" + str(footer - header - 2), name)
                            spans.append((header, footer))
                            i = footer + 1
                        else:
                            i += 1
                    require(spans, f"{name}: no plan block")
                    require(all(any(h <= k <= f for h, f in spans)
                                for k, x in enumerate(lines) if x[0] == sign),
                            f"{name}: nonplan edit")
            else:
                # Partial -U3 tail of a single EXPLAIN block, or a check_estimated_rows()
                # planner cardinality estimate where actual row count is unchanged.
                if name == "stats_ext" and any("check_estimated_rows(" in x for x in raw):
                    minus_rows = [x[1:] for x in raw if x.startswith("-")]
                    plus_rows = [x[1:] for x in raw if x.startswith("+")]
                    require(len(minus_rows) == 1 and len(plus_rows) == 1, f"{name}: unexpected stats_ext diff")
                    m_est, m_act = [p.strip() for p in minus_rows[0].split("|")]
                    p_est, p_act = [p.strip() for p in plus_rows[0].split("|")]
                    require(m_act == p_act and m_est.isdigit() and p_est.isdigit(),
                            f"{name}: actual row count changed")
                    continue
                footer_re = re.compile(r"^\((\d+) rows?\)$")
                old_n = new_n = None
                delta = 0
                for x in raw:
                    if not x or x[0] == "\\":
                        continue
                    body = x[1:]
                    m = footer_re.fullmatch(body)
                    if m:
                        if x[0] == "-":
                            old_n = int(m.group(1))
                        elif x[0] == "+":
                            new_n = int(m.group(1))
                    elif x[0] in ("+", "-"):
                        require(body.startswith("   ") and any(tok in body for tok in
                                ("->", "Cond:", "Filter:", "Sort Key:", "Group Key:", "Scan", "Join")),
                                f"{name}: nonplan edit")
                        delta += 1 if x[0] == "+" else -1
                require(old_n is not None and new_n is not None and new_n - old_n == delta,
                        f"{name}: unmatched partial plan hunk")
        result[name] = len(hunks)
    return result


def audit(base):
    reference = json.loads((HERE / "public.json").read_text())
    ids = re.findall(r"^-- case ([\w.-]+)$", (HERE / "public.sql").read_text(), re.M)
    require(ids == list(reference), "public SQL and result IDs differ")
    source = None
    inferred = set()
    details = {}
    for mode in ("stock", "off", "uniform", "single", "full"):
        folder = base / mode
        r = json.loads((folder / "regression.json").read_text())
        p = json.loads((folder / "public.json").read_text())
        require(r["mode"] == p["mode"] == mode, mode)
        require(r["version"] == p["version"] == "18.6", mode)
        require(r["binary_sha256"] == p["binary_sha256"], mode)
        if mode != "stock":
            inferred.add(r["binary_sha256"])
        require(r["pgoptions"] == p["pgoptions"] ==
                ("" if mode == "stock" else f"-c congru.mode={mode}"), mode)
        with (folder / "tests.csv").open() as file:
            rows = list(csv.DictReader(file))
        tap = (folder / "schedule.tap").read_text()
        actual = re.findall(r"^(not ok|ok)\s+(\d+)\s+(?:[-+]\s+)?(\S+)", tap, re.M)
        require(len(rows) == len(actual) == r["tests"] == 231 and "\n1..231\n" in tap, mode)
        for i, (row, (state, index, name)) in enumerate(zip(rows, actual), 1):
            require(row["name"] == name and str(i) == row["id"] == index, mode)
            require(row["status"] == ("pass" if state == "ok" else "diff"), name)
        identity = (r["schedule_sha256"], r["expected_sha256"],
                    [(t["name"], t["sql_sha256"]) for t in rows])
        if source is None:
            source = identity
        require(identity == source, f"{mode}: changed schedule, SQL or expected output")
        edits = plan_diffs(folder / "regression.diffs")
        require(list(edits) == r["differences"] == [t["name"] for t in rows
                if t["status"] == "diff"], f"{mode}: unmatched differences")
        require(r["passed"] == len(rows) - len(edits) and r["status"] == int(bool(edits)), mode)
        require(p["sql_sha256"] == digest(HERE / "public.sql"), mode)
        require(p["oracle_sha256"] == digest(HERE / "public.json"), mode)
        require(list(p["cases"]) == ids, mode)
        issues = []
        for key, spec in reference.items():
            case = p["cases"][key]
            require(all(case[k] == v for k, v in spec.items()), key)
            valid = case["rows"] in spec["allowed"]
            require(case["valid"] == valid and case["plan"]["Node Type"], key)
            if not valid:
                issues.append(key)
        require(issues == p["failures"], mode)
        details[mode] = dict(passed=r["passed"], plan_edits=edits, public_failures=issues)
    require(len(inferred) == 1, "inferred configurations differ in binary")
    return details


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results")
    print(json.dumps(audit(parser.parse_args().out), indent=2))

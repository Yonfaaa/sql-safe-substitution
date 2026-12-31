"""Pair observation events by upstream test, statement text, rule and occurrence."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
MODES = ("full", "single", "uniform", "direct")


def load(path):
    return json.loads(path.read_text())


def read_trace(folder, mode):
    records, sources = {}, {}
    prior, sequence, prev_line = {}, Counter(), Counter()
    meta = load(folder / f"{mode}.json")
    with (folder / f"{mode}.jsonl").open() as file:
        for line in file:
            test, session, serial, sql, site, ok, visits, joint, note = json.loads(line)
            if serial <= prev_line[session] or joint > visits or ok not in (0, 1):
                raise ValueError("corrupt event")
            prev_line[session] = serial
            group = test, sql, site
            k = (*group, sequence[group])
            sequence[group] += 1
            if site == "source":
                prior[session] = test, sql, note, ok
                continue
            if site in {"having", "push"}:
                first = prior.pop(session)
                if first[:3] != group:
                    raise ValueError(f"source mismatch {first}, {group}")
                sources[k] = first[-1]
            records[k] = (ok, visits, joint, note)
    if (prior or len(records) + len(sources) != meta["events"] or len(prev_line) != meta["sessions"]
            or len(set(k[1] for k in records)) != meta["statements"] or meta["tests"] != 231):
        raise ValueError("incomplete trace")
    return records, sources


def literal_statements(source, queries, tests):
    selected = {}
    for test, keys in tests.items():
        path = source / f"{test}.sql"
        text = path.read_bytes().replace(b"\r\n", b"\n")
        selected[test] = {}
        for key in sorted(keys):
            encoded = queries[key].encode()
            offset = text.find(encoded)
            if offset >= 0:
                command = re.match(rb"[A-Za-z]+", encoded)
                selected[test][key] = [text.count(b"\n", 0, offset) + 1,
                                       offset, len(encoded), command[0].decode().lower() if command else ""]
    return selected


def counts(ref, sources, keys):
    keys = [k for k in keys if k[2] != "added"]
    return {
        "scripts": len(set(k[0] for k in keys)),
        "texts": len(set(k[1] for k in keys)),
        "checks": len(keys),
        "allows": sum(ref[k][0] for k in keys),
        "allowed_texts": len(set(k[1] for k in keys if ref[k][0])),
        "checks_visiting_different_transfer": sum(ref[k][2] > 0 for k in keys),
        "refusals": Counter(ref[k][3] for k in keys if not ref[k][0]),
        "sites": {site: dict(Counter("allow" if ref[k][0] else "refuse" for k in keys if k[2] == site))
                  for site in ["copy", "push", "having", "key"]},
        "native_to_full": Counter(f"{sources[k]}->{ref[k][0]}" for k in keys if k in sources),
    }


def compare(folder, source=None, statements=None):
    metadata = [load(folder / f"{m}.json") for m in MODES]
    if [meta["mode"] for meta in metadata] != list(MODES):
        raise ValueError("incorrect mode in trace metadata")
    reference = load(HERE.parent / "results/full/regression.json") if folder == HERE / "results" and statements is None else None
    for field in ["binary_sha256", "schedule_sha256"]:
        if len(set(meta[field] for meta in metadata)) != 1:
            raise ValueError(f"inconsistent {field}")
        if reference and reference[field] != metadata[0][field]:
            raise ValueError(f"traced and untraced runs disagree on {field}")
    traces = {m: read_trace(folder, m) for m in MODES}
    ref, sources = traces["full"]
    tests = defaultdict(set)
    for events, _ in traces.values():
        for test, key, _, _ in events:
            tests[test].add(key)
    if statements is not None:
        locs = literal_statements(source, statements, tests)
        examples = {}
        seen = set()
        for (test, key, site, occurrence), (ok, visits, joint, note) in ref.items():
            if key not in locs[test] or locs[test][key][3] != "select":
                continue
            category = (site, ok, joint > 0)
            if category not in seen:
                examples[key] = statements[key]
                seen.add(category)
        data = {"locations": locs, "examples": examples}
        (folder / "literal.json").write_text(json.dumps(data, indent=2) + "\n")
    data = load(folder / "literal.json")
    if source:
        for test, mapping in data["locations"].items():
            text = (source / f"{test}.sql").read_bytes().replace(b"\r\n", b"\n")
            for key, (lineno, offset, length, cmd) in mapping.items():
                sql = text[offset:offset + length]
                if (hashlib.sha256(sql).hexdigest() != key or
                        text.count(b"\n", 0, offset) + 1 != lineno or
                        not sql.lower().startswith(cmd.encode())):
                    raise ValueError(f"{test} line {lineno}: incorrect source location")
    for key, sql in data["examples"].items():
        if hashlib.sha256(sql.encode()).hexdigest() != key:
            raise ValueError(key)
    literal = {k for k in ref if k[1] in data["locations"][k[0]]}
    select = {k for k in literal if data["locations"][k[0]][k[1]][3] == "select"}
    report = {
        "all": counts(ref, sources, ref),
        "literal": counts(ref, sources, literal),
        "select": counts(ref, sources, select),
        "literal_copies_by_command": Counter(data["locations"][k[0]][k[1]][3] for k in literal if k[2] == "added"),
        "select_copy_texts": len(set(k[1] for k in select if k[2] == "added")),
        "actual_copies": sum(k[2] == "added" for k in ref),
        "literal_copies": sum(k[2] == "added" for k in literal),
        "literal_copy_texts": len(set(k[1] for k in literal if k[2] == "added")),
        "comparisons": {},
    }
    for mode in MODES[1:]:
        other, orig = traces[mode]
        paired = {k for k in ref.keys() & other.keys() if k[2] != "added"}
        report["comparisons"][mode] = {
            "paired": len(paired),
            "literal_pairs": len(paired & literal),
            "select_pairs": len(paired & select),
            "unpaired_events": len(ref.keys() ^ other.keys()),
            "source_changes": sum(orig[k] != sources[k] for k in orig.keys() & sources.keys()),
            "full_only": sorted(k for k in paired if ref[k][0] > other[k][0]),
            "other_only": sorted(k for k in paired if ref[k][0] < other[k][0]),
            "different_details": sum(ref[k][1:] != other[k][1:] for k in paired),
        }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "results")
    parser.add_argument("--source", type=Path, help="directory containing regression .sql files")
    args = parser.parse_args()
    result = compare(args.out, args.source)
    if result != load(args.out / "summary.json"):
        raise ValueError("archived summary disagrees with traces")
    print(json.dumps(result, indent=2))

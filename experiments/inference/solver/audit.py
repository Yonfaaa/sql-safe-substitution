"""Read transfers.h through a C compiler and check it without invoking inference."""

import argparse
import hashlib
import json
import os
import subprocess
from collections import Counter
from functools import lru_cache
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parent.parent
DEMANDS = "IGTFNA"
MODES = ("full", "single", "uniform")
# Explicit truth tables in lexicographic argument order T, F, U.
TRUTH = {
    "AND": "TFUFFFUFU",
    "OR": "TTTTFUTUU",
    "NOT": "FTU",
    "COALESCE": "TTTFFFTFU",
    "BOOLCASE": "TTTFFFUUU" + "TFU" * 6,
    "IS_TRUE": "TFF",
    "IS_FALSE": "FTF",
    "IS_UNKNOWN": "FFT",
    "IS_NOT_TRUE": "FTT",
    "IS_NOT_FALSE": "TFT",
    "IS_NOT_UNKNOWN": "TTF",
}
BOOL = {"I": "012", "T": "011", "F": "010", "N": "001", "A": "000"}
VALUE = {"I": "0123", "G": "0012", "N": "0001", "A": "0000"}
# These are the semantic assumptions to be checked against the stored inputs.
SCALARS = {
    "CMP": ((VALUE, VALUE), BOOL, ((("G", "G"), "T"), (("N", "N"), "N"))),
    "ISNULL": ((VALUE,), BOOL, ((("N",), "T"), (("A",), "N"))),
    "NULLIF": ((VALUE, VALUE), VALUE, ((("G", "G"), "G"), (("I", "G"), "I"))),
    "SCOALESCE": ((VALUE, VALUE), VALUE, ((("G", "G"), "G"), (("N", "N"), "N"))),
    "SCASE": ((BOOL, VALUE, VALUE), VALUE,
              ((("T", "G", "G"), "G"), (("T", "N", "N"), "N"), (("T", "I", "I"), "I"))),
    "ABS": ((VALUE,), VALUE, ((("G",), "G"), (("N",), "N"))),
    "LENGTH": ((VALUE,), VALUE, ((("N",), "N"),)),
    "SCALE": ((VALUE,), VALUE, ((("G",), "N"),)),
    "CANON": ((VALUE,), VALUE, ((("G",), "I"), (("N",), "N"))),
    "MINSCALE": ((VALUE,), VALUE, ((("G",), "I"),)),
    "BIN_G": ((VALUE, VALUE), VALUE, ((("G", "G"), "G"), (("N", "N"), "N"))),
    "BIN_CANON": ((VALUE, VALUE), VALUE, ((("G", "G"), "I"), (("N", "N"), "N"))),
    "BIN_GI": ((VALUE, VALUE), VALUE, ((("G", "I"), "I"), (("N", "N"), "N"))),
    "BIN_N": ((VALUE, VALUE), VALUE, ((("N", "N"), "N"),)),
    "TRI_N": ((VALUE, VALUE, VALUE), VALUE, ((("N", "N", "N"), "N"),)),
    "ISFINITE": ((VALUE,), BOOL, ((("G",), "T"), (("N",), "N"))),
    "PRED_GI": ((VALUE, VALUE), BOOL, ((("G", "I"), "T"), (("N", "N"), "N"))),
    "PRED_N": ((VALUE, VALUE), BOOL, ((("N", "N"), "N"),)),
}


def require(condition, *evidence):
    if not condition:
        raise AssertionError(evidence)


def compiled_rows(directory):
    """Resolve enum indices and read exactly the array visible to the C client."""
    names = list(TRUTH) + list(SCALARS)
    statements = []
    for name, mode, demand in product(names, MODES, DEMANDS):
        item = "compiled[P_%s][M_%s][D_%s]" % (name, mode.upper(), demand)
        statements.append('printf("%s %s %s %%c%%c%%c\\n", code[%s[0]], '
                          'code[%s[1]], code[%s[2]]);'
                          % (name, mode, demand, item, item, item))
    source = ('#include <stdio.h>\n#include "transfers.h"\n'
              'int main(void) {\n'
              'const char code[256] = {' +
              ", ".join("[D_%s]='%s'" % (d, d) for d in DEMANDS) +
              '};\n' + '\n'.join(statements) + '\nreturn 0;\n}\n')
    with TemporaryDirectory() as tmp:
        exe = Path(tmp) / "reader"
        subprocess.run([os.environ.get("CC", "cc"), "-std=c99", "-I", str(directory),
                        "-x", "c", "-", "-o", str(exe)], input=source,
                       text=True, check=True)
        out = subprocess.check_output([str(exe)], text=True)
    return {(name, mode, d): args for name, mode, d, args
            in (line.split() for line in out.splitlines())}


@lru_cache(maxsize=None)
def pairs(n):
    return tuple(combinations(range(n), 2))


def mask(values):
    labels = tuple(values)
    return sum(1 << k for k, (i, j) in enumerate(pairs(len(labels))) if labels[i] == labels[j])


def coordinate_product(axes):
    return mask(product(*axes))


@lru_cache(maxsize=None)
def partitions(n):
    if n == 1:
        return ((0,),)
    return tuple(p + (x,) for p in partitions(n-1) for x in range(max(p)+2))


@lru_cache(maxsize=None)
def all_products(dims):
    return [coordinate_product(axes) for axes in product(*(partitions(d) for d in dims))]


def scalar_oracle(n, facts, y, demand):
    """Sandwich the answer between pointwise necessity and concrete models.

    Facts with matching inputs restrict the allowed output pairs. For every
    remaining separation, construct a concrete two-valued countermodel along
    connected components of the required facts and verify every fact directly.
    """
    allowed = set()
    for i, j in pairs(n):
        for a, b in pairs(len(y)):
            if y[a] == y[b]:
                continue
            if all(p[i] != p[j] or q[a] == q[b] for p, q in facts):
                allowed.add((i, j))
                break
    covered = set()
    for a, b in pairs(len(y)):
        if y[a] == y[b]:
            continue
        required = [p for p, q in facts if q[a] != q[b]]
        parent = list(range(n))
        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        for p in required:
            first = {}
            for idx, val in enumerate(p):
                if val in first:
                    ra, rb = find(first[val]), find(idx)
                    if ra != rb:
                        parent[rb] = ra
                else:
                    first[val] = idx
        comps = {find(idx) for idx in range(n)}
        for comp in comps:
            table = [a if find(idx) == comp else b for idx in range(n)]
            require(all(p[i] != p[j] or q[table[i]] == q[table[j]]
                        for p, q in facts for i, j in pairs(n)),
                    demand, a, b, comp)
            covered.update((i, j) for i, j in pairs(n) if table[i] != table[j])
    require(covered == allowed, demand, covered, allowed)
    return sum(1 << k for k, pair in enumerate(pairs(n)) if pair not in covered)


def single_candidates(n, facts, y):
    candidates = [(n, 0)]
    if len(set(y)) == 1:
        candidates.append((1, mask([0] * n)))
    for p, q in facts:
        if not (mask(q) & ~mask(y)):
            candidates.append((len(set(p)), mask(p)))
    fewest = min(k for k, _ in candidates)
    return {rel for size, rel in candidates if size == fewest}


def check_operator(name, entry, header, counts):
    if name in TRUTH:
        codomain = BOOL
        table = ["TFU".index(v) for v in TRUTH[name]]
        arity = {3: 1, 9: 2, 27: 3}[len(table)]
        domains = (BOOL,) * arity
        require(entry["outputs"] == table, name, table)
        facts = [([test[x] for x in table], test)
                 for test in (BOOL["T"], BOOL["F"], BOOL["N"])]
    else:
        domains, codomain, promises = SCALARS[name]
        arity = len(domains)
        facts = [(list(product(*(dom[a] for dom, a in zip(domains, rs)))), codomain[b])
                 for rs, b in promises]
    require(entry["arity"] == arity, name, arity)
    dims = tuple(len(dom["I"]) for dom in domains)
    n = 1
    for d_i in dims:
        n *= d_i
    require(all(len(p) == n and len(q) == len(codomain["I"])
                for p, q in entry["facts"]), name, "fact dimensions")
    expected = Counter((mask(p), mask(q)) for p, q in facts)
    stored = Counter((mask(p), mask(q)) for p, q in entry["facts"])
    require(expected == stored, name, expected, stored)
    candidates = all_products(dims)
    for d in DEMANDS:
        y = codomain.get(d, codomain["I"])
        if name in TRUTH:
            reference = mask(y[x] for x in table)
        else:
            reference = scalar_oracle(n, facts, y, d)
        for mode in MODES:
            entry_row = entry["rows"][mode + "/" + d]
            require(len(entry_row["joint"]) == n, name, d, mode)
            joint = mask(entry_row["joint"])
            args = header[name, mode, d][:arity]
            require("".join(entry_row["args"]) == args, name, d, mode, args)
            if mode == "single":
                require(joint in single_candidates(n, facts, y), name, d, mode)
            elif mode == "uniform" and d != "A":
                require(joint == mask(entry["rows"]["full/I"]["joint"]), name, d, mode)
            else:
                require(joint == reference, name, d, mode)
            actual = coordinate_product([dom[arg] for dom, arg in zip(domains, args)])
            require(not (actual & ~joint or joint & ~reference), name, d, mode)
            for trial in candidates:
                require(trial & ~joint or not (trial & ~actual), name, d, mode, trial)
            counts["rows"] += 1
            counts["products"] += len(candidates)
        # Ignore the universal target and the enum aliases from the other
        # result type when counting strict improvements.
        if d not in codomain or d == "A":
            continue
        counts["distinct_proper_demands"] += 1
        counts["distinct_" + entry["rows"]["full/" + d]["method"]] += 1
        full = header[name, "full", d][:arity]
        for mode in ("single", "uniform"):
            other = header[name, mode, d][:arity]
            actual = coordinate_product([dom[arg] for dom, arg in zip(domains, full)])
            restricted = coordinate_product([dom[arg] for dom, arg in zip(domains, other)])
            require(not (restricted & ~actual), name, d, other, full)
            if actual != restricted:
                counts["strict_vs_" + mode] += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generated", type=Path, default=ROOT / "generated")
    parser.add_argument("--check", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    entries = json.loads((args.generated / "derivations.json").read_text(encoding="utf-8"))
    require(set(entries) == set(TRUTH) | set(SCALARS), sorted(entries))
    header = compiled_rows(args.generated)
    counts = Counter()
    for op, spec in entries.items():
        check_operator(op, spec, header, counts)
    summary = dict(counts, families=len(entries),
                   sha256=hashlib.sha256((args.generated / "transfers.h").read_bytes()).hexdigest())
    if args.check:
        require(summary == json.loads(args.check.read_text(encoding="utf-8")), summary)
    report = json.dumps(summary, sort_keys=True, indent=2) + "\n"
    if args.out:
        args.out.write_text(report, encoding="utf-8")
    print(report, end="")


if __name__ == "__main__":
    main()

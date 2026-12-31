"""Observation minimization (greatest bisimulation / Moore refinement),
four-stage catalog evolution, minimal SQL witness verification, and
stratified ablation on the 440 controlled placements.
"""

import gzip
import json
from pathlib import Path

from .. import compile as compiler
from . import canonical
from .pairwise import single_relation

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

BOOL_DEMANDS = ("I", "T", "F", "N", "A")
SCALAR_DEMANDS = ("I", "G", "N", "A")


def _domain_kind(domain_dict):
    return "bool" if "T" in domain_dict else "scalar"


def minimize_observations(ops_spec, tables, roots=None):
    """Compute the greatest bisimulation (coarsest congruence) on typed demands
    reachable from `roots` (or on all typed demands if `roots` is None)."""
    all_states = [("bool", d) for d in BOOL_DEMANDS] + [("scalar", d) for d in SCALAR_DEMANDS]
    if roots is None:
        states = all_states
    else:
        seen = set(roots)
        queue = list(roots)
        while queue:
            kind, d = queue.pop()
            for op_name, (in_kinds, out_kind) in ops_spec.items():
                if out_kind == kind and d in tables[op_name]:
                    for ik, ch in zip(in_kinds, tables[op_name][d]):
                        st = (ik, ch)
                        if st not in seen:
                            seen.add(st)
                            queue.append(st)
        states = sorted(seen)

    def leaf_sig(st):
        kind, d = st
        if kind == "bool":
            # Boolean keys supply I (accept all); non-key columns supply A (accept only A)
            return ("bool", True, d == "A")
        # Scalar leaves: image key (I), non-image key (G), non-key column (A)
        return ("scalar", True, d in ("G", "N", "A"), d == "A")

    part = {}
    sig_to_id = {}
    for st in states:
        s = leaf_sig(st)
        if s not in sig_to_id:
            sig_to_id[s] = len(sig_to_id)
        part[st] = sig_to_id[s]

    while True:
        new_sig_to_id = {}
        new_part = {}
        for st in states:
            kind, d = st
            transitions = []
            for op_name, (in_kinds, out_kind) in sorted(ops_spec.items()):
                if out_kind != kind:
                    continue
                row = tables[op_name].get(d)
                if row is None:
                    transitions.append((op_name, None))
                else:
                    transitions.append((op_name, tuple(part[(ik, ch)] for ik, ch in zip(in_kinds, row))))
            sig = (part[st], tuple(transitions))
            if sig not in new_sig_to_id:
                new_sig_to_id[sig] = len(new_sig_to_id)
            new_part[st] = new_sig_to_id[sig]
        if len(set(new_part.values())) == len(set(part.values())):
            break
        part = new_part

    classes = {"bool": {}, "scalar": {}}
    for (kind, d), cid in part.items():
        classes[kind].setdefault(cid, []).append(d)
    return {
        "bool_classes": sorted(sorted(v) for v in classes["bool"].values()),
        "scalar_classes": sorted(sorted(v) for v in classes["scalar"].values()),
    }


def _load_full_catalog():
    compiler.OPS.clear()
    compiler.definitions()
    deriv = json.loads((ROOT / "generated/derivations.json").read_text(encoding="utf-8"))
    ops_spec = {}
    tables = {}
    for name, (arity, domains, y, facts, outputs) in compiler.OPS.items():
        ops_spec[name] = (tuple(_domain_kind(dom) for dom in domains), _domain_kind(y))
        tables[name] = {d: deriv[name]["rows"]["full/" + d]["args"] for d in compiler.DEMANDS if d in y}
    return deriv, ops_spec, tables


def verify_witness_table(tables):
    """Programmatically verify every row of the 7-row Theorem 6.3 SQL witness table."""
    ext_tables = dict(tables)
    ext_tables["F_BT"] = {"T": ["G"], "F": ["I"], "I": ["I"], "N": ["I"], "A": ["A"]}

    def check(ast, demand, tbl):
        tag = ast[0]
        if tag == "CONST":
            return True
        if tag == "KEY_NONIMG":  # k (numeric) or t (ICU text): supplies G
            return demand in ("G", "N", "A")
        if tag == "NONKEY":  # v: supplies only A
            return demand == "A"
        return all(check(ch, d, tbl) for ch, d in zip(ast[1], tbl[tag][demand]))

    def accepted(ast, demands, tbl):
        return sorted(d for d in demands if check(ast, d, tbl))

    witnesses = [
        ("abs(k)", ("ABS", [("KEY_NONIMG",)]), SCALAR_DEMANDS, ["A", "G", "N"]),
        ("length(t)", ("LENGTH", [("KEY_NONIMG",)]), SCALAR_DEMANDS, ["A", "N"]),
        ("scale(k)", ("SCALE", [("KEY_NONIMG",)]), SCALAR_DEMANDS, ["A", "N"]),
        ("v", ("NONKEY",), SCALAR_DEMANDS, ["A"]),
        ("scale(abs(k))=1", ("CMP", [("SCALE", [("ABS", [("KEY_NONIMG",)])]), ("CONST",)]), BOOL_DEMANDS, ["A", "N"]),
        ("v IS NULL", ("ISNULL", [("NONKEY",)]), BOOL_DEMANDS, ["A", "N"]),
        ("v>0", ("CMP", [("NONKEY",), ("CONST",)]), BOOL_DEMANDS, ["A"]),
        ("f(k)", ("F_BT", [("KEY_NONIMG",)]), BOOL_DEMANDS, ["A", "T"]),
        ("NOT f(k)", ("NOT", [("F_BT", [("KEY_NONIMG",)])]), BOOL_DEMANDS, ["A", "F"]),
    ]
    out = {}
    for label, ast, dom, expected in witnesses:
        got = accepted(ast, dom, ext_tables)
        assert got == expected, (label, got, expected)
        out[label] = got
    return out


def run_minimization_and_evolution():
    _, ops_spec, tables = _load_full_catalog()
    stage0_scalar = ["CMP", "ISNULL", "NULLIF", "SCOALESCE", "SCASE"]
    stage2_orig_extra = ["ABS", "SCALE", "LENGTH"]
    expanded_extra = [
        "CANON", "MINSCALE", "BIN_G", "BIN_CANON", "BIN_GI",
        "BIN_N", "TRI_N", "ISFINITE", "PRED_GI", "PRED_N",
    ]
    non_bool = set(stage0_scalar) | set(stage2_orig_extra) | set(expanded_extra)
    bool_ops = [k for k in ops_spec if k not in non_bool]

    table1_roots = [("bool", "T"), ("bool", "I"), ("scalar", "G")]

    def run_stage(op_names, extra_spec=None, extra_tbl=None, roots=None):
        sp = {k: ops_spec[k] for k in op_names}
        tb = {k: tables[k] for k in op_names}
        if extra_spec:
            sp.update(extra_spec)
            tb.update(extra_tbl)
        return minimize_observations(sp, tb, roots=roots)

    s0 = run_stage(stage0_scalar + bool_ops, roots=table1_roots)
    s1 = run_stage(stage0_scalar + ["ABS"] + bool_ops, roots=table1_roots)
    s1_pres = run_stage(
        stage0_scalar + ["ABS", "CANON", "MINSCALE", "BIN_G", "BIN_CANON", "ISFINITE"] + bool_ops,
        roots=table1_roots,
    )
    s2_scale = run_stage(stage0_scalar + ["ABS", "SCALE"] + bool_ops, roots=table1_roots)
    s2_len = run_stage(stage0_scalar + ["ABS", "LENGTH"] + bool_ops, roots=table1_roots)
    s2_orig19 = run_stage(stage0_scalar + ["ABS", "SCALE", "LENGTH"] + bool_ops, roots=table1_roots)
    s2_full29 = run_stage(list(ops_spec), roots=table1_roots)
    s3 = run_stage(
        list(ops_spec),
        {"CONSTRUCTIVE_BT": (("scalar",), "bool")},
        {"CONSTRUCTIVE_BT": {"T": ["G"], "F": ["I"], "I": ["I"], "N": ["I"], "A": ["A"]}},
        roots=table1_roots,
    )
    # Also verify all-roots quotients for Stage 0/1 (where unreachable scalar I adds a 3rd class)
    s0_all = run_stage(stage0_scalar + bool_ops, roots=None)
    s1_all = run_stage(stage0_scalar + ["ABS"] + bool_ops, roots=None)

    assert s0["scalar_classes"] == [["A"], ["G", "N"]], s0
    assert s0["bool_classes"] == [["A"], ["F", "I", "T"], ["N"]], s0
    assert s1["scalar_classes"] == [["A"], ["G", "N"]], s1
    assert s1["bool_classes"] == [["A"], ["F", "I", "T"], ["N"]], s1
    assert s1_pres["scalar_classes"] == [["A"], ["G", "N"]], s1_pres
    assert s1_pres["bool_classes"] == [["A"], ["F", "I", "T"], ["N"]], s1_pres
    assert s0_all["scalar_classes"] == [["A"], ["G", "N"], ["I"]], s0_all
    assert s1_all["scalar_classes"] == [["A"], ["G", "N"], ["I"]], s1_all
    assert s2_scale["scalar_classes"] == [["A"], ["G"], ["I"], ["N"]], s2_scale
    assert s2_len["scalar_classes"] == [["A"], ["G"], ["I"], ["N"]], s2_len
    assert s2_orig19["scalar_classes"] == [["A"], ["G"], ["I"], ["N"]], s2_orig19
    assert s2_orig19["bool_classes"] == [["A"], ["F", "I", "T"], ["N"]], s2_orig19
    assert s2_full29["scalar_classes"] == [["A"], ["G"], ["I"], ["N"]], s2_full29
    assert s2_full29["bool_classes"] == [["A"], ["F", "I", "T"], ["N"]], s2_full29
    assert s3["scalar_classes"] == [["A"], ["G"], ["I"], ["N"]], s3
    assert s3["bool_classes"] == [["A"], ["F"], ["I"], ["N"], ["T"]], s3

    return {
        "stage0_reachable": s0,
        "stage1_reachable": s1,
        "stage1_all_g_preserving": s1_pres,
        "stage0_all_roots": s0_all,
        "stage1_all_roots": s1_all,
        "stage2a_plus_scale": s2_scale,
        "stage2b_plus_length": s2_len,
        "stage2_orig19": s2_orig19,
        "stage2_full29": s2_full29,
        "stage3_plus_G_to_BT": s3,
        "witnesses": verify_witness_table(tables),
    }


def minimize_concrete_types(type_domains, leaf_sigs, ops, roots=None):
    """Moore partition refinement over concrete SQL-typed demands reachable from `roots`."""
    all_states = [(t, d) for t, ds in type_domains.items() for d in ds]
    if roots is None:
        states = sorted(all_states)
    else:
        seen = set(roots)
        queue = list(roots)
        while queue:
            t, d = queue.pop()
            for in_ts, out_t, tbl in ops.values():
                if out_t == t and d in tbl:
                    for it, ch in zip(in_ts, tbl[d]):
                        st = (it, ch)
                        if st not in seen:
                            seen.add(st)
                            queue.append(st)
        states = sorted(seen)

    part = {}
    sig_to_id = {}
    for st in states:
        part[st] = sig_to_id.setdefault(leaf_sigs[st], len(sig_to_id))

    while True:
        new_sig_to_id = {}
        new_part = {}
        for st in states:
            t, d = st
            transitions = []
            for op in sorted(ops):
                in_ts, out_t, tbl = ops[op]
                if out_t != t:
                    continue
                row = tbl.get(d)
                transitions.append(
                    (op, None if row is None else tuple(part[(it, ch)] for it, ch in zip(in_ts, row)))
                )
            new_part[st] = new_sig_to_id.setdefault((part[st], tuple(transitions)), len(new_sig_to_id))
        if len(set(new_part.values())) == len(set(part.values())):
            break
        part = new_part

    out = {t: {} for t in type_domains}
    for (t, d), cid in part.items():
        out[t].setdefault(cid, []).append(d)
    return {t: sorted(sorted(v) for v in d.values()) for t, d in out.items()}


def run_concrete_typed_minimization():
    """Verify reachability-aware minimization over exact concrete PostgreSQL SQL
    types and operator signatures registered in observations.inc:
    bool, numeric, float8, text (nondeterministic ICU), jsonb, interval,
    int4, int8, date, timestamp, inet."""
    _, ops_spec, tables = _load_full_catalog()
    non_bool = {
        "CMP", "ISNULL", "NULLIF", "SCOALESCE", "SCASE", "ABS", "SCALE", "LENGTH",
        "CANON", "MINSCALE", "BIN_G", "BIN_CANON", "BIN_GI", "BIN_N", "TRI_N",
        "ISFINITE", "PRED_GI", "PRED_N",
    }
    bool_ops = [k for k in ops_spec if k not in non_bool]

    eqimg_types = ("int4", "int8", "date", "timestamp", "inet")
    non_eqimg_types = ("numeric", "float8", "text", "jsonb", "interval")
    scalar_types = non_eqimg_types + eqimg_types

    type_domains = {"bool": ("I", "T", "F", "N", "A")}
    for t in non_eqimg_types:
        type_domains[t] = ("I", "G", "N", "A")
    for t in eqimg_types:
        type_domains[t] = ("G", "N", "A")  # equalimage: I == G

    leaf_sigs = {}
    for d in type_domains["bool"]:
        leaf_sigs[("bool", d)] = ("bool", True, d == "A")
    for t in non_eqimg_types:
        for d in type_domains[t]:
            leaf_sigs[(t, d)] = (t, d in ("G", "N", "A"), d == "A")
    for t in eqimg_types:
        for d in type_domains[t]:
            leaf_sigs[(t, d)] = (t, True, d == "A")

    def map_eqimg(d):
        return "G" if d == "I" else d

    def adapt(fam, in_ts, out_t):
        out_dom = type_domains[out_t]
        tbl = {}
        for d in out_dom:
            # For equalimage return types, G coincides with I
            src_d = "I" if (out_t in eqimg_types and d == "G") else d
            row = tables[fam][src_d]
            tbl[d] = tuple(map_eqimg(c) if it in eqimg_types else c for it, c in zip(in_ts, row))
        return (in_ts, out_t, tbl)

    def build_ops(stage, expanded=False):
        ops = {}
        for bop in bool_ops:
            arity = len(tables[bop]["T"])
            ops[bop] = (("bool",) * arity, "bool", {d: tuple(tables[bop][d]) for d in type_domains["bool"]})
        for t in scalar_types:
            ops[f"CMP_{t}"] = adapt("CMP", (t, t), "bool")
            ops[f"ISNULL_{t}"] = adapt("ISNULL", (t,), "bool")
            ops[f"NULLIF_{t}"] = adapt("NULLIF", (t, t), t)
            ops[f"SCOALESCE_{t}"] = adapt("SCOALESCE", (t, t), t)
            ops[f"SCASE_{t}"] = adapt("SCASE", ("bool", t, t), t)
        ops["ISNULL_bool"] = adapt("ISNULL", ("bool",), "bool")
        ops["CMP_int4_int8"] = adapt("CMP", ("int4", "int8"), "bool")
        ops["CMP_int8_int4"] = adapt("CMP", ("int8", "int4"), "bool")
        if stage >= 1:
            ops["ABS_numeric"] = adapt("ABS", ("numeric",), "numeric")
            ops["ABS_float8"] = adapt("ABS", ("float8",), "float8")
        if stage >= 2:
            ops["SCALE"] = adapt("SCALE", ("numeric",), "int4")
            ops["LENGTH"] = adapt("LENGTH", ("text",), "int4")
        if expanded:
            # Full 29-family audited catalog wired into observations.inc
            ops["CANON_numeric"] = adapt("CANON", ("numeric",), "numeric")
            ops["CANON_float8"] = adapt("CANON", ("float8",), "float8")
            ops["MINSCALE_numeric"] = adapt("MINSCALE", ("numeric",), "int4")
            ops["BIN_G_numeric"] = adapt("BIN_G", ("numeric", "numeric"), "numeric")
            ops["BIN_CANON_numeric"] = adapt("BIN_CANON", ("numeric", "int4"), "numeric")
            ops["BIN_G_float8"] = adapt("BIN_G", ("float8", "float8"), "float8")
            ops["BIN_G_int4"] = adapt("BIN_G", ("int4", "int4"), "int4")
            ops["BIN_G_int8"] = adapt("BIN_G", ("int8", "int8"), "int8")
            ops["BIN_G_int8_int4"] = adapt("BIN_G", ("int8", "int4"), "int8")
            ops["CAST_int8_numeric"] = adapt("CANON", ("int8",), "numeric")
            ops["CAST_int4_numeric"] = adapt("CANON", ("int4",), "numeric")
            ops["CAST_int8_float8"] = adapt("CANON", ("int8",), "float8")
            ops["CAST_int4_float8"] = adapt("CANON", ("int4",), "float8")
            ops["CAST_int4_int8"] = adapt("CANON", ("int4",), "int8")
            ops["TEXT_inet"] = adapt("CANON", ("inet",), "text")
            ops["FAMILY_inet"] = adapt("CANON", ("inet",), "int4")
            ops["TEXT_ENDO"] = adapt("LENGTH", ("text",), "text")  # lower/upper/btrim/reverse/md5
            ops["TEXT_BIN_N"] = adapt("BIN_N", ("text", "text"), "text")  # btrim(t,t)
            ops["TEXT_SUBSTR2"] = adapt("BIN_N", ("text", "int4"), "text")
            ops["TEXT_SUBSTR3"] = adapt("TRI_N", ("text", "int4", "int4"), "text")
            ops["TEXT_STRPOS"] = adapt("BIN_N", ("text", "text"), "int4")
            ops["TEXT_LIKE"] = adapt("PRED_N", ("text", "text"), "bool")
            ops["JSONB_TYPEOF"] = adapt("CANON", ("jsonb",), "text")
            ops["JSONB_PRETTY"] = adapt("LENGTH", ("jsonb",), "text")
            ops["JSONB_CONTAINS"] = adapt("CMP", ("jsonb", "jsonb"), "bool")
            ops["JSONB_EXISTS"] = adapt("PRED_GI", ("jsonb", "text"), "bool")
            ops["ISFINITE_interval"] = adapt("ISFINITE", ("interval",), "bool")
            ops["ISFINITE_date"] = adapt("ISFINITE", ("date",), "bool")
            ops["ISFINITE_timestamp"] = adapt("ISFINITE", ("timestamp",), "bool")
            ops["JUSTIFY_interval"] = adapt("ABS", ("interval",), "interval")
            ops["DATE_PL_INT4"] = adapt("BIN_G", ("date", "int4"), "date")
            ops["DATE_PL_INTERVAL"] = adapt("BIN_GI", ("date", "interval"), "timestamp")
            ops["EXTRACT_timestamp"] = adapt("MINSCALE", ("timestamp",), "numeric")
            ops["EXTRACT_date"] = adapt("MINSCALE", ("date",), "numeric")
        if stage >= 3:
            # Stage 3 one-sided partial contract (G -> B_T without N -> B_U)
            ops["F_BT_jsonb"] = (
                ("jsonb",),
                "bool",
                {"T": ("G",), "F": ("I",), "I": ("I",), "N": ("I",), "A": ("A",)},
            )
        return ops

    roots = [("bool", "T"), ("bool", "I")] + [(t, "G") for t in scalar_types]
    s0 = minimize_concrete_types(type_domains, leaf_sigs, build_ops(0), roots=roots)
    s1 = minimize_concrete_types(type_domains, leaf_sigs, build_ops(1), roots=roots)
    s2_orig19 = minimize_concrete_types(type_domains, leaf_sigs, build_ops(2), roots=roots)
    s2_full29 = minimize_concrete_types(type_domains, leaf_sigs, build_ops(2, expanded=True), roots=roots)
    s3 = minimize_concrete_types(type_domains, leaf_sigs, build_ops(3, expanded=True), roots=roots)

    assert s0["bool"] == [["A"], ["F", "I", "T"], ["N"]], s0
    assert s2_orig19["bool"] == [["A"], ["F", "I", "T"], ["N"]], s2_orig19
    assert s2_full29["bool"] == [["A"], ["F", "I", "T"], ["N"]], s2_full29
    assert s2_full29["text"] == [["A"], ["G"], ["I"], ["N"]], s2_full29
    assert s2_full29["numeric"] == [["A"], ["G"], ["I"], ["N"]], s2_full29
    assert s2_full29["jsonb"] == [["A"], ["G", "N"], ["I"]], s2_full29
    assert s2_full29["interval"] == [["A"], ["G", "N"], ["I"]], s2_full29
    assert s2_full29["float8"] == [["A"], ["G"], ["N"]], s2_full29
    assert s2_full29["int4"] == [["A"], ["G"], ["N"]], s2_full29
    assert s2_full29["int8"] == [["A"], ["G"], ["N"]], s2_full29
    assert s2_full29["date"] == [["A"], ["G"], ["N"]], s2_full29
    assert s2_full29["timestamp"] == [["A"], ["G"], ["N"]], s2_full29
    assert s2_full29["inet"] == [["A"], ["G", "N"]], s2_full29
    assert s3["bool"] == [["A"], ["F"], ["I"], ["N"], ["T"]], s3
    return {
        "stage0": s0,
        "stage1": s1,
        "stage2_orig19": s2_orig19,
        "stage2_full29": s2_full29,
        "stage3_plus_partial_G_to_BT": s3,
    }


def run_stratified_ablation():
    deriv, _, _ = _load_full_catalog()

    with gzip.open(ROOT / "results/contexts.jsonl.gz", "rt", encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]

    def is_approved(run):
        evs = [e for e in run["events"] if e[0] != "source"]
        return any(e[1] == 1 for e in evs)

    def make_table(mode):
        tbl = {}
        for k, (arity, domains, y, facts, outputs) in compiler.OPS.items():
            dims = tuple(len(dom["I"]) for dom in domains)
            m = 1
            for d_i in dims:
                m *= d_i
            tbl[k] = {}
            if mode == "single_restated":
                if k == "CMP":
                    coords = [(a, b) for a in range(4) for b in range(4)]
                    f_use = [
                        (canonical(tuple(compiler.V["G"][v] for v in p) for p in coords), y["I"]),
                        (canonical(tuple(compiler.V["N"][v] for v in p) for p in coords), y["N"]),
                    ]
                elif k == "ISNULL":
                    f_use = [(compiler.V["N"], y["I"]), (compiler.V["A"], y["N"])]
                else:
                    f_use = facts
                for d in compiler.DEMANDS:
                    q = y.get(d, y["I"])
                    rel, _ = single_relation(m, f_use, q, d == "A")
                    coord = compiler.factor(dims, rel)
                    tbl[k][d] = [next(nm for nm, part in dom.items() if r == part) for dom, r in zip(domains, coord)]
            else:
                for d in compiler.DEMANDS:
                    if mode == "twolevel_null":
                        dd = "I" if d in ("T", "F") else d
                    elif mode == "twolevel":
                        if d in ("T", "F"):
                            dd = "I"
                        elif d == "N":
                            dd = "G" if "G" in y else "I"
                        else:
                            dd = d
                    elif mode == "exact":
                        dd = "A" if d == "A" else "I"
                    else:
                        dd = d
                    key = ("single/" if mode == "single" else "full/") + dd
                    args = deriv[k]["rows"][key]["args"]
                    if mode == "twolevel_null":
                        args = ["I" if a in ("T", "F") else a for a in args]
                    elif mode == "twolevel":
                        args = [
                            "I" if a in ("T", "F") else ("G" if (a == "N" and "G" in dom) else ("I" if a == "N" else a))
                            for dom, a in zip(domains, args)
                        ]
                    tbl[k][d] = args
        return tbl

    def parse_ast(expr):
        e = expr.strip()
        if e.startswith("scale(k)="):
            return ("CMP", [("SCALE", [("VAR",)]), ("CONST",)])
        if e == "scale(k) IS NULL":
            return ("ISNULL", [("SCALE", [("VAR",)])])
        if e.startswith("scale(abs(k))="):
            return ("CMP", [("SCALE", [("ABS", [("VAR",)])]), ("CONST",)])
        if e.startswith("abs(k)>"):
            return ("CMP", [("ABS", [("VAR",)]), ("CONST",)])
        if e.startswith("length(k)>"):
            return ("CMP", [("LENGTH", [("VAR",)]), ("CONST",)])
        if e == "length(k) IS NOT NULL":
            return ("NOT", [("ISNULL", [("LENGTH", [("VAR",)])])])
        if e == "k IS NULL":
            return ("ISNULL", [("VAR",)])
        if e == "k IS NOT NULL":
            return ("NOT", [("ISNULL", [("VAR",)])])
        if e.endswith(" IS FALSE"):
            return ("IS_FALSE", [parse_ast(e[:-9])])
        if e.endswith(" IS UNKNOWN"):
            return ("IS_UNKNOWN", [parse_ast(e[:-11])])
        if e.endswith(" IS NOT TRUE"):
            return ("IS_NOT_TRUE", [parse_ast(e[:-12])])
        if e.startswith("coalesce("):
            return ("COALESCE", [("CMP", [("VAR",), ("CONST",)]), ("CONST",)])
        if e.startswith("CASE WHEN "):
            return ("BOOLCASE", [("CMP", [("VAR",), ("CONST",)]), ("CONST",), ("CONST",)])
        if e.startswith("(k>") or e.startswith("k>"):
            return ("CMP", [("VAR",), ("CONST",)])
        return ("UNREG", [])

    def has_scalar_func(ast):
        tag = ast[0]
        if tag in ("ABS", "SCALE", "LENGTH", "UNREG"):
            return True
        return any(has_scalar_func(ch) for ch in ast[1]) if len(ast) > 1 else False

    def check_ast(ast, demand, is_image, tbl, allowed_ops=None):
        tag = ast[0]
        if tag == "CONST":
            return True
        if tag == "VAR":
            return True if demand in ("A", "N", "G") else is_image
        if tag == "UNREG":
            return False
        if allowed_ops is not None and tag not in allowed_ops:
            return False
        return all(check_ast(ch, d, is_image, tbl, allowed_ops) for ch, d in zip(ast[1], tbl[tag][demand]))

    IMAGE_TYPES = {"integer", "date"}
    modes = ["single", "single_restated", "exact", "twolevel", "twolevel_null", "full"]
    tables = {m: make_table(m) for m in modes}
    sites = ["window", "first", "having", "copy", "key"]
    stage0_scalar = {"CMP", "ISNULL", "NULLIF", "SCOALESCE", "SCASE"}
    non_bool = stage0_scalar | {
        "ABS", "SCALE", "LENGTH", "CANON", "MINSCALE", "BIN_G",
        "BIN_CANON", "BIN_GI", "BIN_N", "TRI_N", "ISFINITE", "PRED_GI", "PRED_N",
    }
    bool_ops = set(compiler.OPS) - non_bool
    stage_ops = {
        "stage0": stage0_scalar | bool_ops,
        "stage1": stage0_scalar | {"ABS"} | bool_ops,
        "stage2": set(compiler.OPS),
    }

    counts = {m: {s: 0 for s in sites} for m in ["conservative"] + modes + list(stage_ops)}
    native_wrong = 0

    for r in rows:
        site = r["site"]
        root_d = "I" if site == "key" else "T"
        is_img = r["type"] in IMAGE_TYPES
        ast = parse_ast(r["expr"])
        if not r["runs"]["off"].get("ok", True):
            native_wrong += 1

        if is_img or not has_scalar_func(ast):
            if check_ast(ast, root_d, is_img, tables["full"]):
                counts["conservative"][site] += 1

        for st_name, allowed in stage_ops.items():
            if check_ast(ast, root_d, is_img, tables["full"], allowed_ops=allowed):
                counts[st_name][site] += 1

        for m in modes:
            ok = check_ast(ast, root_d, is_img, tables[m])
            if ok:
                counts[m][site] += 1
            if m == "single":
                assert ok == is_approved(r["runs"]["single"]), r["id"]
            elif m == "exact":
                assert ok == is_approved(r["runs"]["uniform"]), r["id"]
            elif m == "full":
                assert ok == is_approved(r["runs"]["full"]), r["id"]

    assert native_wrong == 11, native_wrong
    assert sum(counts["stage0"].values()) == 360
    assert sum(counts["stage1"].values()) == 370
    assert sum(counts["stage2"].values()) == 385

    # Verify live-PG separation of Restated Single and TwoLevel from Pairwise/Joint
    # on GROUP BY k, ((scale(k) = 1) IS TRUE) vs. GROUP BY k, ((scale(k) = 1) IS UNKNOWN).
    ast_is_true = ("IS_TRUE", [("CMP", [("SCALE", [("VAR",)]), ("CONST",)])])
    ast_is_unk = ("IS_UNKNOWN", [("CMP", [("SCALE", [("VAR",)]), ("CONST",)])])
    sep_true = {m: check_ast(ast_is_true, "I", False, tables[m]) for m in modes}
    sep_unk = {m: check_ast(ast_is_unk, "I", False, tables[m]) for m in modes}
    assert all(v is False for v in sep_true.values()), sep_true
    assert sep_unk == {
        "single": False,
        "single_restated": False,
        "exact": False,
        "twolevel": False,
        "twolevel_null": True,
        "full": True,
    }, sep_unk

    return {
        "native_wrong_answers": native_wrong,
        "non_counterexample_total": 395,
        "known_unsound_total": 45,
        "policies": {m: {"by_site": c, "total": sum(c.values())} for m, c in counts.items()},
        "restated_single_separation": {"is_true": sep_true, "is_unknown": sep_unk},
    }


def main():
    out = {
        "minimization_and_evolution": run_minimization_and_evolution(),
        "concrete_typed_minimization": run_concrete_typed_minimization(),
        "stratified_ablation_440": run_stratified_ablation(),
    }
    print(json.dumps(out, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

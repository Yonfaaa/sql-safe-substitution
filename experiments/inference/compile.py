"""Compile observation facts into typed input requirements, then link into PG."""
import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from .solver import analyze, canonical, refines, ID3, PASS, IS_FALSE, IS_NULL

HERE = Path(__file__).resolve().parent
# Four points faithfully represent the chain I < G < N < A. They are
# names of partitions in an abstract chain, never sampled SQL inputs.
B = dict(I=ID3, T=PASS, F=IS_FALSE, N=IS_NULL, A=(0,)*3)
V = dict(I=tuple(range(4)), G=(0,0,1,2), N=(0,0,0,1), A=(0,)*4)
DEMANDS = "IGTFNA"
MODES = ("full", "single", "uniform")
OPS = {}


def factor(dims, partition):
    arity = len(dims)
    coords = list(product(*(range(d) for d in dims)))
    indices = dict(zip(coords, partition))
    out = []
    for i in range(arity):
        other = [range(dims[j]) for j in range(arity) if j != i]
        out.append(canonical(tuple(indices[t[:i]+(x,)+t[i:]]
                                   for t in product(*other))
                             for x in range(dims[i])))
    return out


def boolean(name, arity, op):
    points = list(product(range(3), repeat=arity))
    outputs = [op(*p) for p in points]
    # Observe the three result tests separately. Each test licenses only
    # its own bit. Keep input kernels in full, including non-products.
    facts = [(canonical(q[z] for z in outputs), q) for q in (PASS, IS_FALSE, IS_NULL)]
    OPS[name] = (arity, (B,)*arity, B, facts, outputs)


def mixed(name, domains, target, promises):
    arity = len(domains)
    coords = list(product(*(range(len(dom["I"])) for dom in domains)))
    def prod_rel(rs):
        return canonical(tuple(dom[r][x] for dom, r, x in zip(domains, rs, p)) for p in coords)
    OPS[name] = (arity, domains, target, [(prod_rel(rs), target[s]) for rs, s in promises], None)


def scalar(name, arity, target, promises):
    mixed(name, (V,)*arity, target, [((r,)*arity, s) for r, s in promises])


def definitions():
    # The truth order for the compiler is T,F,U.
    boolean("AND", 2, lambda a,b: 1 if 1 in (a,b) else 2 if 2 in (a,b) else 0)
    boolean("OR", 2, lambda a,b: 0 if 0 in (a,b) else 2 if 2 in (a,b) else 1)
    boolean("NOT", 1, lambda a: (1,0,2)[a])
    boolean("BOOLCASE", 3, lambda p,a,b: a if p == 0 else b)
    boolean("COALESCE", 2, lambda a,b: b if a == 2 else a)
    for j, name in enumerate(("TRUE", "FALSE", "UNKNOWN")):
        boolean("IS_"+name, 1, lambda a: int(a != j))
        boolean("IS_NOT_"+name, 1, lambda a: int(a == j))
    # A comparison promises a truth bit and a null bit. A null argument
    # yields U, otherwise the resolved order/equality gives the truth bit.
    scalar("CMP", 2, B, ["GT","NN"])
    scalar("ISNULL", 1, B, ["NT","AN"])
    # Standard SQL scalar control/nullity constructs (output chains).
    mixed("NULLIF", (V, V), V, [(("G", "G"), "G"), (("I", "G"), "I")])
    scalar("SCOALESCE", 2, V, ["GG", "NN"])
    mixed("SCASE", (B, V, V), V, [(("T", "G", "G"), "G"), (("T", "N", "N"), "N"), (("T", "I", "I"), "I")])
    scalar("ABS", 1, V, ["GG","NN"])
    scalar("LENGTH", 1, V, ["NN"])
    # Scale returns NULL on numeric specials. Numeric equality fixes
    # specialness but an arbitrary non-NULL pair can disagree on it.
    scalar("SCALE", 1, V, ["GN"])
    # Expanded audited catalog families across numeric, float8, text (ICU),
    # jsonb, interval, date/timestamp, inet, exact arithmetic, casts, and LIKE.
    scalar("CANON", 1, V, ["GI", "NN"])
    scalar("MINSCALE", 1, V, ["GI"])
    scalar("BIN_G", 2, V, ["GG", "NN"])
    scalar("BIN_CANON", 2, V, ["GI", "NN"])
    mixed("BIN_GI", (V, V), V, [(("G", "I"), "I"), (("N", "N"), "N")])
    scalar("BIN_N", 2, V, ["NN"])
    scalar("TRI_N", 3, V, ["NN"])
    scalar("ISFINITE", 1, B, ["GT", "NN"])
    mixed("PRED_GI", (V, V), B, [(("G", "I"), "T"), (("N", "N"), "N")])
    scalar("PRED_N", 2, B, ["NN"])


def compile_table():
    OPS.clear()
    definitions()
    lines = ["/* Derived by experiments.inference.compile. */",
             "enum Need { "+", ".join("D_"+s for s in DEMANDS)+" };",
             "enum Prim { "+", ".join("P_"+x for x in OPS)+" };",
             "enum Policy { M_FULL, M_SINGLE, M_UNIFORM, M_OFF };",
             "static const unsigned char compiled[][3][6][3] = {"]
    trace = {}
    for k,(arity,domains,y,facts,outputs) in OPS.items():
        dims = tuple(len(dom["I"]) for dom in domains)
        total = 1
        for d_i in dims:
            total *= d_i
        rows = {}
        lines.append("\t{ /* "+k+" */")
        for mode in MODES:
            lines.append("\t\t{")
            for d in DEMANDS:
                # Boolean GROUP is full identity. The scalar input
                # IS [NOT] NULL test has the same demands under negation.
                q = y["I"] if mode == "uniform" and d != "A" else y.get(d,y["I"])
                result = analyze(total, facts, q)
                rel = result.relation
                if mode == "single":
                    legal = [a for a,b in facts if refines(b,q)]
                    legal += [tuple(range(total))]
                    if d == "A":
                        legal.append((0,)*total)
                    rel = min(legal, key=lambda a: len(set(a)))
                assert refines(rel, result.relation)
                coord = factor(dims,rel)
                args = [next(name for name, part in dom.items() if r==part)
                        for dom, r in zip(domains, coord)]
                check = canonical(tuple(ri[v] for ri,v in zip(coord, point))
                                  for point in product(*(range(d_i) for d_i in dims)))
                assert refines(check,rel)
                if outputs:
                    actual = canonical(q[z] for z in outputs)
                    assert refines(check,actual)
                    if mode=="full":
                        assert rel == actual, (k,d,rel,actual)
                lines.append("\t\t\t{"+", ".join("D_"+s for s in args)+"}, /* "+d+" */")
                rows[mode+"/"+d] = dict(method=result.method if mode!="single" else mode,
                                        joint=rel, args=args, shared=result.shared_blocks)
            lines.append("\t\t},")
        lines.append("\t},")
        trace[k] = dict(facts=facts, arity=arity, outputs=outputs, rows=rows)
    lines.append("};")
    return "\n".join(lines)+"\n",trace


def generate(src=None):
    header, trace = compile_table()
    out = HERE/"generated"
    out.mkdir(exist_ok=True)
    (out/"transfers.h").write_text(header, encoding="ascii")
    (out/"derivations.json").write_text(json.dumps(trace, sort_keys=True, separators=(",",":"))+"\n")
    print("compiled",len(trace),"families",sha256(header.encode()).hexdigest())
    if src is not None:
        from .install import install
        install(Path(src),header)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src")
    generate(ap.parse_args().src)

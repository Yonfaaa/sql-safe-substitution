"""Offline implementation and verification of the Pairwise (single-pass meet) baseline.

For each operator family, Pairwise augments the base facts {(A_i, B_i)} with one
derived fact (A_i meet A_j) -> (B_i meet B_j) for every unordered pair of distinct
base facts, then applies Single's single-fact matching rule (no iterative closure,
no global search, no 2-SAT).
"""

import argparse
import json
from itertools import combinations, product
from pathlib import Path

from .. import compile as compiler
from . import analyze, canonical, refines


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def require(condition, *details):
    if not condition:
        raise AssertionError(details)


def meet(a, b):
    """Greatest lower bound (refinement intersection) of two partitions."""
    return canonical(zip(a, b))


def pairwise_facts(facts):
    """Base facts plus one-step pairwise meets (A1 ∩ A2) -> (B1 ∩ B2)."""
    augmented = list(facts)
    for (a1, b1), (a2, b2) in combinations(facts, 2):
        augmented.append((meet(a1, a2), meet(b1, b2)))
    return augmented


def join_partitions(parts, n):
    """Least upper bound (equivalence closure of union) of partitions."""
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for p in parts:
        first = {}
        for i, v in enumerate(p):
            if v in first:
                union(first[v], i)
            else:
                first[v] = i
    return canonical(find(i) for i in range(n))


def pairwise_join_relation(n_inputs, facts, demand, universal, target_outs=None):
    """Prop. 5.5 three-step rule: downward-closed merge A_B = join{A_i | B_i <= B},
    pairwise meets on merged facts, and join of all qualifying relations."""
    if universal:
        return (0,) * n_inputs
    outs = {b for _, b in facts}
    if target_outs is not None:
        outs.update(target_outs)
    merged = []
    for b in sorted(outs):
        refining = [a for a, bi in facts if refines(bi, b)]
        a_b = join_partitions(refining, n_inputs) if refining else tuple(range(n_inputs))
        merged.append((a_b, b))
    augmented = pairwise_facts(merged)
    qualifying = [a for a, b in augmented if refines(b, demand)]
    if not qualifying:
        return tuple(range(n_inputs))
    return join_partitions(qualifying, n_inputs)


def single_relation(n_inputs, facts, demand, universal):
    """Single's single-fact matching rule: coarsest qualifying fact (fewest blocks)."""
    legal = [a for a, b in facts if refines(b, demand)]
    legal.append(tuple(range(n_inputs)))
    if universal:
        legal.append((0,) * n_inputs)
    fewest = min(len(set(a)) for a in legal)
    best = {a for a in legal if len(set(a)) == fewest}
    return min(legal, key=lambda a: len(set(a))), best


def classify_family(name, facts, outputs):
    """Classify a deployed operator family into the four structurally tractable classes."""
    out_parts = [b for _, b in facts]
    nontrivial = [b for b in out_parts if len(set(b)) > 1]
    is_chain = all(refines(b1, b2) or refines(b2, b1) for b1, b2 in combinations(out_parts, 2))
    is_tight_tt = outputs is not None and all(
        a == canonical(b[z] for z in outputs) for a, b in facts
    )
    if is_tight_tt:
        primary = "tight_truth_table_kernel"
    elif is_chain:
        primary = "chain"
    elif len(nontrivial) <= 2:
        primary = "at_most_two_nontrivial_tests"
    else:
        primary = "distributive_sublattice"
    return {
        "family": name,
        "primary_class": primary,
        "is_chain": is_chain,
        "nontrivial_output_tests": len(nontrivial),
        "is_tight_truth_table": is_tight_tt,
        "distributive_output_sublattice": (not is_tight_tt),
    }


def check_restatements(derivations):
    """Verify that equivalent restatements of CMP and ISNULL make Single match Joint."""
    results = {}
    specs = {
        "CMP": ["GI", "NN"],
        "ISNULL": ["NI", "AN"],
    }
    for name, alt_promises in specs.items():
        arity, domains, y, _, _ = compiler.OPS[name]
        dims = tuple(len(dom["I"]) for dom in domains)
        m = 1
        for d_i in dims:
            m *= d_i
        coords = list(product(*(range(d_i) for d_i in dims)))

        def powers(r):
            return canonical(tuple(compiler.V[r][v] for v in p) for p in coords)

        alt_facts = [(powers(r), y[s]) for r, s in alt_promises]
        rel_matches = 0
        arg_matches = 0
        for d in compiler.DEMANDS:
            q = y.get(d, y["I"])
            orig_full_rel = tuple(derivations[name]["rows"]["full/" + d]["joint"])
            orig_full_args = derivations[name]["rows"]["full/" + d]["args"]
            # Equivalent under full joint inference
            alt_full_rel = analyze(m, alt_facts, q).relation
            require(alt_full_rel == orig_full_rel, name, d, "semantic equivalence failed")
            # Single on the restated facts
            s_rel, s_best = single_relation(m, alt_facts, q, d == "A")
            require(len(s_best) == 1, name, d, "tie under restated Single")
            s_coord = compiler.factor(dims, s_rel)
            s_args = [next(nm for nm, part in dom.items() if r == part) for dom, r in zip(domains, s_coord)]
            if s_rel == orig_full_rel:
                rel_matches += 1
            if s_args == orig_full_args:
                arg_matches += 1
        require(rel_matches == len(compiler.DEMANDS) and arg_matches == len(compiler.DEMANDS),
                name, rel_matches, arg_matches)
        results[name] = {
            "restated_promises": alt_promises,
            "demands_checked": len(compiler.DEMANDS),
            "single_matches_joint_relations": rel_matches,
            "single_matches_joint_args": arg_matches,
        }
    return results


def verify_pairwise():
    compiler.OPS.clear()
    compiler.definitions()
    derivations = json.loads((ROOT / "generated/derivations.json").read_text(encoding="utf-8"))
    require(set(compiler.OPS) == set(derivations), "operator family mismatch")

    proper_total = 0
    all_total = 0
    joint_beats_single = []
    pw_matches_joint_proper = 0
    pw_matches_joint_all = 0
    pw_rel_diff_proper = 0
    pw_rel_diff_all = 0
    pw_ties = 0
    classifications = []

    for k, (arity, domains, y, facts, outputs) in compiler.OPS.items():
        dims = tuple(len(dom["I"]) for dom in domains)
        m = 1
        for d_i in dims:
            m *= d_i
        pw_f = pairwise_facts(facts)
        classifications.append(classify_family(k, facts, outputs))

        for d in compiler.DEMANDS:
            all_total += 1
            q = y.get(d, y["I"])
            full_row = derivations[k]["rows"]["full/" + d]
            single_row = derivations[k]["rows"]["single/" + d]
            full_rel = tuple(full_row["joint"])
            full_args = full_row["args"]
            single_args = single_row["args"]

            pw_rel, pw_best = single_relation(m, pw_f, q, d == "A")
            pw_join_rel = pairwise_join_relation(m, facts, q, d == "A", target_outs=y.values())
            require(pw_join_rel == full_rel, k, d, "pairwise-join mismatch")
            if len(pw_best) > 1:
                pw_ties += 1
            require(refines(pw_rel, full_rel), k, d, "pairwise unsound")

            pw_coord = compiler.factor(dims, pw_rel)
            pw_args = [next(name for name, part in dom.items() if r == part) for dom, r in zip(domains, pw_coord)]

            if pw_args == full_args:
                pw_matches_joint_all += 1
            if pw_rel != full_rel:
                pw_rel_diff_all += 1

            if d in y and d != "A":
                proper_total += 1
                if full_args != single_args:
                    joint_beats_single.append({
                        "family": k,
                        "demand": d,
                        "single_args": single_args,
                        "joint_args": full_args,
                        "pairwise_args": pw_args,
                    })
                if pw_args == full_args:
                    pw_matches_joint_proper += 1
                if pw_rel != full_rel:
                    pw_rel_diff_proper += 1

    require(proper_total == 103, proper_total)
    require(all_total == 174, all_total)
    require(len(joint_beats_single) == 15, len(joint_beats_single))
    require(pw_matches_joint_proper == 103, pw_matches_joint_proper)
    require(pw_matches_joint_all == 174, pw_matches_joint_all)
    require(pw_rel_diff_proper == 0, pw_rel_diff_proper)
    require(pw_rel_diff_all == 0, pw_rel_diff_all)
    require(pw_ties == 0, pw_ties)

    restatements = check_restatements(derivations)
    # Regression checks on downward-closed delta-fact absorption (3-pt & 4-pt cases)
    bt, bf, bu, id3 = (0, 1, 1), (1, 0, 1), (1, 1, 0), (0, 1, 2)
    f3 = [((0, 0, 1), id3), ((0, 1, 0), bf), ((1, 0, 0), bu)]
    require(pairwise_join_relation(3, f3, bt, False, (id3, bt, bf, bu)) == (0, 0, 0), "3-pt delta absorption failed")
    f4 = [((0, 0, 1, 2), id3), ((0, 1, 1, 2), bf), ((0, 1, 0, 2), bu)]
    for q in (id3, bt):
        require(pairwise_join_relation(4, f4, q, False, (id3, bt, bf, bu)) == (0, 0, 0, 1), "4-pt delta absorption failed")
    class_counts = {}
    for c in classifications:
        cls = c["primary_class"]
        class_counts[cls] = class_counts.get(cls, 0) + 1

    return {
        "families": len(compiler.OPS),
        "proper_pairs": proper_total,
        "all_table_entries": all_total,
        "joint_beats_single_count": len(joint_beats_single),
        "joint_beats_single": joint_beats_single,
        "pairwise_matches_joint_proper": pw_matches_joint_proper,
        "pairwise_matches_joint_all": pw_matches_joint_all,
        "pairwise_pre_factoring_diffs_proper": pw_rel_diff_proper,
        "pairwise_pre_factoring_diffs_all": pw_rel_diff_all,
        "pairwise_ties": pw_ties,
        "restatements": restatements,
        "structural_classes": class_counts,
        "family_classifications": classifications,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    summary = verify_pairwise()
    report = json.dumps(summary, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(report, encoding="utf-8")
    print(report, end="")


if __name__ == "__main__":
    main()

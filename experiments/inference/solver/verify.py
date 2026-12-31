"""Independent finite-table checks of both compilation paths and the reduction."""

import argparse
import json
from collections import Counter
from functools import lru_cache
from itertools import combinations, combinations_with_replacement, product
from pathlib import Path

from . import ID3, TESTS, Unsupported, analyze, decide


def require(condition, *details):
    if not condition:
        raise AssertionError(details)


@lru_cache(maxsize=None)
def partitions(n):
    if n == 1:
        return ((0,),)
    return tuple(p + (j,) for p in partitions(n - 1) for j in range(max(p) + 2))


@lru_cache(maxsize=None)
def edges(n):
    return tuple(combinations(range(n), 2))


def mask(labels):
    return sum(1 << bit for bit, (i, j) in enumerate(edges(len(labels)))
               if labels[i] == labels[j])


class Tables:
    """Encode function tables as bits and memberships by direct pair tests."""

    def __init__(self, n, size):
        self.n = n
        self.outputs = partitions(size)
        self.masks = {}
        self.separators = {}
        tables = list(product(range(size), repeat=n))
        self.all = (1 << len(tables)) - 1
        self.binary = sum(1 << k for k, f in enumerate(tables) if len(set(f)) <= 2)
        for q in self.outputs:
            disagree = [
                sum(1 << k for k, f in enumerate(tables) if q[f[i]] != q[f[j]])
                for i, j in edges(n)
            ]
            self.separators[q] = disagree
            for p in partitions(n):
                models = self.all
                for (i, j), excluded in zip(edges(n), disagree):
                    if p[i] == p[j]:
                        models &= ~excluded
                self.masks[p, q] = models

    def relation(self, models, demand):
        return sum(1 << k for k, excluded in enumerate(self.separators[demand])
                   if not (models & excluded))

    def verify(self, configs):
        statistics = Counter()
        for facts in configs:
            models = self.all
            for fact in facts:
                models &= self.masks[fact]
            require(models, facts)
            statistics["fact_sets"] += 1
            for demand in self.outputs:
                result = analyze(self.n, facts, demand)
                actual = mask(result.relation)
                reference = self.relation(models, demand)
                upper = self.relation(models & self.binary, demand)
                require(actual == reference, facts, demand, actual, reference)
                require(mask(result.upper) == upper, facts, demand, result.upper, upper)
                statistics["queries"] += 1
                statistics[result.method] += 1
                statistics["strict_refinements_of_H"] += upper != reference
        return statistics


def check_three():
    # Each of the four possible informative output partitions occurs at most
    # once. An identity input encodes an absent fact. Repeated output facts
    # combine into a single input partition by transitive closure.
    counts = Counter()
    for n in range(1, 5):
        cases = (
            tuple((p, q) for p, q in zip(inputs, TESTS + (ID3,))
                  if p != tuple(range(n)))
            for inputs in product(partitions(n), repeat=4)
        )
        counts.update(Tables(n, 3).verify(cases))
    require(counts["strict_refinements_of_H"] > 0, counts)
    return counts


def check_two_facts():
    counts = Counter()
    for n, size in product(range(1, 4), range(1, 5)):
        choices = tuple(product(partitions(n), partitions(size)))
        configs = (c for m in range(3) for c in combinations_with_replacement(choices, m))
        counts.update(Tables(n, size).verify(configs))
    require(counts["shared"] == 0, counts)
    return counts


def encode(formula):
    """One input block per named Boolean variable in each of three slots."""
    rows = [["s", "z", "z"], ["z", "t", "z"], ["z", "z", "u"]]
    names = sorted({abs(lit) for clause in formula for lit in clause})
    for x in names:
        for i, j in product(range(3), repeat=2):
            if i != j:
                row = ["z"] * 3
                row[i], row[j] = x, -x
                rows.append(row)
    for c, clause in enumerate(formula):
        selector = [("d", c, i) for i in range(3)]
        rows.append(selector)
        for i, lit in enumerate(clause):
            row = [("w", c, i)] * 3
            row[i], row[(i + 1) % 3] = selector[i], -lit
            rows.append(row)
    return list(zip(*rows))


def check_reduction():
    clauses = tuple(combinations_with_replacement((-2, -1, 1, 2), 3))
    statistics = Counter()
    for m in range(3):
        for formula in combinations_with_replacement(clauses, m):
            sat = any(all(any(bits[abs(lit)-1] == (lit > 0) for lit in clause)
                          for clause in formula)
                      for bits in product((False, True), repeat=2))
            inputs = encode(formula)
            relation = (0,) + tuple(range(len(inputs[0])-1))
            for demand in TESTS + (ID3,):
                a, b = next((i, j) for i, j in edges(3) if demand[i] != demand[j])
                facts = tuple(zip(inputs, (TESTS[a], TESTS[b], TESTS[3-a-b])))
                require(decide(relation, facts, demand) == (not sat), formula, demand)
                statistics["queries"] += 1
            statistics["formulas"] += 1
            statistics["satisfiable"] += sat
    return statistics


def check_errors():
    parity = ((0, 1, 0, 1), (0, 1, 1, 0), (0, 0, 1, 1))
    for n, facts, target, error in (
        (0, (), ID3, ValueError), (1, (), (), ValueError),
        (3, [((1, 2), ID3)], ID3, ValueError),
        (3, [(ID3, (0, 0))], ID3, ValueError),
        (4, zip(parity, parity), tuple(range(4)), Unsupported),
    ):
        try:
            analyze(n, facts, target)
        except error:
            continue
        raise AssertionError((n, facts, target))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="write a fresh result file")
    parser.add_argument("--check", type=Path, help="check an existing result file")
    args = parser.parse_args()
    check_errors()
    results = {
        "all_three_outcome_profiles": check_three(),
        "all_zero_to_two_fact_multisets": check_two_facts(),
        "reduction": check_reduction(),
    }
    report = json.dumps(results, sort_keys=True, indent=2) + "\n"
    if args.check:
        require(json.loads(args.check.read_text(encoding="utf-8")) == results, results)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
    print(report, end="")


if __name__ == "__main__":
    main()

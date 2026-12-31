"""Reproducible compiler scaling runs. The fixtures have analytic answers."""

import argparse
import csv
import platform
import random
import sys
from collections import defaultdict
from contextlib import nullcontext
from itertools import product
from pathlib import Path
from statistics import median
from time import perf_counter_ns, process_time_ns

from . import ID3, PASS, IS_FALSE, IS_NULL, TESTS, analyze


def conjunction(n):
    # T, F, U are 0, 1, 2. Take n/9 disjoint copies of the nine input tuples.
    def sql_and(a, b):
        if a == 1 or b == 1:
            return 1
        return 0 if a == b == 0 else 2

    truth = tuple(sql_and(a, b) for a, b in product(ID3, repeat=2)) * (n // 9)
    facts = [(tuple(test[j] for j in truth), test) for test in (PASS, IS_FALSE)]
    return n, facts, IS_NULL, truth


def triangles(n, b):
    # In each three-point component the facts are B_i -> B_i for i=T,F,U.
    # The identity interpretation refutes any stronger per-component claim.
    # Give any remaining points their own blocks in all three inputs.
    if not 0 < 3 * b <= n:
        raise ValueError((n, b))
    facts = []
    for test in TESTS:
        labels = tuple(2 * j + v for j in range(b) for v in test)
        labels += tuple(range(2 * b, n - b))
        facts.append((labels, test))
    return n, facts, PASS, facts[0][0]


def inputs():
    for n in (9, 90, 900, 9000, 90000):
        yield "two_tests", n, 0, conjunction(n)
    for n in (12, 24, 48, 96, 192, 384):
        yield "vary_points", n, 2, triangles(n, 2)
    for b in (1, 2, 4, 6, 8, 10):
        yield "vary_blocks", 36, b, triangles(36, b)


def trial(data, b, count):
    n, facts, demand, expected = data
    wall = perf_counter_ns()
    cpu = process_time_ns()
    for _ in range(count):
        result = analyze(n, facts, demand)
    cpu = process_time_ns() - cpu
    wall = perf_counter_ns() - wall
    if result.relation != expected or result.shared_blocks != b:
        raise AssertionError((result, expected, b))
    return cpu / count, wall / count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="output CSV, default stdout")
    parser.add_argument("--runs", type=int, default=7)
    args = parser.parse_args()
    cases = list(inputs())
    print(platform.platform(), sys.version, file=sys.stderr)
    rng = random.Random(20261217)
    samples = defaultdict(list)
    with (args.out.open("w", newline="", encoding="utf-8") if args.out
          else nullcontext(sys.stdout)) as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["series", "n", "b", "repeat", "calls", "cpu_ns", "wall_ns"])
        for rep in range(args.runs + 1):
            rng.shuffle(cases)
            for series, n, b, case in cases:
                calls = max(1, 2000 // n) if b == 0 else 1
                cpu, wall = trial(case, b, calls)
                writer.writerow([series, n, b, rep, calls, round(cpu), round(wall)])
                if rep:
                    samples[series, n, b].append(cpu / 1e6)
    for key, values in sorted(samples.items()):
        print(*key, "median CPU ms", round(median(values), 5), file=sys.stderr)


if __name__ == "__main__":
    main()

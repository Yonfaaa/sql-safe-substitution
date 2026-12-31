"""Compile observation facts for one total function on finite domains.

Use one opaque block label per point.  Public results use consecutive integers
in order of first occurrence.  The three SQL outcomes are ordered T, F, U.

>>> infer(4, [((0, 0, 1, 1), PASS), ((0, 1, 0, 1), PASS)], PASS)
(0, 0, 0, 0)
>>> decide((0, 0, 1), [((0, 0, 1), IS_NULL)], ID3)
False
"""

from collections import Counter
from dataclasses import dataclass
from itertools import combinations, product


ID3 = (0, 1, 2)
PASS, IS_FALSE, IS_NULL = TESTS = ((0, 1, 1), (0, 1, 0), (0, 0, 1))


class Unsupported(ValueError):
    """The output domain needs reasoning beyond the two supported cases."""


@dataclass(frozen=True)
class Result:
    """A maximal relation with the method and its input parameters."""

    relation: tuple
    method: str
    # H is exact on the cut path and an upper bound on the three-test path.
    upper: tuple
    condition: bool
    # The last two fields apply only after contraction on the three-test path.
    points: int = 0
    shared_blocks: int = 0


def canonical(values):
    """Relabel hashable block identifiers in order of first occurrence."""
    names = {}
    return tuple(names.setdefault(value, len(names)) for value in values)


def refines(a, b):
    """Return whether every a-block is contained in a b-block."""
    if len(a) != len(b):
        raise ValueError("partitions of unequal sizes")
    image = {}
    return all(image.setdefault(i, j) == j for i, j in zip(a, b))


def _partition(values, n):
    labels = canonical(values)
    if not n or len(labels) != n:
        raise ValueError("expected a partition with %d points" % n)
    return labels


def _join(n, partitions, quotient=None):
    """Join stars on n vertices, projecting their endpoints if requested."""
    edges = [[] for _ in range(n)]
    for partition in partitions:
        center = {}
        for i, value in enumerate(partition):
            u = i if quotient is None else quotient[i]
            v = center.setdefault(value, u)
            if u != v:
                edges[u].append(v)
                edges[v].append(u)
    labels = [-1] * n
    block = 0
    for v in range(n):
        if labels[v] >= 0:
            continue
        pending = [v]
        labels[v] = block
        while pending:
            for u in edges[pending.pop()]:
                if labels[u] == -1:
                    labels[u] = block
                    pending.append(u)
        block += 1
    return tuple(labels)


def _cuts(n, facts, demand):
    size = len(demand)
    h, k = (0,) * n, (0,) * size
    for a, b in combinations(range(size), 2):
        if demand[a] != demand[b]:
            selected = [(p, q) for p, q in facts if q[a] != q[b]]
            ha = _join(n, (p for p, _ in selected))
            ka = _join(size, (q for _, q in selected))
            h = canonical(zip(h, ha))
            k = canonical(zip(k, ka))
    return h, k


def _closure(graph, assumptions, base=None):
    """Reachability from units. Complementary literals have adjacent IDs."""
    seen = bytearray(len(graph)) if base is None else base.copy()
    pending = list(assumptions)
    while pending:
        u = pending.pop()
        if seen[u ^ 1]:
            return None
        if not seen[u]:
            seen[u] = 1
            pending.extend(graph[u])
    return seen


def _forced(graph):
    """Compute all forced literals of a 2-CNF, or None on a contradiction."""
    forced = bytearray(len(graph))
    for literal in range(len(graph)):
        if _closure(graph, (literal,)) is None:
            if forced[literal]:
                return None
            forced[literal ^ 1] = 1
    return forced


def _branch(rows, variables, fixed):
    """Only two Boolean variables per point survive a shared-block guess."""
    graph = [[] for _ in range(2 * variables)]
    for p, q, key in rows:
        # At most one of p and q is true.
        graph[p].append(q ^ 1)
        graph[q].append(p ^ 1)
        if key not in fixed:
            continue
        if fixed[key]:
            graph[p].append(p ^ 1)
            graph[q].append(q ^ 1)
        else:
            graph[p ^ 1].append(q)
            graph[q ^ 1].append(p)
    return graph


def _refine(partition, graph, forced, pins):
    # For each possible true test, split by every point where it forces
    # the same test. This computes all pair agreements in one pass per pin.
    for pin in dict.fromkeys(pins):
        entailed = _closure(graph, pin, forced)
        if entailed is not None:
            partition = canonical(
                (old, all(entailed[bit] for bit in test))
                for old, test in zip(partition, pins)
            )
            if max(partition) + 1 == len(partition):
                break
    return partition


def _boolean(n, facts, demand):
    quotient = _join(n, (p for p, q in facts if q == ID3))
    points = max(quotient) + 1
    inputs = [
        _join(points, (p for p, q in facts if q == test), quotient)
        for test in TESTS
    ]
    shared = [
        [key for key, cnt in Counter(p).items() if cnt > 1]
        for p in inputs
    ]
    guessed = min(ID3, key=lambda j: len(shared[j]))
    left, right = [j for j in ID3 if j != guessed]
    a, b = inputs[left], inputs[right]
    offset = max(a) + 1
    variables = offset + max(b) + 1
    rows = [(2 * i, 2 * (offset + j), k) for i, j, k in zip(a, b, inputs[guessed])]
    pins = {
        left: [(p,) for p, q, k in rows],
        right: [(q,) for p, q, k in rows],
        guessed: [(p ^ 1, q ^ 1) for p, q, k in rows],
    }
    # Two singleton tests already determine an exact truth value.
    tests = (left, right) if demand == ID3 else (TESTS.index(demand),)
    keys = shared[guessed]
    partition = (0,) * points
    for assignment in product((False, True), repeat=len(keys)):
        graph = _branch(rows, variables, dict(zip(keys, assignment)))
        forced = _forced(graph)
        if forced is None:
            continue
        for j in tests:
            partition = _refine(partition, graph, forced, pins[j])
        if max(partition) + 1 == points:
            break
    return tuple(partition[v] for v in quotient), points, len(keys)


def analyze(n, facts, demand):
    """Infer the maximal partition and expose the algorithm used.

    Facts are (input_partition, output_partition) pairs.  An empty list
    admits every total function.  Beyond three outputs, a failed cut
    criterion raises Unsupported rather than authorizing its upper bound.
    """
    if not isinstance(n, int) or n < 1:
        raise ValueError("expected a positive input size")
    target = canonical(demand)
    if not target:
        raise ValueError("expected a nonempty output domain")
    rules = [(_partition(p, n), _partition(q, len(target))) for p, q in facts]
    h, k = _cuts(n, rules, target)
    if refines(k, target):
        return Result(h, "cut", h, True)
    if len(target) != 3:
        raise Unsupported("cut criterion failed outside a three-point output")
    relation, points, b = _boolean(n, rules, target)
    return Result(relation, "shared", h, False, points, b)


def infer(n, facts, demand):
    """Return the coarsest input partition guaranteeing the output demand."""
    return analyze(n, facts, demand).relation


def decide(relation, facts, demand):
    """Decide whether facts entail relation -> demand."""
    return refines(relation, infer(len(relation), facts, demand))

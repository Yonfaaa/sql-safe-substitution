# Compiling observation facts

The entry points in `__init__.py` accept one block label per input and
output point. The SQL truth order is true, false, unknown. Each fact is a
pair of partitions. The result of `infer(n, facts, demand)` is the coarsest
input equivalence guaranteed by the facts. `analyze` additionally reports
the algorithm, the cut upper bound, the number of quotient points and the
shared-block parameter. For outputs with more than three points an
inconclusive cut criterion raises `Unsupported`.

Run from the repository root with Python 3.10 or newer. The C audit uses
a C99 compiler named `cc` or the binary named by the `CC` environment
variable. All scripts use only the standard library.

~~~sh
python3 -B -m doctest experiments/inference/solver/__init__.py
python3 -B -m experiments.inference.solver.verify --check experiments/inference/solver/checks.json
python3 -B experiments/inference/solver/audit.py --check experiments/inference/solver/header-check.json
python3 -B -m experiments.inference.solver.benchmark --out /tmp/compiler-scaling.csv
~~~

The first sweep enumerates every normalized fact set on one through four
inputs and three outcomes. The second covers zero to two facts on up to
three inputs and four outputs, with repeated facts allowed. A separate
check compares all four proper demands on each SAT gadget to truth
assignment enumeration. The sweeps overlap, so their counts are separate.

The C audit reads `generated/transfers.h` and `generated/derivations.json`
under `experiments/inference`. To rebuild them run
`python3 -B -m experiments.inference.compile`. Execute the audit via its
file path to avoid importing any solver code. It checks the finite
abstractions supplied to the compiler. Correspondence between scalar facts
and database operations must be established separately.

`scaling.csv` retains every timing round of the archived run using
CPython 3.14.11 on x86-64 Linux. The two-test series repeats the nine
conjunction rows to vary input size. Each three-test series uses disjoint
three-point components with one fact per singleton output test and private
points elsewhere. The expected answer is checked after each timed batch.
Round zero warms up each case. The script reports median process CPU time
per call across rounds one through seven. Timing varies by machine.

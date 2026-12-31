# PostgreSQL 18.6 Prototype, Compiler, and Verification Suite

Run all commands below from the repository root. Appendix A of the paper
documents the exhaustive finite-model and C-table verification; Appendix B
documents the PostgreSQL 18.6 source audit; Appendix C documents the
artifact reconstruction protocol and extended results. All server
experiments use isolated disposable clusters and require no external
database service.

## 1. Quick Offline Verification (No PostgreSQL Server Required)

On Linux (or inside the Docker container built below), use CPython 3.11+
with a C compiler (`cc`/`gcc`). No database server, benchmark data,
network access, or third-party Python packages are required. Keep Python
assertions enabled (do not pass `-O`).

```bash
sha256sum -c SHA256SUMS
python3 -B -m experiments.inference.verify
```

This command verifies:
- SHA-256 hashes of all compiler and planner source files against `results/environment.json`.
- In-memory recompilation of `generated/transfers.h` (522 rows across 29 operator families) and `generated/derivations.json` (103 abstract operation-demand pairs, 174 rows per mode).
- Exhaustive finite-model entailment (`solver/verify.py`: 51,267 three-valued configurations / 256,335 queries, 55,764 two-test multisets, 924 3-CNF reduction queries) and local-closure stalls (`solver/local.py`: 42 four-point $M_3$ configurations / 168 queries).
- Independent C-harness audit (`solver/audit.py`: all 522 emitted C rows and 123,570 Cartesian coordinate products).
- Downward-closed merge-meet-join and one-step pairwise parity (`solver/pairwise.py`) and reachability-aware Moore partition refinement (`solver/minimization.py` across Stages 0--3, 11 concrete PostgreSQL types, and all 440 controlled witnesses).
- Primitive fact checks (`results/premises.json`), 440 live sharpness witnesses (`results/contexts.jsonl.gz`), 41 expanded catalog-audit cases (`results/catalog_audit.json`), 20 public bug-report/control cases, all 231 PostgreSQL 18.6 regression test diffs, 418 literal upstream traces, all 286 real-world query plans/digests, 3,785 counterfactual Boolean expression probes, paired planning/execution timings, and byte-for-byte agreement with the embedded TikZ figures in `paper/appendices/C_experiments.tex`.

## 2. Full From-Scratch Reproduction in Docker

Use a separate copy of the repository for a fresh measurement campaign so
the archived results remain intact.

```bash
docker build -t observation-lab experiments/inference
docker run -d --name observation-run --shm-size=1g \
  --mount "type=bind,source=$PWD,target=/repo" observation-lab
docker exec -it observation-run bash
```

Inside the container, from `/repo`:

```bash
set -eu
lab=experiments/inference
bash "$lab/build.sh" stock
bash "$lab/build.sh" inferred
bash "$lab/server.sh" inferred start
python3 -B -m experiments.inference.environment
python3 -B -m experiments.inference.solver.verify --check "$lab/solver/checks.json"
python3 -B "$lab/solver/audit.py" --check "$lab/solver/header-check.json"
python3 -B -m experiments.inference.solver.pairwise
python3 -B -m experiments.inference.solver.minimization
python3 -B -m experiments.inference.solver.benchmark --out "$lab/solver/scaling.csv"
python3 -B -m experiments.inference.semantics
python3 -B -m experiments.inference.contexts
python3 -B -m experiments.inference.catalog_audit
```

Run the PostgreSQL 18.6 official 231-file regression suite, the 20 public
bug-report/control queries, and the literal planner trace:

```bash
for mode in stock off single uniform full
do
    python3 -B "$lab/upstream/run.py" "$mode" --out "$lab/upstream/results"
done
python3 -B "$lab/upstream/audit.py"
python3 -B "$lab/upstream/trace/collect.py" --out "$lab/upstream/trace/results"
python3 -B "$lab/upstream/trace/compare.py" --source /tmp/obs/inferred/src/src/test/regress/sql
```

## 3. Public Workloads and Counterfactual Probing

Generate the DuckDB-derived TPC-H, TPC-DS (SF 0.1 and SF 1), and
PGExercises inputs in a Python 3.12 Linux x86-64 environment following
`workloads/README.md` (`workloads/data` is excluded from the archive and
regenerated on demand). Then load and run:

```bash
bash "$lab/server.sh" inferred load tpch tpcds sf1/tpcds pgexercises
python3 -B -m experiments.inference.run tpch tpcds pgexercises
python3 -B -m experiments.inference.timing
python3 -B -m experiments.inference.run sf1/tpcds --modes off full
python3 -B -m experiments.inference.run sf1/tpcds --modes off full --join-diagnostic
gcc -fPIC -shared -Werror=implicit-function-declaration \
  -I/tmp/obs/inferred/binroot/include/postgresql/server \
  -I"$lab/generated" -o /tmp/obs/probe.so "$lab/probe.c"
python3 -B -m experiments.inference.probe
python3 -B "$lab/workloads/audit.py" --planner "$lab/results"
python3 -B "$lab/workloads/extra/dashboard.py"
bash "$lab/server.sh" inferred load profile
python3 -B -m experiments.inference.run profile narrow
python3 -B "$lab/workloads/extra/dashboard.py" --planner "$lab/results"
python3 -B -m experiments.inference.dashboard
python3 -B -m experiments.inference.figures
bash "$lab/server.sh" stock start
bash "$lab/server.sh" stock load tpch tpcds pgexercises profile
python3 -B -m experiments.inference.run tpch tpcds pgexercises profile narrow --stock
bash "$lab/server.sh" stock stop
```

After a fresh campaign in a separate copy, regenerate and verify `summary.json`:

```bash
python3 -B -m experiments.inference.verify --record
python3 -B -m experiments.inference.verify
bash "$lab/server.sh" inferred stop
```

## 4. Evidence Map

| Paper Claim / Section | Files under `experiments/inference/` |
| --- | --- |
| Contract inference complexity & $M_3$ local-closure stalls (Sec. 3, App. A) | `solver/verify.py`, `solver/local.py`, `solver/checks.json`, `solver/scaling.csv` |
| 29-family offline compiler & static C lookup table (Sec. 4–5, App. A/C.1) | `compile.py`, `generated/derivations.json`, `generated/transfers.h`, `observations.inc`, `solver/audit.py` |
| Merge-meet-join / pairwise parity & Moore minimization (Sec. 3.3, 4.3, Fig. 4) | `solver/pairwise.py`, `solver/minimization.py`, `results/revision_analysis.json` |
| Primitive fact verification & negative controls (Sec. 5, App. C.2) | `semantics.py`, `results/premises.json` |
| 7 public bugs, 13 controls, 231 PG 18.6 regressions (Sec. 6.1, 6.4, App. C.3) | `upstream/public.sql`, `upstream/public.json`, `upstream/audit.py`, `upstream/results/` |
| 418 literal upstream planner traces (App. C.3–C.4) | `upstream/trace/collect.py`, `upstream/trace/compare.py`, `upstream/trace/results/` |
| 440 live sharpness witnesses & 41 catalog-audit cases (Sec. 6.3, Table 7, App. C.6) | `contexts.py`, `results/contexts.jsonl.gz`, `catalog_audit.py`, `results/catalog_audit.json` |
| 286 real-world queries & plans (Sec. 6.2, Fig. 5, App. C.4–C.5) | `run.py`, `workloads/`, `results/*.jsonl`, `results/*.plans.jsonl.gz` |
| 3,785 counterfactual Boolean expression probes (Sec. 6.3, Fig. 5b, Fig. 6) | `probe.c`, `probe.py`, `results/probe.jsonl`, `results/probe_profile.jsonl` |
| Paired planning overhead & `pg_profile` timing (Sec. 6.2, 6.4, App. C.4–C.5) | `timing.py`, `dashboard.py`, `results/time.csv`, `results/profile_times.jsonl.gz`, `results/profile_ties.json` |
| End-to-end offline verifier & figure checks | `verify.py`, `figures.py`, `results/environment.json`, `results/summary.json` |

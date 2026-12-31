# Inferring Equality Requirements for Safe Substitution in SQL Rewrites

Artifact, appendices, PostgreSQL 18.6 prototype, offline contract compiler,
formal verification suite, and archived experimental results accompanying the
PVLDB manuscript:

> **Inferring Equality Requirements for Safe Substitution in SQL Rewrites**  
> Yongfu Guo, Keye Lin, and Ziheng Wei (Wuhan University)

## Paper and Appendices

- **Main Paper (CMT Submission, 12-page body + references):** [`paper/main.pdf`](paper/main.pdf)
- **Standalone Appendices A--C:** [`paper/supplement.pdf`](paper/supplement.pdf)
  - *Appendix A:* Deferred distributive-sublattice sufficiency proof (Proposition A.1) and exhaustive finite-model / compiled-table verification.
  - *Appendix B:* Line-by-line PostgreSQL 18.6 source audit justifying all primitive semantic contracts.
  - *Appendix C:* Artifact reconstruction protocol, `pg_catalog` census, negative controls, PostgreSQL 18.6/18.7 regressions and 286-query workload breakdowns, live sharpness witnesses, 41-case catalog audit, and 90-day `pg_profile` query #147 scale study.
- **Full Combined Manuscript (Body + References + Appendices A--C):** [`paper/dist/main.pdf`](paper/dist/main.pdf)

## Quick Offline Verification (No PostgreSQL Server Required)

Requires Linux (or Docker) with Python 3.11+ and a C compiler (`cc`/`gcc`).
Run from the repository root:

```bash
sha256sum -c SHA256SUMS
python3 -B -m experiments.inference.verify
```

This single command verifies:
1. File integrity across the entire repository (`SHA256SUMS`) and pinned source digests (`experiments/inference/results/environment.json`).
2. Exact in-memory recompilation of `experiments/inference/generated/transfers.h` (522 C table rows across 29 operator families) and `generated/derivations.json` (103 abstract operation-demand pairs, 174 rows per mode).
3. Exhaustive finite-model entailment across all 51,267 normalized three-valued configurations (256,335 queries), 55,764 two-test multisets, 924 3-CNF $\mathsf{coNP}$-hardness reduction queries, and local-closure stalls on 42 four-point $M_3$ configurations (168 queries).
4. Independent C-harness audit of all 522 emitted C table rows against 123,570 Cartesian coordinate products (`solver/audit.py`).
5. Exactness of downward-closed merge-meet-join and one-step pairwise inference across all 29 operator families (`solver/pairwise.py`) and reachability-aware Moore partition refinement across Stages 0--3 and 11 concrete PostgreSQL types (`solver/minimization.py`).
6. All archived experimental claims: primitive contracts and negative controls (`premises.json`), 7 reproduced bugs and 13 controls, all 231 PostgreSQL 18.6 regression diffs, 418 literal upstream traces, 440 live sharpness witnesses (`contexts.jsonl.gz`), 41 expanded catalog-audit cases (`catalog_audit.json`), all 286 real-world query plans/digests, 3,785 counterfactual Boolean expression probes, paired planning-time overhead, and byte-for-byte agreement with the embedded TikZ plots in `paper/appendices/C_experiments.tex`.

To additionally audit the archived 90-day `pg_profile` query #147 scale study (337 probed windows, 31 timed windows, three-way Stock/Off/Full plans and multiset hashes; requires Node.js 20+):

```bash
node paper/pg-scale/range90/verify.mjs
```

## Repository Structure

```text
.
├── README.md                              # Overview, offline verification, and reproduction guide
├── LICENSE                                # MIT license (third-party fixtures retain upstream licenses)
├── SHA256SUMS                             # SHA-256 manifest of every file in this repository
├── paper/
│   ├── main.pdf                           # Main paper (12-page body + references)
│   ├── supplement.pdf                     # Standalone Appendices A-C
│   ├── dist/main.pdf                      # Combined manuscript with Appendices A-C
│   ├── main.tex, acmart.cls, pvldb.sty    # Official PVLDB Vol. 20 LaTeX root and style files
│   ├── build.ps1                          # LaTeX compilation and PVLDB preflight check script
│   ├── sections/                          # Main body sections (00_abstract .. 08_conclusion, references)
│   ├── appendices/                        # Appendices A-C (A_verification, B_sources, C_experiments)
│   ├── pg-replay/                         # Independent stock PostgreSQL 18.6 / 18.7 replay & barrier checks
│   └── pg-scale/                          # 90-day synthetic pg_profile query #147 scale study (Appendix C.7)
└── experiments/inference/
    ├── README.md                          # Complete Docker build & from-scratch reproduction instructions
    ├── Dockerfile, build.sh, server.sh    # Isolated PostgreSQL 18.6 build (stock + inferred) and cluster scripts
    ├── install.py, observations.inc       # PostgreSQL 18.6 planner integration (3 rewrite sites, 29 families)
    ├── compile.py, generated/             # Offline contract compiler, static C lookup table (transfers.h), traces
    ├── solver/                            # Finite-model verifier, C-table auditor, pairwise & Moore minimization
    ├── semantics.py, contexts.py, catalog_audit.py, probe.c, probe.py, run.py, timing.py, dashboard.py, verify.py
    ├── upstream/                          # 20 public bug-report/control cases, 231 PG 18.6 regressions, literal traces
    ├── workloads/                         # TPC-H, TPC-DS, PGExercises, and pg_profile 4.16 scripts & manifests
    └── results/                           # Archived measurements, plans, multiset digests, and summary.json
```

## Full From-Scratch Reproduction

- **PostgreSQL 18.6 prototype, regressions, workloads, and probes:** see [`experiments/inference/README.md`](experiments/inference/README.md).
- **Independent stock PostgreSQL 18.6 / 18.7 multiset replay:** see [`paper/pg-replay/README.md`](paper/pg-replay/README.md).
- **90-day `pg_profile` query #147 scale study:** see [`paper/pg-scale/range90/README.md`](paper/pg-scale/range90/README.md).
- **Compiling the paper from LaTeX:** run `.\paper\build.ps1 -Submission` (separate `main.pdf` and `supplement.pdf`) or `.\paper\build.ps1` (combined `dist/main.pdf`) on Windows, or run `pdflatex main.tex` three times inside `paper/` on Linux.

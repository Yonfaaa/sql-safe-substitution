# 90-Day Scale Study (`pg_profile` Query #147)

This directory archives the three-way (`Stock` / `Off` / `Full`) scale and
multiset sanity check on unmodified `pg_profile` 4.16 dashboard query #147
reported in Section 6.4 and Appendix C.7 of the paper.

## Overview and Scope

We populate a synthetic 90-day monitoring repository (`../large.sql`, one
sample per minute: 129,601 samples, 100 databases per sample, 12,960,100
rows in `sample_stat_database`, ~4.84 GB with indexes) and evaluate query
#147 across three PostgreSQL 18.6 configurations sharing identical schema,
data directory, and planner statistics (`run/pg147-stats.sql`):

- **Stock:** Unmodified upstream PostgreSQL 18.6 compiled from source.
- **Off (`congru.mode=off`):** Instrumented PostgreSQL 18.6 with the checker
  disabled.
- **Full (`congru.mode=full`):** Instrumented PostgreSQL 18.6 enabling
  certified inner-join predicate copying on `INT4OID sample_id` under $B_\mathsf{T}$.
- **Single (`congru.mode=single`):** Checked across all 337 probed windows;
  emits identical cost-free plans to `Full` everywhere.

Because the copied predicate is an `INT4OID` `BETWEEN` range under $B_\mathsf{T}$,
every guarded policy (`Single-fact`, `NoFunc`, and `Compiled`/`Full`)
certifies the exact same copy. All access-path transitions come from
PostgreSQL's own cost model, confirming that semantic certification and
cost-based path selection should remain decoupled.

## Key Archived Measurements (`run/summary.csv`)

| Window | Share | Stock (ms) | Off (ms) | Full (ms) | Stock / Full | `sd` Scan (Stock $\to$ Full) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 13 min | 0.010% | 0.72 | 0.69 | 2.83 | 0.26x | Index $\to$ Index |
| 15 min | 0.012% | 0.81 | 0.76 | 1.66 | 0.50x | Index $\to$ Index |
| 1 h | 0.046% | 2.58 | 2.58 | 6.06 | 0.42x | Index $\to$ Index |
| 1,362 min* | 1.051% | 44.82 | 45.42 | 74.01 | 0.61x | Index $\to$ Index |
| 1,363 min* | 1.052% | 1,506.79 | 1,495.88 | 74.66 | **20.22x** | Seq $\to$ Index |
| 1 day | 1.111% | 1,508.42 | 1,497.13 | 67.42 | **22.40x** | Seq $\to$ Index |
| 7 days | 7.778% | 1,897.05 | 1,911.63 | 390.81 | **4.84x** | Seq $\to$ Index (no sort) |
| 9 days (10%) | 10.000% | 2,013.56 | 1,995.77 | 781.47 | 2.57x | Seq $\to$ Bitmap Heap |
| 30 days | 33.333% | 3,244.67 | 3,248.46 | 2,561.62 | 1.27x | Seq $\to$ Bitmap Heap |
| 90 days | 100.000% | 6,779.46 | 6,762.38 | 6,870.72 | 0.99x | Seq $\to$ Seq |

*\*Adjacent 1-minute probes bracketing Stock PostgreSQL's Index-to-Seq Scan
transition on `sample_stat_database`.*

- **Plan parity & multiset soundness:** Across all 337 probed windows,
  `Stock` and `Off` emit identical cost-free plans (cross-window median
  `Stock/Off` timing ratio `1.005`), `Single` and `Full` emit identical
  cost-free plans, and all 31 timed windows (27 scheduled + 2 current edge
  probes + 2 legacy cross-checks at 1,224/1,225 min) match in exact row count
  and two-seed multiset hashes (`run/checks.json`).
- **Statistics sensitivity (`plan-replay/stats-samples/`):** Re-running
  `ANALYZE` ten independent times yields Index-to-Seq transition points
  ranging from 1,306 to 1,434 minutes, confirming that exact cutoff locations
  depend on sampled statistics while the qualitative regime behavior persists.
- **Binary provenance note:** `run/environment.json` records the unmodified
  upstream `Stock` PostgreSQL 18.6 binary (`7ee4a3dc...`, identical to
  `experiments/inference/results/environment.json`) alongside the December 27
  research build (`6eec13a9...`, 19-family catalog). The subsequent December 28
  catalog expansion to 29 families (`bf881602...`) does not alter `INT4OID`
  `CMP` handling or query #147 plans.

## Offline Verification and Replay

To verify all archived plans, 5-round alternating timings, multiset hashes,
and CSV summaries offline (requires Node.js 20+):

```bash
node paper/pg-scale/range90/verify.mjs
```

To re-run plans or full three-way timings from scratch (requires PowerShell
7.4+, Docker with `postgres:18.6-alpine`, the built `observation-run`
container from `experiments/inference/README.md`, and generated `pg_profile`
inputs under `experiments/inference/workloads/extra/data/repository.sql`):

```powershell
# Re-verify all 337 cost-free plans against archived statistics
./paper/pg-scale/range90/replay.ps1 -PlansOnly

# Run full three-way timing and multiset hash verification
./paper/pg-scale/range90/replay.ps1

# Re-verify the 10 archived ANALYZE statistics samples
./paper/pg-scale/range90/replay.ps1 -PlansOnly -Sensitivity Replay
```

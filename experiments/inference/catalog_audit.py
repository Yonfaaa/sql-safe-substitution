"""Live PostgreSQL 18.6 verification of the expanded 29-family audited catalog.

Exercises every newly admitted scalar/predicate family across numeric, float8,
text (ICU and C collations), jsonb, interval, date/timestamp, inet, exact
arithmetic, safe widening casts, LIKE, substring, and uncorrelated SubLinks.
Checks exact A(Q, D) multiset correctness and policy separations across
off, single, uniform (NoFunc), and full (Compiled).
"""

from collections import Counter
import json
from pathlib import Path

from .run import RESULTS, session

CASES = [
    # (id, type, coll, vals_sql, site, pred_sql, expect_full, expect_single, expect_uniform)
    # 1. CANON vs ABS on numeric (1.0 vs 1.00)
    ("num_canon_scale_trunc", "numeric", "", "('1.0'::numeric),('1.00'::numeric)",
     "window", "scale(trunc(k)) = 0", True, True, True),
    ("num_abs_scale_blocked", "numeric", "", "('1.0'::numeric),('1.00'::numeric)",
     "window", "scale(abs(k)) = 1", False, False, False),
    ("num_canon_sign", "numeric", "", "('1.0'::numeric),('1.00'::numeric),('NaN'::numeric)",
     "window", "sign(k) = 1", True, True, True),
    ("num_canon_trim_scale", "numeric", "", "('1.0'::numeric),('1.00'::numeric)",
     "window", "scale(trim_scale(k)) = 0", True, True, True),
    ("num_bin_canon_round2", "numeric", "", "('1.0'::numeric),('1.00'::numeric)",
     "window", "scale(round(k, 2)) = 2", True, True, True),
    # 2. MINSCALE vs SCALE on numeric
    ("num_minscale_eq", "numeric", "", "('1.0'::numeric),('1.00'::numeric),('NaN'::numeric)",
     "window", "min_scale(k) = 0", True, True, True),
    ("num_scale_eq_blocked", "numeric", "", "('1.0'::numeric),('1.00'::numeric)",
     "window", "scale(k) = 1", False, False, False),
    # 3. Cross-type cast lifting numeric to 4 live classes (scale(k)::numeric)
    ("num_scale_cast_eq_blocked", "numeric", "", "('1.0'::numeric),('1.00'::numeric)",
     "window", "(scale(k)::numeric) = 1", False, False, False),
    ("num_scale_cast_isnull", "numeric", "", "('1.0'::numeric),('1.00'::numeric),('NaN'::numeric)",
     "window", "(scale(k)::numeric) IS NULL", True, True, False),
    # 4. Exact numeric arithmetic (BIN_G) vs unsound numeric_div
    ("num_arith_mul", "numeric", "", "('1.0'::numeric),('1.00'::numeric)",
     "window", "(k * 2.0) > 1", True, True, False),
    ("num_arith_div_blocked", "numeric", "", "('1.0'::numeric),('1.000000000000000000000'::numeric)",
     "window", "(k / 3.0) = 0.33333333333333333333", False, False, False),
    # 5. float8 CANON (sign) vs ABS (ceil)
    ("flt_canon_sign", "double precision", "", "('0.0'::float8),('-0.0'::float8),('NaN'::float8)",
     "window", "sign(k) = 0", True, True, True),
    ("flt_abs_ceil", "double precision", "", "('0.0'::float8),('-0.0'::float8)",
     "window", "ceil(k) = 0", True, True, False),
    # 6. interval: ISFINITE (2-fact!) and BIN_GI (date + interval trap!)
    ("intv_isfinite_pos", "interval", "", "('1 day'::interval),('24 hours'::interval),('infinity'::interval)",
     "window", "isfinite(k)", True, True, True),
    ("intv_isfinite_not", "interval", "", "('1 day'::interval),('24 hours'::interval),('infinity'::interval)",
     "window", "NOT isfinite(k)", True, False, True),
    ("intv_isfinite_key", "interval", "", "('1 day'::interval),('24 hours'::interval),('infinity'::interval)",
     "key", "isfinite(k)", True, False, True),
    ("intv_date_plus_blocked", "interval", "", "('1 month'::interval),('30 days'::interval)",
     "window", "(date '2024-01-31' + k) = timestamp '2024-02-29 00:00:00'", False, False, False),
    ("intv_date_plus_isnull", "interval", "", "('1 month'::interval),('30 days'::interval),(NULL::interval)",
     "window", "(date '2024-01-31' + k) IS NULL", True, True, False),
    ("date_minus_const_intv", "date", "", "('2024-01-31'::date),('2024-02-15'::date)",
     "window", "(k - interval '14 days') > timestamp '2024-01-20 00:00:00'", True, True, True),
    # 7. date/timestamp extract
    ("ts_extract_year", "timestamp", "", "('2024-01-01'::timestamp),('infinity'::timestamp)",
     "window", "extract(year FROM k) = 2024", True, True, True),
    ("ts_extract_dow_isnull", "timestamp", "", "('2024-01-01'::timestamp),('infinity'::timestamp)",
     "window", "extract(dow FROM k) IS NULL", True, True, True),
    # 8. jsonb: typeof (CANON), pretty (LENGTH), contains (CMP), exists (PRED_GI, 2-fact!)
    ("jb_typeof", "jsonb", "", "('1.0'::jsonb),('1.00'::jsonb)",
     "window", "jsonb_typeof(k) = 'number'", True, True, True),
    ("jb_pretty_eq_blocked", "jsonb", "", "('1.0'::jsonb),('1.00'::jsonb)",
     "window", "jsonb_pretty(k) = '1.0'", False, False, False),
    ("jb_pretty_isnull", "jsonb", "", "('1.0'::jsonb),('1.00'::jsonb),(NULL::jsonb)",
     "window", "jsonb_pretty(k) IS NULL", True, True, False),
    ("jb_contains_pos", "jsonb", "", "('{\"a\":1.0}'::jsonb),('{\"a\":1}'::jsonb)",
     "window", "k @> '{\"a\":1}'::jsonb", True, True, True),
    ("jb_contains_not", "jsonb", "", "('{\"a\":1.0}'::jsonb),('{\"a\":1}'::jsonb)",
     "window", "NOT (k @> '{\"a\":2}'::jsonb)", True, False, True),
    ("jb_exists_pos", "jsonb", "", "('{\"a\":1.0}'::jsonb),('{\"a\":1}'::jsonb)",
     "window", "k ? 'a'", True, True, True),
    ("jb_exists_not", "jsonb", "", "('{\"a\":1.0}'::jsonb),('{\"a\":1}'::jsonb)",
     "window", "NOT (k ? 'b')", True, False, True),
    ("jb_exists_key", "jsonb", "", "('{\"a\":1.0}'::jsonb),('{\"a\":1}'::jsonb)",
     "key", "k ? 'a'", True, False, True),
    # 9. ICU text vs deterministic C text (LIKE, substr, strpos, upper, negative length guard)
    ("icu_like_blocked", "text", "obs_root", "('é'::text),(E'e\\u0301'::text)",
     "window", "k LIKE 'e%'", False, False, False),
    ("icu_like_isunk", "text", "obs_root", "('é'::text),(E'e\\u0301'::text),(NULL::text)",
     "window", "(k LIKE 'e%') IS UNKNOWN", True, True, False),
    ("icu_substr3_blocked", "text", "obs_root", "('é'::text),(E'e\\u0301'::text)",
     "window", "substr(k, 1, 1) = 'e'", False, False, False),
    ("icu_substr3_isnull", "text", "obs_root", "('é'::text),(E'e\\u0301'::text),(NULL::text)",
     "window", "substr(k, 1, 1) IS NULL", True, True, False),
    ("icu_substr3_neglen_blocked", "text", "obs_root", "('é'::text),(E'e\\u0301'::text)",
     "window", "substr(k, 1, -1) IS NULL", False, False, False),
    ("icu_strpos_blocked", "text", "obs_root", "('é'::text),(E'e\\u0301'::text)",
     "window", "strpos(k, 'e') > 0", False, False, False),
    ("icu_strpos_isnull", "text", "obs_root", "('é'::text),(E'e\\u0301'::text),(NULL::text)",
     "window", "strpos(k, 'e') IS NULL", True, True, False),
    ("c_like_pass", "text", "C", "('abc'::text),('def'::text)",
     "window", "k LIKE 'a%'", True, True, True),
    ("c_substr3_pass", "text", "C", "('abc'::text),('def'::text)",
     "window", "substr(k, 1, 2) = 'ab'", True, True, True),
    ("c_upper_pass", "text", "C", "('abc'::text),('def'::text)",
     "window", "upper(k) = 'ABC'", True, True, True),
    ("c_startswith_pass", "text", "C", "('abc'::text),('def'::text)",
     "window", "starts_with(k, 'a')", True, True, True),
    # 10. inet (equalimage)
    ("inet_text_cast", "inet", "", "('192.168.1.1/32'::inet),('192.168.1.1'::inet)",
     "window", "text(k) = '192.168.1.1/32'", True, True, True),
]


def build_sql(site, pred):
    if site == "window":
        return f"SELECT i, n FROM (SELECT i, k, count(*) OVER (PARTITION BY k) n FROM t) w WHERE {pred}"
    if site == "key":
        return f"SELECT count(*) FROM (SELECT k FROM t GROUP BY k, ({pred})) s"
    raise ValueError(site)


def oracle(c, site, pred):
    rows = c.execute(f"SELECT i, dense_rank() OVER (ORDER BY k), ({pred}) FROM t ORDER BY i").fetchall()
    if site == "key":
        return [(len(set((g, v) for _, g, v in rows)),)]
    groups = {}
    for i, g, v in rows:
        groups.setdefault(g, []).append((i, v))
    out = []
    for grp in groups.values():
        n = len(grp)
        for i, v in grp:
            if v is True:
                out.append((i, n))
    return sorted(out)


def run():
    results = []
    with session() as c:
        c.execute("SET timezone='UTC'")
        c.execute("SET congru.mode='off'")
        c.execute("CREATE COLLATION pg_temp.obs_root (provider = icu, locale = 'und-u-ks-level2', deterministic = false)")
        notices = []
        c.add_notice_handler(lambda n: notices.append(n.message_primary)
                             if n.message_primary.startswith("obs ") else None)
        for cid, typ, coll, vals_sql, site, pred, exp_f, exp_s, exp_u in CASES:
            co = ' COLLATE "C"' if coll == "C" else (f" COLLATE pg_temp.{coll}" if coll else "")
            c.execute("DROP TABLE IF EXISTS pg_temp.t")
            c.execute(f"CREATE TEMP TABLE t(i integer GENERATED ALWAYS AS IDENTITY, k {typ}{co})")
            c.execute(f"INSERT INTO t(k) VALUES {vals_sql}")
            q = build_sql(site, pred)
            is_err_guard = (cid == "icu_substr3_neglen_blocked")
            want = None if is_err_guard else oracle(c, site, pred)
            rec = dict(id=cid, type=typ, coll=coll, site=site, pred=pred, modes={})
            for mode, exp_ok in (("off", None), ("full", exp_f), ("single", exp_s), ("uniform", exp_u)):
                c.execute(f"SET congru.mode='{mode}'")
                c.execute("SET congru.trace='on'")
                notices.clear()
                plan = c.execute("EXPLAIN (COSTS OFF, FORMAT JSON) " + q).fetchone()[0][0]["Plan"]
                evs = list(notices)
                c.execute("SET congru.trace='off'")
                approved = any(ev.split()[1] in ("push", "key") and ev.split()[2] == "1" for ev in evs)
                if mode != "off":
                    assert approved == exp_ok, (cid, mode, approved, exp_ok, evs)
                if is_err_guard:
                    ok = True
                    got = None
                else:
                    got = sorted(c.execute(q).fetchall())
                    ok = (got == want)
                    if mode != "off":
                        assert ok, (cid, mode, got, want)
                rec["modes"][mode] = dict(approved=approved, ok=ok)
            results.append(rec)
    summary = {
        "total_cases": len(results),
        "native_wrong_answers": [r["id"] for r in results if not r["modes"]["off"]["ok"]],
        "full_wrong_answers": sum(not r["modes"]["full"]["ok"] for r in results),
        "full_approved": sum(r["modes"]["full"]["approved"] for r in results),
        "single_approved": sum(r["modes"]["single"]["approved"] for r in results),
        "uniform_approved": sum(r["modes"]["uniform"]["approved"] for r in results),
        "cases": results,
    }
    (RESULTS / "catalog_audit.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "cases"}, indent=2))


if __name__ == "__main__":
    run()

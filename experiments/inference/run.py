"""Execute unchanged upstream templates. Log one record for each template and mode."""
from pathlib import Path
import os
import hashlib
import json
import argparse
import gzip
import random
import time

HERE = Path(__file__).resolve().parent
RESULTS = HERE/"results"
MODES = ("off","single","uniform","direct","same","full")


def session(db="postgres", build="inferred"):
    import psycopg
    return psycopg.connect(host=f"{os.getenv('LAB','/tmp/obs')}/{build}/socket",
                           port=56444, dbname=db, user="postgres", prepare_threshold=None,
                           autocommit=True, options="-c statement_timeout=120000 -c client_min_messages=notice")


def h(x):
    return hashlib.sha256(x).hexdigest()


def exec_rows(conn,sql):
    # Consume COPY records in text format. Embedded tabs and newlines are
    # escaped, and \N (NULL) is distinct from the text '\\N'.
    rows = []
    with conn.cursor() as cur, cur.copy("COPY ("+sql+") TO STDOUT") as copy:
        for row in copy:
            rows.append(h(row))
    return len(rows),h("".join(sorted(rows)).encode()),h("".join(rows).encode())


def event(s):
    _,site,ok,n,j,r = s.split()
    return [site,int(ok),int(n),int(j),r]


def record(conn,events,mode,sql):
    conn.execute("SET congru.mode = '"+mode+"'")
    conn.execute("SET congru.trace = 'on'")
    events.clear()
    plan=conn.execute("EXPLAIN (FORMAT JSON, COSTS OFF) "+sql).fetchone()[0][0]["Plan"]
    ev=[event(s) for s in events]
    conn.execute("SET congru.trace = 'off'")
    nr,bag,seq=exec_rows(conn,sql)
    return dict(events=ev,plan=h(json.dumps(plan,sort_keys=True).encode()),n=nr,
                bag=bag,seq=seq),plan


def execute(suite,db,queries,modes,build="inferred",path=RESULTS,timeout=120,disable_loops=False):
    import psycopg
    rng = random.Random(93475)
    path.mkdir(exist_ok=True,parents=True)
    events=[]
    with session(db,build) as c, (path/(suite+".jsonl")).open("w") as f, \
            gzip.open(path/(suite+".plans.jsonl.gz"),"wt",encoding="utf8") as p:
        c.execute(f"SET statement_timeout={int(timeout)*1000}")
        if disable_loops:
            c.execute("SET enable_nestloop=off")
        c.add_notice_handler(lambda n:events.append(n.message_primary)
                             if n.message_primary.startswith("obs ") else None)
        for q,sql in queries:
            sql=sql.strip().rstrip(";")
            row=dict(id=q,sql=h(sql.encode()),runs={})
            order=list(modes)
            rng.shuffle(order)
            for m in order:
                t=time.monotonic()
                try:
                    r,plan=record(c,events,m,sql)
                    row["runs"][m]=r
                    p.write(json.dumps([q,m,plan],separators=(",",":"))+"\n")
                except psycopg.Error as e:
                    row["runs"][m]=dict(error=e.sqlstate,detail=str(e)[:250])
                    print(q,m,e,flush=True)
                row["runs"][m]["wall"]=round(time.monotonic()-t,4)
            f.write(json.dumps(row,separators=(",",":"))+"\n")
            f.flush()
            print(suite,q,[(m,len(v.get("events",[])),v.get("n")) for m,v in row["runs"].items()
                           if m=="full"],flush=True)


def load(suite):
    extra=suite in ("profile","narrow")
    folder=HERE/("workloads/extra/data" if extra else "workloads/data")/suite/"queries"
    qs=[(f.stem,f.read_text()) for f in sorted(folder.glob("*.sql"))]
    assert len(qs)==dict(tpch=22,tpcds=99,pgexercises=62,sf1_tpcds=99,
                          profile=163,narrow=163)[suite.replace("/","_")]
    return qs


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("suites",nargs="+")
    ap.add_argument("--modes",nargs="+",default=MODES, choices=MODES)
    ap.add_argument("--out",type=Path,default=RESULTS)
    ap.add_argument("--stock",action="store_true",help="cross-check with unmodified PostgreSQL")
    ap.add_argument("--retry",action="store_true",help="Rerun timed-out pairs with a 30-minute allowance")
    ap.add_argument("--join-diagnostic",action="store_true",help="Recheck timeout statements with nested loops discouraged")
    opts=ap.parse_args()
    for suite in opts.suites:
        name=suite.replace("/","_")
        db="profile" if name=="narrow" else name
        if opts.stock:
            execute("stock_"+name,db,load(suite),["off"],build="stock",path=opts.out)
        elif opts.retry or opts.join_diagnostic:
            previous=[json.loads(r) for r in (opts.out/(name+".jsonl")).read_text().splitlines()]
            missed={r["id"] for r in previous if any(v.get("error")=="57014" for v in r["runs"].values())}
            if missed:
                suffix="_join" if opts.join_diagnostic else "_retry"
                execute(name+suffix,db,[(i,q) for i,q in load(suite) if i in missed],
                        opts.modes,path=opts.out,timeout=120 if opts.join_diagnostic else 1800,
                        disable_loops=opts.join_diagnostic)
        else:
            execute(name,db,load(suite),opts.modes,path=opts.out)

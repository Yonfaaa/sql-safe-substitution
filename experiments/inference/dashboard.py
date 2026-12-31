"""Measure all distinct SQL strings from the six upstream dashboards."""
import json
from collections import Counter
import gzip
import random
from statistics import median,quantiles
from .run import session,load,RESULTS,MODES,h
from .summarize import rows


def scans(p):
    loops=p.get("Actual Loops",0)
    n=0
    if "Relation Name" in p and p["Node Type"] in ("Seq Scan","Index Scan","Index Only Scan","Bitmap Heap Scan"):
        n=(p["Actual Rows"]+p.get("Rows Removed by Filter",0)+p.get("Rows Removed by Index Recheck",0))*loops
    return n+sum(scans(ch) for ch in p.get("Plans",()))


def distinct(suite):
    seen=set()
    for record in rows(suite):
        if record["sql"] not in seen:
            yield record
        seen.add(record["sql"])


def run():
    rng=random.Random(30573)
    ties=[]
    with session("profile") as c, gzip.open(RESULTS/"profile_times.jsonl.gz","wt") as t:
        c.execute("SET congru.trace='off'")
        for suite in ("profile","narrow"):
            sql=dict(load(suite))
            records=list(distinct(suite))
            for r in rows(suite):
                if len(set(z["seq"] for z in r["runs"].values()))==1:continue
                q=sql[r["id"]].strip().rstrip(";").strip()
                assert q.lower().endswith("order by time")
                seen={}
                for m in MODES:
                    c.execute(f"SET congru.mode='{m}'")
                    cursor=c.execute(q)
                    pos=[d.name for d in cursor.description].index("time")
                    result=cursor.fetchall()
                    ts=[a[pos] for a in result]
                    assert ts==sorted(ts)
                    seen[m]=dict(order=[str(ts_) for ts_ in ts],
                                 items=sorted(h(str(a).encode()) for a in result))
                assert all(a==seen["off"] for a in seen.values())
                ties.append([suite,r["id"],seen["off"],list(seen)])
            for i in range(-2,11):
                rng.shuffle(records)
                for r in records:
                    pair=["off","full"]
                    rng.shuffle(pair)
                    v={"suite":suite,"id":r["id"],"pair":i,"order":pair,"runs":{}}
                    for m in pair:
                        c.execute(f"SET congru.mode='{m}'")
                        p=c.execute("EXPLAIN (ANALYZE, BUFFERS, SUMMARY ON, TIMING OFF, FORMAT JSON) "+sql[r["id"]]).fetchone()[0][0]
                        v["runs"][m]={"execution":p["Execution Time"],"planning":p["Planning Time"],
                                      "scan_rows":scans(p["Plan"]),"buffers":p["Plan"]["Shared Hit Blocks"]+p["Plan"]["Shared Read Blocks"]}
                        if i==0:
                            v["runs"][m]["plan"]=p["Plan"]
                    t.write(json.dumps(v,separators=(",",":"))+"\n")
    (RESULTS/"profile_ties.json").write_text(json.dumps(ties,separators=(",",":"))+"\n")


def report():
    with gzip.open(RESULTS/"profile_times.jsonl.gz","rt") as f:
        seq=[json.loads(line) for line in f]
    ties=json.loads((RESULTS/"profile_ties.json").read_bytes())
    for suite,key,trace,modes in ties:
        assert trace["order"]==sorted(trace["order"]) and tuple(modes)==MODES
        assert len(trace["items"])==len(trace["order"])
    assert len(seq)==2*103*13
    out={}
    for suite in ("profile","narrow"):
        raw=list(rows(suite))
        unique=list(distinct(suite))
        assert len(unique)==103 and len(raw)==163
        assert {r["id"] for r in raw if len(set(v["seq"] for v in r["runs"].values()))>1}=={v[1] for v in ties if v[0]==suite}
        changed=[]
        for r in unique:
            assert len(set(z["bag"] for z in r["runs"].values()))==1
            if r["runs"]["off"]["plan"]!=r["runs"]["full"]["plan"]:
                changed.append(r)
        def measure(group):
            metrics={"exec_ratio":[],"planning_diff":[],"scan_ratio":[],"buffer_ratio":[],"total_ratio":[],
                     "native_exec_us":[],"joint_exec_us":[],"paired_diff_us":[]}
            counts=Counter()
            for rec in group:
                obs=[line["runs"] for line in seq if line["id"]==rec["id"] and line["suite"]==suite and line["pair"]>=0]
                assert len(obs)==11
                def ratio(name):
                    return median(v["full"][name]/v["off"][name] for v in obs)
                metrics["exec_ratio"].append(ratio("execution"))
                metrics["native_exec_us"].append(1000*median(x["off"]["execution"] for x in obs))
                metrics["joint_exec_us"].append(1000*median(x["full"]["execution"] for x in obs))
                metrics["paired_diff_us"].append(1000*median(x["full"]["execution"]-x["off"]["execution"] for x in obs))
                metrics["planning_diff"].append(1000*median(v["full"]["planning"]-v["off"]["planning"] for v in obs))
                for name,col in (("scan_rows","scan_ratio"),("buffers","buffer_ratio")):
                    if all(v["off"][name] for v in obs):metrics[col].append(ratio(name))
                metrics["total_ratio"].append(median((v["full"]["planning"]+v["full"]["execution"])/
                   (v["off"]["planning"]+v["off"]["execution"]) for v in obs))
                counts["nonempty"]+=int(rec["runs"]["full"]["n"]>0)
                counts["lookup"]+=int(any(row[2] for row in rec["runs"]["full"]["events"]))
            return dict(n=len(group),**counts,**{k:[round(v,5) for v in quantiles(vals,method="inclusive")] for k,vals in metrics.items() if len(vals)>=2})
        out[suite]=dict(all=measure(unique),changed=measure(changed))
    return out


if __name__=="__main__":
    run()
    print(report())

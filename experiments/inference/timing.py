"""Paired planning measurements. Use the experimental binary with tracing off."""
import csv
import random
import statistics as stats
from .run import RESULTS,load,session
from .summarize import read

SUITES=("tpch","tpcds","pgexercises")


def pairs(c,q,method,rounds,rng,execute):
    mode=("ANALYZE, TIMING OFF, " if execute else "")
    stmt="EXPLAIN ("+mode+"SUMMARY ON, FORMAT JSON) "+q
    for i in range(-2,rounds):
        order=method.split("/")
        rng.shuffle(order)
        vals=[]
        for m in order:
            c.execute(f"SET congru.mode='{m}'")
            detail=c.execute(stmt).fetchone()[0][0]
            vals.append(detail["Execution Time" if execute else "Planning Time"])
        yield [i,*order,*vals]


def collect():
    rng=random.Random(5744)
    with (RESULTS/"time.csv").open("w",newline="") as f:
        w=csv.writer(f)
        w.writerow(["suite","id","metric","round","left","right","left_ms","right_ms"])
        for suite in SUITES:
            group=read(suite)["ids"]
            changed=set(group.get("plan_off",[])) | set(group.get("plan_same",[]))
            with session(suite) as c:
                c.execute("SET congru.trace='off'")
                for q,sql in load(suite):
                    for row in pairs(c,sql,"off/full",11,rng,False):
                        w.writerow([suite,q,"planning",*row])
                    if q in changed:
                        for other in ["off","same"]:
                            for row in pairs(c,sql,other+"/full",9,rng,True):
                                w.writerow([suite,q,"execution_"+other,*row])
                                f.flush()


def summarize():
    data={}
    with (RESULTS/"time.csv").open() as f:
        for row in csv.DictReader(f):
            obs={row["left"]:float(row["left_ms"]),row["right"]:float(row["right_ms"])}
            if int(row["round"])<0: continue
            data.setdefault((row["metric"],row["suite"],row["id"]),[]).append(obs)
    result={}
    for suite in SUITES+("all",):
        d=[v for (m,s,k),v in data.items() if m=="planning" and (suite==s or suite=="all")]
        assert all(len(v)==11 for v in d)
        vals=[stats.median([(x["full"]-x["off"])*1000 for x in v]) for v in d]
        result[suite]={"queries":len(vals),"median_us":stats.median(vals),
                       "q1q2q3_us":stats.quantiles(vals,method="inclusive"),
                       "off_us":stats.median([stats.median([x["off"] for x in v]) for v in d])*1000,
                       "p95_us":stats.quantiles(vals,n=100,method="inclusive")[94]}
    for (m,s,q),v in data.items():
        if not m.startswith("execution_"):continue
        assert len(v)==9
        other=m.split("_")[1]
        result[s+q+other]={k:stats.median([x[k] for x in v]) for k in (other,"full")}
        result[s+q+other]["q1q2q3_ratio"]=stats.quantiles([x["full"]/x[other] for x in v],method="inclusive")
    return result


if __name__=="__main__":
    collect()
    print(summarize())

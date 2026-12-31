"""Reconstruct counts from plan and answer traces without a server."""
import gzip
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
R=HERE/"results"


def rows(suite):
    return list(map(json.loads,(R/(suite+".jsonl")).read_text().splitlines()))


def read(suite,check=True):
    records=rows(suite)
    plans={}
    if check:
        with gzip.open(R/(suite+".plans.jsonl.gz"),"rt") as fp:
            for line in fp:
                k,m,pl=json.loads(line)
                plans[k,m]=sha256(json.dumps(pl,sort_keys=True).encode()).hexdigest()
    stats=Counter()
    ids={}
    seen=set()
    def count(x):
        stats[x]+=1
        ids.setdefault(x,[]).append(q)
    for r in records:
        q=r["id"]
        assert q not in seen
        seen.add(q)
        count("queries")
        rr=r["runs"]
        for m,v in rr.items():
            if "error" in v:
                count("error_"+m)
            elif check:
                assert plans[q,m]==v["plan"]
        if any("error" in v for v in rr.values()): continue
        count("completed")
        f=rr["full"]
        if f["n"]>0: count("nonempty")
        if len({v["bag"] for v in rr.values()})>1: count("different_bag")
        if len({v["seq"] for v in rr.values()})>1: count("different_order")
        events=[e for e in f["events"] if e[0] not in ("source","added")]
        if events: count("visited")
        if any(e[2] for e in events): count("table")
        if any(e[3] for e in events): count("joint")
        if any(e[1] for e in events): count("accept")
        for site in ("having","push","key","copy","added"):
            if any(e[0]==site and e[1] for e in f["events"]): count("accept_"+site)
        for m,v in rr.items():
            if v["plan"]!=f["plan"]: count("plan_"+m)
            if m!="off" and v["events"]!=f["events"]: count("trace_"+m)
        if "direct" in rr:
            assert rr["direct"]["events"]==f["events"]
    return dict(counts=dict(stats),ids={k:v for k,v in ids.items() if k!="queries"})


if __name__=="__main__":
    for suite in sys.argv[1:]:
        r=read(suite)
        print(suite,r["counts"],r["ids"].get("plan_off"))

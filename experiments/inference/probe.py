"""Counterfactual expression audit. Each referenced column supplies G."""
from .run import session,RESULTS,load,h
from collections import Counter
import json


def collect():
    with (RESULTS/"probe.jsonl").open("w") as f:
        for suite in ("tpch","tpcds","pgexercises"):
            with session(suite) as c:
                c.execute("LOAD '/tmp/obs/probe.so'")
                c.execute("SET congru.mode='off'")
                notices=[]
                c.add_notice_handler(lambda n:notices.append(list(map(int,n.message_primary.split()[1:])))
                                   if n.message_primary.startswith("ctx ") else None)
                for q,sql in load(suite):
                    notices.clear()
                    c.execute("EXPLAIN (COSTS OFF) "+sql)
                    f.write(json.dumps([suite,q,h(sql.encode()),notices])+"\n")


def summarize():
    total=Counter()
    for line in (RESULTS/"probe.jsonl").read_text().splitlines():
        name,q,digest,visits=json.loads(line)
        total["queries"]+=1
        total["calls"]+=len(visits)
        for i,d in enumerate("TFNI"):
            diffs=0
            for tag,loc,mask in visits:
                a,b,u=[(mask>>(3*i+j))&1 for j in range(3)]
                total[d+"_full"]+=a
                total[d+"_single"]+=b
                total[d+"_uniform"]+=u
                assert a>=b and a>=u
                diffs+=a-b
            if diffs: total[d+"_more_queries"]+=1
    return dict(total)


if __name__=="__main__":
    collect()
    print(summarize())

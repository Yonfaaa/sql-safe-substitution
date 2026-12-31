"""Cross an explicit grid of predicates and operator sites on fixed domains."""
from collections import Counter,defaultdict
import re
import gzip
import json
from .run import MODES,RESULTS,session,event,h
from .semantics import create,init

# One pivot per family. The same contexts are applied to every pivot.
PIVOTS=[("numeric","","0"),("double precision","","0"),("interval","","'1 day'"),
        ("text","obs_root","'a'"),("text","obs_tr","'i'"),
        ("jsonb","","'1'"),("integer","","0"),("date","","'2000-01-01'")]
ADDITIONAL={"numeric":["abs(k)>0","scale(k)=1","scale(abs(k))=1","scale(k) IS NULL"],
            "double precision":["abs(k)>0","k::text='-0'"],
            "interval":["extract(day FROM k)=1"],
            "text":["length(k)>1","length(k) IS NOT NULL","btrim(k)='x'","lower(k)='i'"],
            "jsonb":["k::text='1'"]}


def predicates(t,pivot):
    p=f"(k>{pivot}::{t})"
    return [p,p+" IS FALSE",p+" IS UNKNOWN",p+" IS NOT TRUE",
            f"coalesce({p},true)",f"coalesce({p},false)",
            "k IS NULL","k IS NOT NULL",
            f"CASE WHEN {p} THEN false ELSE true END"]+ADDITIONAL.get(t,[])


def statements(p):
    return {
        "window":f"SELECT i,n FROM (SELECT i,k,count(*) OVER (PARTITION BY k) n FROM val) w WHERE {p}",
        "first":f"SELECT i FROM (SELECT DISTINCT ON (k) i,k FROM val ORDER BY k,i) s WHERE {p}",
        "having":f"SELECT min(i),count(*) FROM val GROUP BY k HAVING {p}",
        "copy":f"SELECT a.i,b.i FROM val a JOIN peer b ON a.k=b.k WHERE "+re.sub(r"\bk\b","a.k",p),
        "key":f"SELECT count(*) FROM (SELECT k FROM val GROUP BY k,{p}) s",
    }


def allowed(direct,site):
    groups=defaultdict(list)
    for i,g,null,v in direct:
        groups[g].append((i,null,v))
    if site=="key":
        return [(len(set((g,v) for i,g,n,v in direct)),)],[]
    required=[]
    optional=[]
    for group in groups.values():
        first=group[0][0]
        n=len(group)
        passing=[i for i,null,v in group if v is True]
        if site=="window": required.extend((i,n) for i in passing)
        if site=="first" and first in passing: required.append((first,))
        if site=="having" and passing:
            (required if len(passing)==n else optional).append((first,n))
        if site=="copy":
            required.extend((i,j) for i in passing for j,null,v in group if not null)
    return sorted(required),sorted(optional)


def inside(rows,want,possible):
    return Counter(want)<=Counter(rows)<=Counter(want+possible)


def run():
    notices=[]
    with session() as c, gzip.open(RESULTS/"contexts.jsonl.gz","wt") as f:
        init(c)
        c.add_notice_handler(lambda n:notices.append(n.message_primary)
                             if n.message_primary.startswith("obs ") else None)
        for t,coll,pivot in PIVOTS:
            create(c,t,coll)
            c.execute("DROP TABLE IF EXISTS pg_temp.peer")
            c.execute("CREATE TEMP TABLE peer AS SELECT * FROM val")
            for ix,p in enumerate(predicates(t,pivot)):
                c.execute("SET congru.mode='off'")
                direct=c.execute(f"SELECT i,dense_rank() OVER (ORDER BY k),k IS NULL,{p} FROM val ORDER BY i").fetchall()
                for site,q in statements(p).items():
                    want,possible=allowed(direct,site)
                    r=dict(id=":".join((t,coll,str(ix),site)),type=t,coll=coll,expr=p,site=site,
                           core=ix<9,sql=q,direct=direct,runs={})
                    for m in MODES:
                        c.execute(f"SET congru.mode='{m}'")
                        c.execute("SET congru.trace='on'")
                        notices.clear()
                        pl=c.execute("EXPLAIN (COSTS OFF, FORMAT JSON) "+q).fetchone()[0][0]["Plan"]
                        evs=[event(s) for s in notices]
                        c.execute("SET congru.trace='off'")
                        rows=sorted(c.execute(q).fetchall())
                        ok=inside(rows,want,possible)
                        r["runs"][m]=dict(plan=pl,events=evs,rows=rows,ok=ok)
                    f.write(json.dumps(r,separators=(",",":"))+"\n")


def report():
    s=defaultdict(Counter)
    with gzip.open(RESULTS/"contexts.jsonl.gz","rt") as f:
        for line in f:
            r=json.loads(line)
            runs=r["runs"]
            a=runs["full"]
            key=r["site"]
            want,possible=allowed([tuple(t) for t in r["direct"]],key)
            s[key]["n"]+=1
            for m,b in runs.items():
                ok=inside(list(map(tuple,b["rows"])),want,possible)
                assert ok==b["ok"]
                if not ok:
                    s[key]["wrong_"+m]+=1
                    if m!="off": print("unexpected",r["id"],m)
                if any(ev[0] in ("having","push","added","key") and ev[1] for ev in b["events"]):
                    s[key]["passed_"+m]+=1
                if a["plan"]!=b["plan"]:
                    s[key]["different_"+m]+=1
                if m=="direct": assert b["events"]==a["events"]

    return {k:dict(v) for k,v in s.items()}


if __name__=="__main__":
    run()
    print(json.dumps(report(),indent=1))

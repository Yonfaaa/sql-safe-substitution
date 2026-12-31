"""Compare pairwise closure against all functions, and the emitted primitive table."""
from functools import lru_cache
from itertools import product
from collections import Counter
import json
from pathlib import Path
from .verify import Tables, partitions, edges, mask, require
from . import ID3, TESTS

HERE = Path(__file__).resolve().parent
ALL = (0,0,0)


@lru_cache(None)
def close(n,bits):
    groups=list(range(n))
    for bit,(i,j) in enumerate(edges(n)):
        if bits>>bit & 1:
            l,r=groups[i],groups[j]
            groups=[l if x==r else x for x in groups]
    return mask(groups)


def closure(n,masks):
    t,f,u,e=masks
    while True:
        # If two tests coincide on a pair, all of them do.
        e2=close(n,e | (t&f) | (t&u) | (f&u))
        t2,f2,u2=[close(n,x|e2) for x in (t,f,u)]
        if (t,f,u,e)==(t2,f2,u2,e2):
            return t,f,u,e
        t,f,u,e=t2,f2,u2,e2


def exhaust():
    total=Counter()
    witness=None
    for n in range(1,5):
        table=Tables(n,3)
        for inputs in product(partitions(n),repeat=4):
            models=table.all
            missed=0
            for a,b in zip(inputs,TESTS+(ID3,)):
                models &= table.masks[a,b]
            approx=closure(n,tuple(map(mask,inputs)))
            for d,rel in zip(TESTS+(ID3,ALL),approx+((1<<len(edges(n)))-1,)):
                total["queries"]+=1
                opt=table.relation(models,d)
                require(rel&~opt==0)
                if opt!=rel:
                    missed+=1
                    total["strict"]+=1
                    if witness is None:
                        witness=dict(inputs=inputs,demand=d,computed=rel,exact=opt)
            if missed:
                total["strict_fact_sets"]+=1
                require(n==4 and missed==4 and models.bit_count()==3,"closure example",n,inputs)
    return dict(total),witness


def header():
    counts=Counter()
    for k,r in json.loads((HERE.parent/"generated/derivations.json").read_text()).items():
        facts=r["facts"]
        n=len(facts[0][0])
        if len(facts[0][1])==3:
            masks=[0,0,0,0]
            for a,b in facts:
                masks[(TESTS+(ID3,)).index(tuple(b))]|=mask(a)
            approx=closure(n,tuple(masks))
            targets=dict(zip("TFNI",approx))
        else:
            targets={}
            for d,q in dict(I=(0,1,2,3),G=(0,0,1,2),N=(0,0,0,1)).items():
                # Nested codomain facts. Join the qualifying premises.
                relation=0
                for a,b in facts:
                    if not (mask(b)&~mask(q)):
                        relation|=mask(a)
                targets[d]=close(n,relation)
        for d,rel in targets.items():
            counts["demands"]+=1
            opt=mask(r["rows"]["full/"+d]["joint"])
            require(rel&~opt==0)
            if rel!=opt: counts["strict"]+=1
    return dict(counts,strict=counts["strict"])


def summary():
    counts,witness=exhaust()
    return dict(exhaustive=counts,first=witness,header=header())


if __name__=="__main__":
    print(json.dumps(summary(),indent=2))

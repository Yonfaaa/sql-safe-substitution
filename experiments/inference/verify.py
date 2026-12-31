"""Reconstruct evidence from this archive only. Python 3.11+, a C compiler."""
import argparse
import csv
import hashlib
import json
import statistics
import subprocess
import sys
from collections import defaultdict

from . import compile as compiler
from . import contexts, probe, timing, semantics, dashboard, figures
from .run import RESULTS, HERE, MODES
from .solver import local
from .summarize import read,rows


def require(x,*why):
    if not x: raise ValueError(why)


def load(file):
    return json.loads((HERE/file).read_bytes())


def child(*args):
    run=subprocess.run([sys.executable,"-B",*map(str,args)],cwd=HERE.parents[1],
                       text=True,stdout=subprocess.PIPE)
    require(run.returncode==0,args,run.stdout)
    print("checked",*args)


def check_premises():
    p=load("results/premises.json")
    require(p["domains"]==semantics.D,"domains")
    groups=set()
    for r in p["premises"]:
        index=(r["type"],r["coll"],r["op"],r["premise"])
        require(index not in groups,index)
        groups.add(index)
        seen={}
        n=len(p["domains"][r["type"]].split("|"))+1
        expect=(3*(n**2) if r["premise"] in ("TGG-G","TNN-N","TII-I")
                else n**2 if r["premise"] in ("GG-T","NN-U","GG-G","IG-I","NN-N")
                else n)
        require(len(r["rows"])==expect,index)
        for a in r["rows"]:
            val=tuple(a[-1]) if isinstance(a[-1],list) else a[-1]
            require(seen.setdefault(tuple(a[:-1]),val)==val,index,a)
    for left,right,op,block in p["cross"]:
        seen={}
        for g,h,x,y,t in block:
            require((x or y)==(t is None) and seen.setdefault((g,h),t)==t,left,right,op)
    header=load("generated/derivations.json")
    require(p["booleans"]=={k:v["outputs"] for k,v in header.items() if v["outputs"]},"Boolean tables")
    require(all(v[2][0] and v[2][1]!=v[2][2] and v[3]==1 for v in p["storage"]),"storage")
    require(len(p["storage"])==len(MODES)*4)
    return dict(checked=len(groups),cross=len(p["cross"]),truth_rows=sum(map(len,p["booleans"].values())),
                splits=[len(v["witnesses"]) for v in p["negative"]],storage=len(p["storage"]))


def scale():
    measures=defaultdict(list)
    with (HERE/"solver/scaling.csv").open() as f:
        for r in csv.DictReader(f):
            if int(r["repeat"]):
                # trial() records the per-call CPU cost even for batched trials.
                measures[r["series"]+"_"+r["n"]+"_"+r["b"]].append(int(r["cpu_ns"])/1e6)
    require(len(measures)==17 and all(len(v)==7 for v in measures.values()),"scaling")
    return {k:round(statistics.median(v),6) for k,v in measures.items()}


def check_suite(name,size,modes):
    contents=rows(name)
    require(len(contents)==size,name,"incomplete")
    require(all(set(rec["runs"])==set(modes) for rec in contents),name,"modes")
    r=read(name)
    return dict(r["counts"],changes={k:v for k,v in r["ids"].items()
                        if k.startswith(("plan_","error_","different_"))})


def stock_control(suite):
    primary=rows(suite)
    stock=rows("stock_"+suite)
    require(len(primary)==len(stock),suite)
    differences={"plan":[],"bag":[],"seq":[]}
    for a,b in zip(primary,stock):
        require((a["id"],a["sql"])==(b["id"],b["sql"]),suite,a["id"])
        x,y=a["runs"]["off"],b["runs"]["off"]
        require("error" not in x and "error" not in y,suite,a["id"])
        for k in differences:
            if x[k]!=y[k]: differences[k].append(a["id"])
    return differences


def report():
    result={}
    env=load("results/environment.json")
    for filename,digest in env["sources"].items():
        require(hashlib.sha256((HERE/filename).read_bytes()).hexdigest()==digest,filename)
    require(env["builds"]["inferred"]["sha"]==load("upstream/results/full/regression.json")["binary_sha256"],
            "server binary mismatch")
    require(env["builds"]["stock"]["sha"]==load("upstream/results/stock/regression.json")["binary_sha256"],
            "stock binary mismatch")
    header,traces=compiler.compile_table()
    require(header==(HERE/"generated/transfers.h").read_text(),"regenerated C header")
    require(json.loads(json.dumps(traces))==load("generated/derivations.json"),"trace")
    result["oracle"]=load("solver/checks.json")
    result["audit"]=load("solver/header-check.json")
    result["closure"]=local.summary()
    result["scaling"]=scale()
    result["premises"]=check_premises()
    result["controlled"]=contexts.report()
    result["upstream"]=load("upstream/trace/results/summary.json")["literal"]
    result["external"]={s:check_suite(s,n,MODES) for s,n in
                        (("tpch",22),("tpcds",99),("pgexercises",62))}
    result["external"]["sf1_tpcds"]=check_suite("sf1_tpcds",99,("off","full"))
    failed={r["id"]:r["sql"] for r in rows("sf1_tpcds")
            if any(v.get("error")=="57014" for v in r["runs"].values())}
    if failed:
        for suffix in ("join","retry"):
            retry="sf1_tpcds_"+suffix
            path=RESULTS/(retry+".jsonl")
            if suffix=="retry" and (not path.is_file() or path.stat().st_size==0):
                continue
            require(failed=={r["id"]:r["sql"] for r in rows(retry)},retry)
            result["external"][retry]=check_suite(retry,len(failed),("off","full"))
    cat_audit=load("results/catalog_audit.json")
    require(cat_audit["total_cases"]==41 and cat_audit["full_wrong_answers"]==0,"catalog_audit")
    require(len(cat_audit["native_wrong_answers"])==6,"catalog_audit native")
    require((cat_audit["full_approved"],cat_audit["single_approved"],cat_audit["uniform_approved"])==(31,26,23),"catalog_audit counts")
    result["catalog_audit"]={k:cat_audit[k] for k in ("total_cases","full_wrong_answers","full_approved","single_approved","uniform_approved")}
    rev=load("results/revision_analysis.json")
    require(rev["pairwise"]["families"]==29 and rev["pairwise"]["proper_pairs"]==103 and rev["pairwise"]["all_table_entries"]==174,"revision_analysis")
    require(rev["pairwise"]["pairwise_pre_factoring_diffs_all"]==0 and rev["pairwise"]["pairwise_ties"]==0,"revision_analysis pairwise")
    result["revision_pairwise"]={k:rev["pairwise"][k] for k in ("families","proper_pairs","all_table_entries","joint_beats_single_count","pairwise_matches_joint_proper","pairwise_matches_joint_all","pairwise_pre_factoring_diffs_all","pairwise_ties")}
    result["probe"]=probe.summarize()
    result["timing"]=timing.summarize()
    inventory=load("workloads/extra/manifest.json")["slots"]
    for name in ("profile","narrow"):
        expect=[(s["id"],s[name]) for s in inventory]
        require([(r["id"],r["sql"]) for r in rows(name)]==expect,"dashboard text",name)
        result["external"][name]=check_suite(name,163,MODES)
    result["dashboard"]=dashboard.report()
    result["stock"]={s:stock_control(s) for s in ("tpch","tpcds","pgexercises","profile","narrow")}
    manuscript = figures.MANUSCRIPT.read_text(encoding="utf-8")
    for name,source in figures.graphs(result["scaling"]).items():
        require(manuscript[figures.plot_span(manuscript, name)]==source,"figure mismatch",name)
    return result


def main():
    if not __debug__: raise RuntimeError("use Python without -O")
    ap=argparse.ArgumentParser()
    ap.add_argument("--record",action="store_true",help="create a summary for a new measurement directory")
    ap.add_argument("--skip-exhaustive",action="store_true")
    args=ap.parse_args()
    if not args.skip_exhaustive:
        child("-m","experiments.inference.solver.verify","--check","experiments/inference/solver/checks.json")
    child("experiments/inference/solver/audit.py","--check","experiments/inference/solver/header-check.json")
    child("-m","experiments.inference.solver.pairwise")
    child("-m","experiments.inference.solver.minimization")
    child("experiments/inference/workloads/audit.py","--planner","experiments/inference/results")
    child("experiments/inference/upstream/audit.py")
    child("experiments/inference/upstream/trace/compare.py")
    stuff=json.loads(json.dumps(report()))
    file=RESULTS/"summary.json"
    if args.record:
        file.write_text(json.dumps(stuff,indent=2,sort_keys=True)+"\n")
    else:
        require(stuff==json.loads(file.read_bytes()),"report mismatch")
    print(file.name,hashlib.sha256(file.read_bytes()).hexdigest())


if __name__=="__main__":
    main()

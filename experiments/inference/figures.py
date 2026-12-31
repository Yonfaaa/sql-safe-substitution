"""Build the two vector figures solely from the released measurement rows."""
import json
import math
from statistics import median
import gzip
from collections import defaultdict
from .run import RESULTS,HERE

MANUSCRIPT = HERE.parents[1] / "paper/appendices/C_experiments.tex"


def plot_span(text, name):
    """Return the contents between a unique pair of manuscript markers."""
    begin, end = f"% BEGIN {name}\n", f"% END {name}\n"
    if text.count(begin) != 1 or text.count(end) != 1:
        raise ValueError(f"Missing or duplicate plot markers for {name}")
    start = text.index(begin) + len(begin)
    return slice(start, text.index(end, start))


def curves():
    rows=defaultdict(list)
    with gzip.open(RESULTS/"profile_times.jsonl.gz","rt") as f:
        for line in f:
            rec=json.loads(line)
            if rec["pair"]<0: continue
            a,b=rec["runs"]["full"],rec["runs"]["off"]
            rows[rec["suite"],rec["id"]].append(a["execution"]/b["execution"])
    return {s:sorted(median(v) for (name,_),v in rows.items() if name==s)
            for s in ("profile","narrow")}


def coord(x,y):
    return f"({x:.3f},{y:.3f})"


def lines(data):
    return " -- ".join(coord(x,y) for x,y in data)


def graphs(scale):
    body=[r"\begin{tikzpicture}[x=1cm,y=1cm,font=\footnotesize]"]
    for i in (-2,-1,0,1,2):
        y=(i+2)*.52
        body.append(r"\draw[black!20] (0,%f) -- (7.1,%f);"%(y,y))
        body.append(r"\node[left] at (0,%f) {$%s$};"%(y,["0.01","0.1","1","10","100"][i+2]))
    body.extend([r"\node[above right] at (-.12,2.63) {Median CPU time per call (ms)};",
                 r"\draw (0,2.55) -- (0,0) -- (3.25,0);",
                 r"\draw (3.85,2.55) -- (3.85,0) -- (7.1,0);"])
    for i,seq in enumerate([(9,90,900,9000,90000),(1,2,4,6,8,10)]):
        pts=[]
        for j,v in enumerate(seq):
            x=(3.85 if i else 0)+(.10+3.03*((v-1)/9 if i else j/4))
            n=scale[("vary_blocks_36_"+str(v)) if i else ("two_tests_"+str(v)+"_0")]
            y=.52*(2+math.log10(n))
            pts.append((x,y))
            body.append(r"\node[below] at (%f,0) {%s};"%(x,("9","90","900","9k","90k")[j] if not i else str(v)))
        body.append(r"\draw[black,line width=.8pt] "+lines(pts)+";")
        for x,y in pts: body.append(r"\fill "+coord(x,y)+" circle (1.4pt);")
    body.extend([r"\node at (1.62,-.61) {Input points, two tests};",
                 r"\node at (5.49,-.61) {$b$ at $N=36$, three tests};",r"\end{tikzpicture}"])
    scaling="\n".join(body)+"\n"
    c=curves()
    assert all(len(x)==103 for x in c.values())
    low=math.floor(10*min(min(x) for x in c.values()))
    high=math.ceil(10*max(max(x) for x in c.values()))
    def x(v):return (10*v-low)*7.1/(high-low)
    graph=[r"\begin{tikzpicture}[x=1cm,y=1cm,font=\footnotesize]"]
    for q in (0,.25,.5,.75,1):
        graph.append(r"\draw[black!15] (0,%f) -- (7.1,%f);"%(q*2.7,q*2.7))
        graph.append(r"\node[left] at (0,%f) {%d\%%};"%(q*2.7,q*100))
    for v in range(low,high+1,2 if high-low>=10 else 1):
        graph.append(r"\node[below] at (%f,0) {%.1f};"%(x(v/10),v/10))
    graph.append(r"\draw[black!55,densely dotted] (%f,0) -- (%f,2.7);"%(x(1),x(1)))
    graph.append(r"\draw (0,2.7) -- (0,0) -- (7.1,0);")
    graph.append(r"\node at (3.55,-.64) {Execution time relative to Native};")
    graph.append(r"\node[above right] at (-.12,2.74) {Fraction of statements};")
    for mode,style in [("profile","black,dashed"),("narrow","teal!75!black")]:
        p=[(0,0)]
        for j,value in enumerate(c[mode]):
            p.extend([(x(value),j/103*2.7),(x(value),(j+1)/103*2.7)])
        p.append((7.1,2.7))
        graph.append(r"\draw[line width=.85pt,"+style+"] "+lines(p)+";")
    graph.append(r"\draw[black,dashed,thick] (3.4,2.98) -- (3.8,2.98) node[right] {All 200};")
    graph.append(r"\draw[teal!75!black,thick] (5.3,2.98) -- (5.7,2.98) node[right] {Last 20};")
    graph.append(r"\end{tikzpicture}")
    return {"compiler_plot":scaling,"application_plot":"\n".join(graph)+"\n"}


if __name__=="__main__":
    from .verify import scale
    text = MANUSCRIPT.read_text(encoding="utf-8")
    for name,body in graphs(scale()).items():
        span = plot_span(text, name)
        text = text[:span.start] + body + text[span.stop:]
    MANUSCRIPT.write_text(text, encoding="utf-8", newline="\n")
    for k,v in curves().items(): print(k,min(v),median(v),max(v))

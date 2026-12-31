"""Check compiler premises, SQL truth tables and rejected stronger hypotheses."""
from itertools import product
from collections import defaultdict
import json
from .run import session,RESULTS,MODES

# Each domain is a set of actual SQL expressions, including different
# representations of the same value and special/null classes.
D = {
"numeric": "1.0|1.00|-1.00|-1.000|1e100|10e99|0.00|0|NaN|Infinity|-Infinity",
"double precision":"0|-0|1|-1|1e308|1e-300|NaN|Infinity|-Infinity",
"real":"0|-0|NaN|-1|1|Infinity|-Infinity",
"interval":"1 day|24 hours|30 days|1 month|1 mon -30 days|0|2 seconds|-2 seconds|infinity|-infinity",
"text":"a|A|I|ı|i|İ|é|e\u0301|x |x\u00a0|x|abc|ABC|",
"varchar":"a|A|I|ı|i|İ|é|e\u0301|x |x\u00a0|x|abc|ABC|",
"name":"a|A|I|ı|i|İ|é|e\u0301|x |x\u00a0|x|abc|ABC|",
"jsonb":'1|1.0|{"a":1.00}|{"a":1}|[1]|[1.0]|null|true|false|[]|{}',
"smallint":"-32768|-1|0|1|32767",
"integer":"-2147483648|-1|0|1|2147483647",
"bigint":"-9223372036854775808|-1|0|1|9223372036854775807",
"oid":"0|1|4294967295",
"boolean":"true|false",
"uuid":"00000000-0000-0000-0000-000000000000|12345678-ABCD-0000-0000-1234567890ab|12345678-abcd-0000-0000-1234567890ab",
"date":"1990-01-01|2024-02-29|infinity|-infinity",
"timestamp":"2001-01-01|2001-01-01 00:00:00|infinity|-infinity",
"timestamptz":"2024-01-01 00:00:00+00|2024-01-01 08:00:00+08|infinity|-infinity",
"inet":"192.168.1.1/32|192.168.1.1|10.0.0.1/24|::1/128|::1",
}
COLLATIONS=("C","obs_root","obs_tr")
OPS=("=","<>","<","<=",">",">=")


def init(c):
    c.execute("SET timezone='UTC'")
    c.execute("SET intervalstyle='postgres'")
    c.execute("SET congru.mode='off'")
    c.execute("CREATE TEMP TABLE marker(dummy integer)")
    for locale,name in zip(("und-u-ks-level2","tr-u-ks-level2"),COLLATIONS[1:]):
        c.execute(f"CREATE COLLATION pg_temp.{name} (provider = icu, locale = '{locale}', deterministic=false)")


def create(c,t,coll):
    co=f' COLLATE "{coll}"' if coll=="C" else f" COLLATE pg_temp.{coll}" if coll else ""
    vals=",".join(f"({i},'{v}'::{t})" for i,v in enumerate(D[t].split("|")))
    c.execute("DROP TABLE IF EXISTS pg_temp.val")
    c.execute(f"CREATE TEMP TABLE val(i integer,k {t}{co})")
    c.execute("INSERT INTO val VALUES (-1,NULL),"+vals)


def facts(c):
    # Verify each input block by comparing to its first observation.
    tests=[]
    def check(t,coll,op,premise,outputs):
        groups=defaultdict(set)
        for r in outputs:
            groups[r[:-1]].add(r[-1])
        assert all(len(s)==1 for s in groups.values()),(t,coll,op,premise,groups)
        tests.append(dict(type=t,coll=coll,op=op,premise=premise,rows=outputs))
    for t in D:
        for coll in COLLATIONS if t in ("text","varchar","name") else ("",):
            create(c,t,coll)
            src="(SELECT i,k, dense_rank() OVER (ORDER BY k) AS g, k IS NULL AS n FROM val)"
            for op in OPS:
                fields="a.g,b.g,a.n,b.n,(a.k "+op+" b.k)"
                rows=c.execute(f"SELECT {fields} FROM {src} a CROSS JOIN {src} b ORDER BY a.i,b.i").fetchall()
                check(t,coll,op,"GG-T",[(g,h,v is True) for g,h,_,_,v in rows])
                check(t,coll,op,"NN-U",[(a,b,v is None) for _,_,a,b,v in rows])
            for nullop in ("IS NULL","IS NOT NULL"):
                v=c.execute(f"SELECT k IS NULL,k {nullop} FROM val ORDER BY i").fetchall()
                check(t,coll,nullop,"N-T",v)
                check(t,coll,nullop,"A-U",[(0,r is None) for _,r in v])
                assert not any(r is None for _,r in v)
            nv=c.execute(f"""SELECT a.i,a.g,b.g,
                             dense_rank() OVER (ORDER BY nullif(a.k,b.k)),
                             nullif(a.k,b.k) IS NULL, nullif(a.k,b.k)::text
                             FROM {src} a CROSS JOIN {src} b ORDER BY a.i,b.i""").fetchall()
            check(t,coll,"nullif","GG-G",[(ag,bg,og) for _,ag,bg,og,_,_ in nv])
            check(t,coll,"nullif","IG-I",[(ai,bg,(on,ot)) for ai,_,bg,_,on,ot in nv])
            cv=c.execute(f"""SELECT a.g,b.g,a.n,b.n,
                             dense_rank() OVER (ORDER BY coalesce(a.k,b.k)),
                             coalesce(a.k,b.k) IS NULL
                             FROM {src} a CROSS JOIN {src} b ORDER BY a.i,b.i""").fetchall()
            check(t,coll,"coalesce","GG-G",[(ag,bg,og) for ag,bg,_,_,og,_ in cv])
            check(t,coll,"coalesce","NN-N",[(an,bn,on) for _,_,an,bn,_,on in cv])
            sv=c.execute(f"""SELECT p.b,a.i,b.i,a.g,b.g,a.n,b.n,
                             dense_rank() OVER (ORDER BY CASE WHEN p.b THEN a.k ELSE b.k END),
                             (CASE WHEN p.b THEN a.k ELSE b.k END) IS NULL,
                             (CASE WHEN p.b THEN a.k ELSE b.k END)::text
                             FROM (VALUES (true),(false),(NULL::boolean)) p(b)
                             CROSS JOIN {src} a CROSS JOIN {src} b
                             ORDER BY p.b NULLS LAST,a.i,b.i""").fetchall()
            check(t,coll,"case","TGG-G",[(pb is True,ag,bg,og) for pb,_,_,ag,bg,_,_,og,_,_ in sv])
            check(t,coll,"case","TNN-N",[(pb is True,an,bn,on) for pb,_,_,_,_,an,bn,_,on,_ in sv])
            check(t,coll,"case","TII-I",[(pb is True,ai,bi,(on,ot)) for pb,ai,bi,_,_,_,_,_,on,ot in sv])
            if t in ("numeric","double precision"):
                v=c.execute(f"SELECT g,n,dense_rank() OVER (ORDER BY abs(k)),abs(k) IS NULL FROM {src} r ORDER BY i").fetchall()
                check(t,coll,"abs","G-G",[(x,y) for x,_,y,_ in v])
                check(t,coll,"abs","N-N",[(x,y) for _,x,_,y in v])
                v=c.execute(f"SELECT g,n,dense_rank() OVER (ORDER BY (-k)),(-k) IS NULL FROM {src} r ORDER BY i").fetchall()
                check(t,coll,"uminus","G-G",[(x,y) for x,_,y,_ in v])
                check(t,coll,"uminus","N-N",[(x,y) for _,x,_,y in v])
            if t=="real":
                v=c.execute(f"SELECT g,n,dense_rank() OVER (ORDER BY (-k)),(-k) IS NULL FROM {src} r ORDER BY i").fetchall()
                check(t,coll,"uminus","G-G",[(x,y) for x,_,y,_ in v])
                check(t,coll,"uminus","N-N",[(x,y) for _,x,_,y in v])
            if t=="double precision":
                for fn in ("ceil","floor","trunc"):
                    v=c.execute(f"SELECT g,n,dense_rank() OVER (ORDER BY {fn}(k)),{fn}(k) IS NULL FROM {src} r ORDER BY i").fetchall()
                    check(t,coll,fn,"G-G",[(x,y) for x,_,y,_ in v])
                    check(t,coll,fn,"N-N",[(x,y) for _,x,_,y in v])
                v=c.execute(f"SELECT g,n,sign(k) IS NULL,sign(k)::text FROM {src} r ORDER BY i").fetchall()
                check(t,coll,"sign","G-I",[(g,(sn,st)) for g,_,sn,st in v])
                check(t,coll,"sign","N-N",[(n,sn) for _,n,sn,_ in v])
            if t=="numeric":
                check(t,coll,"scale","G-N",c.execute(f"SELECT g,scale(k) IS NULL FROM {src} r ORDER BY i").fetchall())
                v=c.execute(f"SELECT g,min_scale(k) IS NULL,min_scale(k) FROM {src} r ORDER BY i").fetchall()
                check(t,coll,"min_scale","G-I",[(g,(mn,mv)) for g,mn,mv in v])
                v=c.execute(f"SELECT g,n,dense_rank() OVER (ORDER BY (+k)),(+k) IS NULL FROM {src} r ORDER BY i").fetchall()
                check(t,coll,"uplus","G-G",[(x,y) for x,_,y,_ in v])
                check(t,coll,"uplus","N-N",[(x,y) for _,x,_,y in v])
                for fn in ("sign","ceil","ceiling","floor","trunc","round","trim_scale"):
                    v=c.execute(f"SELECT g,n,{fn}(k) IS NULL,{fn}(k)::text FROM {src} r ORDER BY i").fetchall()
                    check(t,coll,fn,"G-I",[(g,(on,ot)) for g,_,on,ot in v])
                    check(t,coll,fn,"N-N",[(n,on) for _,n,on,_ in v])
                for fn in ("round","trunc"):
                    v=c.execute(f"SELECT g,n,{fn}(k,2) IS NULL,{fn}(k,2)::text FROM {src} r ORDER BY i").fetchall()
                    check(t,coll,fn+"_2","G-I",[(g,(on,ot)) for g,_,on,ot in v])
                    check(t,coll,fn+"_2","N-N",[(n,on) for _,n,on,_ in v])
                for op in ("+","-","*"):
                    rows=c.execute(f"""SELECT a.g,b.g,a.n,b.n,
                                       dense_rank() OVER (ORDER BY (a.k {op} b.k)),
                                       (a.k {op} b.k) IS NULL
                                       FROM {src} a CROSS JOIN {src} b ORDER BY a.i,b.i""").fetchall()
                    check(t,coll,"arith_"+op,"GG-G",[(ag,bg,og) for ag,bg,_,_,og,_ in rows])
                    check(t,coll,"arith_"+op,"NN-N",[(an,bn,on) for _,_,an,bn,_,on in rows])
            if t in ("smallint","integer","bigint"):
                for cast_t in ("numeric","double precision"):
                    v=c.execute(f"SELECT g,n,(k::{cast_t}) IS NULL,(k::{cast_t})::text FROM {src} r ORDER BY i").fetchall()
                    check(t,coll,"cast_"+cast_t,"G-I",[(g,(on,ot)) for g,_,on,ot in v])
                    check(t,coll,"cast_"+cast_t,"N-N",[(n,on) for _,n,on,_ in v])
                if t=="smallint":
                    for cast_t in ("integer","bigint"):
                        v=c.execute(f"SELECT g,n,(k::{cast_t}) IS NULL,(k::{cast_t})::text FROM {src} r ORDER BY i").fetchall()
                        check(t,coll,"cast_"+cast_t,"G-I",[(g,(on,ot)) for g,_,on,ot in v])
                        check(t,coll,"cast_"+cast_t,"N-N",[(n,on) for _,n,on,_ in v])
                if t=="integer":
                    v=c.execute(f"SELECT g,n,(k::bigint) IS NULL,(k::bigint)::text FROM {src} r ORDER BY i").fetchall()
                    check(t,coll,"cast_bigint","G-I",[(g,(on,ot)) for g,_,on,ot in v])
                    check(t,coll,"cast_bigint","N-N",[(n,on) for _,n,on,_ in v])
            if t=="inet":
                for fn in ("text","host","abbrev","family","masklen"):
                    v=c.execute(f"SELECT g,n,{fn}(k) IS NULL,{fn}(k)::text FROM {src} r ORDER BY i").fetchall()
                    check(t,coll,fn,"G-I",[(g,(on,ot)) for g,_,on,ot in v])
                    check(t,coll,fn,"N-N",[(n,on) for _,n,on,_ in v])
            if t=="jsonb":
                v=c.execute(f"SELECT g,n,jsonb_typeof(k) IS NULL,jsonb_typeof(k)::text FROM {src} r ORDER BY i").fetchall()
                check(t,coll,"jsonb_typeof","G-I",[(g,(on,ot)) for g,_,on,ot in v])
                check(t,coll,"jsonb_typeof","N-N",[(n,on) for _,n,on,_ in v])
                check(t,coll,"jsonb_pretty","N-N",c.execute(f"SELECT n,jsonb_pretty(k) IS NULL FROM {src} r ORDER BY i").fetchall())
                for op in ("@>","<@"):
                    rows=c.execute(f"SELECT a.g,b.g,a.n,b.n,(a.k {op} b.k) FROM {src} a CROSS JOIN {src} b ORDER BY a.i,b.i").fetchall()
                    check(t,coll,"jsonb_"+op,"GG-T",[(ag,bg,v is True) for ag,bg,_,_,v in rows])
                    check(t,coll,"jsonb_"+op,"NN-U",[(an,bn,v is None) for _,_,an,bn,v in rows])
            if t=="interval":
                v=c.execute(f"SELECT g,n,isfinite(k) FROM {src} r ORDER BY i").fetchall()
                check(t,coll,"isfinite","G-T",[(g,r is True) for g,_,r in v])
                check(t,coll,"isfinite","N-U",[(n,r is None) for _,n,r in v])
                for fn in ("justify_days","justify_hours","justify_interval"):
                    v=c.execute(f"SELECT g,n,dense_rank() OVER (ORDER BY {fn}(k)),{fn}(k) IS NULL FROM {src} r ORDER BY i").fetchall()
                    check(t,coll,fn,"G-G",[(x,y) for x,_,y,_ in v])
                    check(t,coll,fn,"N-N",[(x,y) for _,x,_,y in v])
            if t in ("date","timestamp","timestamptz"):
                v=c.execute(f"SELECT g,n,isfinite(k) FROM {src} r ORDER BY i").fetchall()
                check(t,coll,"isfinite","G-T",[(g,r is True) for g,_,r in v])
                check(t,coll,"isfinite","N-U",[(n,r is None) for _,n,r in v])
                for unit in ("year","dow"):
                    v=c.execute(f"SELECT g,extract({unit} FROM k) IS NULL,extract({unit} FROM k)::text FROM {src} r ORDER BY i").fetchall()
                    check(t,coll,"extract_"+unit,"G-I",[(g,(on,ot)) for g,on,ot in v])
            if t in ("text","varchar"):
                for name in ("length","char_length","character_length","octet_length","bit_length",
                             "lower","upper","initcap","btrim","ltrim","rtrim","reverse","md5"):
                    check(t,coll,name,"N-N",c.execute(f"SELECT n,{name}(k) IS NULL FROM {src} r ORDER BY i").fetchall())
                for expr_tag,sql_expr in (("substr2","substr(k,1)"),("substr3","substr(k,1,2)"),("left","left(k,2)")):
                    check(t,coll,expr_tag,"N-N",c.execute(f"SELECT n,({sql_expr}) IS NULL FROM {src} r ORDER BY i").fetchall())
                for fn in ("btrim","ltrim","rtrim","strpos"):
                    rows=c.execute(f"SELECT a.n,b.n,{fn}(a.k,b.k) IS NULL FROM {src} a CROSS JOIN {src} b ORDER BY a.i,b.i").fetchall()
                    check(t,coll,fn+"_2","NN-N",rows)
                for tag,op in (("like","LIKE"),("notlike","NOT LIKE")):
                    v=c.execute(f"SELECT n,(k {op} 'a%') IS NULL FROM {src} r ORDER BY i").fetchall()
                    check(t,coll,tag,"N-U",v)
                if coll=="C":
                    rows=c.execute(f"SELECT a.n,b.n,starts_with(a.k,b.k) IS NULL FROM {src} a CROSS JOIN {src} b ORDER BY a.i,b.i").fetchall()
                    check(t,coll,"starts_with","NN-U",rows)
    return tests


def booleans(c):
    statements={"AND":"x AND y","OR":"x OR y","NOT":"NOT x",
                "BOOLCASE":"CASE WHEN x THEN y ELSE z END","COALESCE":"COALESCE(x,y)"}
    for t in ("TRUE","FALSE","UNKNOWN"):
        for prefix in ("","NOT "):
            name="IS "+prefix+t
            statements[name.replace(" ","_")]="x "+name
    truth=["true","false","null::boolean"]
    facts=json.loads((RESULTS.parent/"generated/derivations.json").read_text())
    out={}
    for k,stmt in statements.items():
        arity=facts[k]["arity"]
        rows=[]
        for args in product(truth,repeat=arity):
            result=c.execute(f"SELECT {stmt} FROM (VALUES ({','.join(args)})) AS f({','.join('xyz'[:arity])})").fetchone()[0]
            rows.append([True,False,None].index(result))
        assert rows==facts[k]["outputs"]
        out[k]=rows
    return out


def cross_type(c):
    """All ordered, distinct type pairs in the four mixed numeric/time/string families."""
    out=[]
    for family,colls in [
        (("smallint","integer","bigint"),("",)),
        (("real","double precision"),("",)),
        (("date","timestamp","timestamptz"),("",)),
        (("name","text"),COLLATIONS),
    ]:
        for coll in colls:
            for left,right in product(family,repeat=2):
                if left==right: continue
                create(c,left,coll)
                c.execute("ALTER TABLE val RENAME TO lhs")
                create(c,right,coll)
                for op in OPS:
                    rows=c.execute(f"""
                        SELECT a.g,b.g,a.n,b.n,a.k {op} b.k
                        FROM (SELECT i,k,k IS NULL n,dense_rank() OVER (ORDER BY k) g FROM lhs) a
                        CROSS JOIN (SELECT i,k,k IS NULL n,dense_rank() OVER (ORDER BY k) g FROM val) b
                        ORDER BY a.i,b.i""").fetchall()
                    blocks={}
                    for a,b,x,y,r in rows:
                        assert (x or y)==(r is None)
                        assert blocks.setdefault((a,b),r)==r
                    tag=f"{left}[{coll}]" if coll else left
                    rtag=f"{right}[{coll}]" if coll else right
                    out.append([tag,rtag,op,rows])
                c.execute("DROP TABLE lhs")
    return out


def falsify(c):
    tests=[]
    for typ,cl,fn,dem in [
        ("numeric","","abs(k)::text","G-I"),
        ("numeric","","scale(k) IS NULL","N-N"),
        ("interval","","k*(1.0::float8/7)","G-G"),
        ("text","obs_root","btrim(k)","G-G"),
        ("text","obs_tr","lower(k)","G-G"),
        ("jsonb","","k::text","G-G"),
        ("double precision","","k::text","G-G"),
        ("text","obs_root","length(k)","G-G"),
        ("interval","","(date '2024-01-31' + k)","G-G"),
        ("text","obs_root","(k LIKE 'e%')","G-G"),
        ("text","obs_root","strpos(k,'e')","G-G"),
    ]:
        create(c,typ,cl)
        cond="(a.k IS NULL)=(b.k IS NULL)" if dem=="N-N" else "a.k IS NOT DISTINCT FROM b.k"
        source=f"(SELECT k,i,{fn} AS v FROM val)"
        sql=f"""SELECT a.k::text,b.k::text,a.v::text,b.v::text FROM {source} a
                 JOIN {source} b ON a.i<b.i WHERE {cond} AND a.v IS DISTINCT FROM b.v ORDER BY a.i,b.i"""
        tests.append(dict(type=typ,coll=cl,op=fn,premise=dem,witnesses=c.execute(sql).fetchall()))
    # Numeric scale-dependent precision traps (numeric_div, exp, sqrt) on 1.0 vs 1.000000000000000000000
    for fn,pair in [
        ("k / 3.0",("'1.0'::numeric","'1.000000000000000000000'::numeric")),
        ("exp(k)",("'10.0'::numeric","'10.00000000000000000000'::numeric")),
        ("sqrt(k)",("'2.0'::numeric","'2.00000000000000000000'::numeric")),
    ]:
        rows=c.execute(f"""WITH t(i,k) AS (VALUES (0,{pair[0]}),(1,{pair[1]})),
                           s AS (SELECT i,k,{fn} AS v FROM t)
                           SELECT a.k::text,b.k::text,a.v::text,b.v::text
                           FROM s a JOIN s b ON a.i<b.i
                           WHERE a.k=b.k AND a.v IS DISTINCT FROM b.v""").fetchall()
        assert len(rows)==1,(fn,rows)
        tests.append(dict(type="numeric",coll="",op=fn,premise="G-G",witnesses=rows))
    return tests


def storage(c):
    c.execute("CREATE TEMP TABLE uncompressed(id int,k text)")
    c.execute("ALTER TABLE uncompressed ALTER k SET STORAGE EXTERNAL")
    c.execute("CREATE TEMP TABLE compressed(id int,k text COMPRESSION pglz)")
    for i,t in enumerate(("uncompressed","compressed")):
        c.execute(f"INSERT INTO {t} VALUES ({i},repeat('x',4096))")
    c.execute("""CREATE FUNCTION pg_temp.wrapped(text) RETURNS integer LANGUAGE plpgsql STABLE AS
                 $$BEGIN RETURN pg_column_size($1); END$$""")
    c.execute("""CREATE FUNCTION pg_temp.nested(text) RETURNS integer LANGUAGE plpgsql STABLE AS
                 $$BEGIN RETURN pg_temp.wrapped($1); END$$""")
    out=[]
    for a in ("pg_column_size","pg_column_compression","pg_temp.wrapped","pg_temp.nested"):
        test=f"{a}(x.k) "+("IS NULL" if a=="pg_column_compression" else "=4096")
        observed=c.execute(f"SELECT x.k=y.k,{a}(x.k),{a}(y.k) FROM uncompressed x,compressed y").fetchone()
        assert observed[0] and observed[1]!=observed[2]
        for m in MODES:
            c.execute("SET congru.mode='"+m+"'")
            n=c.execute(f"SELECT count(*) FROM uncompressed x JOIN compressed y ON x.k=y.k WHERE {test}").fetchone()[0]
            assert n==1
            out.append([a,m,observed,n])
    return out


if __name__=="__main__":
    with session() as c:
        init(c)
        proof=facts(c)
        b=booleans(c)
        bad=falsify(c)
        st=storage(c)
        record=dict(domains=D,collations=c.execute("SELECT collname,collversion FROM pg_collation WHERE collname LIKE 'obs_%' ORDER BY 1").fetchall(),
                    premises=proof,booleans=b,negative=bad,storage=st,cross=cross_type(c))
        print("premises",len(proof),"truth table points",sum(map(len,b.values())))
        print("refutations",[(p["op"],len(p["witnesses"])) for p in bad])
        print("storage checks",len(st))
        (RESULTS/"premises.json").write_text(json.dumps(record,ensure_ascii=True,separators=(",",":"))+"\n")

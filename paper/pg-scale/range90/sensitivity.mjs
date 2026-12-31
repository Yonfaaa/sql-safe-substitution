import {execFileSync} from 'node:child_process'
import {readFileSync,writeFileSync,mkdirSync,existsSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {gzipSync,gunzipSync} from 'node:zlib'
import {createHash} from 'node:crypto'
import assert from 'node:assert/strict'
process.chdir(fileURLToPath(new URL('.',import.meta.url)))
const dir=process.argv[2], replay=process.argv.includes('--replay')
assert(/^[a-zA-Z0-9_-]+$/.test(dir)&&dir)
const meta=JSON.parse(readFileSync(dir+'/environment.json'))
assert(meta.end||!existsSync(dir+'/times.json'),'Do not sample while timing or checking answers')
const stock=process.env.PG147_STOCK, research=process.env.PG147_RESEARCH
assert(stock && research && stock!==research)
const docker=(args,input)=>execFileSync('docker',args,{input,encoding:'utf8',maxBuffer:64*1024**2})
const psql=(id,sql)=>docker(['exec','-i','-u','postgres',id,'psql','-h','/tmp','-XqAt','-v','ON_ERROR_STOP=1','-d','postgres'],sql+'\n').trim()
for(const [id,variant] of [[stock,'stock'],[research,'off']]) {
  const desc=JSON.parse(docker(['inspect',id]))[0]
  assert(desc.HostConfig.AutoRemove&&desc.HostConfig.NetworkMode==='none')
  assert.equal(desc.Mounts.filter(m=>m.Type==='bind').length,0)
  assert.equal(desc.Image,meta[variant].image)
  assert.equal(psql(id,"SELECT version(),system_identifier FROM pg_control_system();"),meta[variant].version)
  assert.equal(psql(id,"SHOW data_directory;"),id===stock?'/tmp/pgdata':'/tmp/matched186/pgdata')
}
const out=dir+(replay?'/stats-restored':'/stats-samples')
mkdirSync(out)
const getStats=id=>psql(id,"SELECT count(*),md5(string_agg(s::text,E'\\n' ORDER BY tablename,attname,inherited)) FROM pg_stats s WHERE schemaname='range90';")
const template=meta.sql.replaceAll('${profile_servers}','1').replaceAll('$startid','%s').replaceAll('$endid','129601')
const setup="SET search_path=range90,public; SET statement_timeout='180s'; SET timezone='UTC';\n"
const probe=setup+`
CREATE FUNCTION pg_temp.sdscan(n int) RETURNS text LANGUAGE plpgsql AS $func$
DECLARE p jsonb;
BEGIN
 EXECUTE format($sql$EXPLAIN (COSTS OFF,FORMAT JSON) ${template}$sql$,129601-n) INTO p;
 RETURN jsonb_path_query_first(p,'$.** ? (@.Alias == "sd")."Node Type"') #>> '{}';
END
$func$;
SELECT string_agg(CASE pg_temp.sdscan(n) WHEN 'Seq Scan' THEN 'S' WHEN 'Index Scan' THEN 'I' WHEN 'Bitmap Heap Scan' THEN 'B' ELSE '?' END,'' ORDER BY n)
FROM generate_series(600,2100) n;`
const lookup=(m,ns)=>setup+(m==='stock'?'':"SET congru.mode='"+m+"';\n")+ns.map(n=>'EXPLAIN (COSTS OFF,FORMAT JSON) '+template.replace('%s',129601-n)+';').join('\n\\echo __Next__\n')
const planList=(m,ns)=>psql(m==='stock'?stock:research,lookup(m,ns)).split('__Next__\n').map(x=>JSON.parse(x)[0].Plan)
const nodes=p=>[p,...(p.Plans??[]).flatMap(nodes)]
function record(p){
  const sd=nodes(p).find(v=>v.Alias==='sd')
  return {scan:sd['Node Type'],shape:nodes(p).map(x=>x['Node Type']+(x.Alias?' '+x.Alias:'')).join(' > '),hash:createHash('sha256').update(JSON.stringify(p)).digest('hex')}
}
const original=readFileSync(dir+'/pg147-stats.sql','utf8')
const restore=(id,dump)=>psql(id,"BEGIN;\nSELECT pg_clear_attribute_stats(schemaname::text,tablename::text,attname::text,inherited) FROM pg_stats WHERE schemaname='range90';\n"+dump+"\nCOMMIT;")
const result=[]
try {
  for(let i=1;i<=10;i++) {
    let dump
    if(replay){
      dump=gunzipSync(readFileSync('plan-replay/stats-samples/'+i+'.sql.gz')).toString()
      restore(stock,dump)
    }else{
      psql(stock,'ANALYZE range90.samples; ANALYZE range90.sample_stat_database;')
      dump=docker(['exec','-u','postgres',stock,'/tmp/stock186/binroot/bin/pg_dump','-h','/tmp','-d','postgres','--statistics-only','--schema=range90'])
      writeFileSync(out+'/'+i+'.sql.gz',gzipSync(dump))
    }
    restore(research,dump)
    const hashes=[getStats(stock),getStats(research)]
    const scans=psql(stock,probe)
    assert.equal(scans.length,1501)
    assert(!scans.includes('?'))
    const first=scans.indexOf('S')
    const edge=first<0?null:600+first
    const ns=[...new Set([1224,1225,1296,1362,1363,1440,10080,...(edge?[edge-1,edge]:[])])].sort((a,b)=>a-b)
    const a=planList('stock',ns),b=planList('off',ns),c=planList('full',ns)
    assert.equal(ns.length,a.length)
    assert.deepEqual(a,b)
    const rows=ns.map((n,j)=>({n,stock:record(a[j]),off:record(b[j]),full:record(c[j])}))
    result.push({i,hashes,edge,scans,rows})
    const at=n=>rows.find(v=>v.n===n)
    console.log(i,hashes[0]===hashes[1],edge,at(1296).stock.scan,at(1440).stock.scan,at(1440).full.scan)
    writeFileSync(out+'/plans.json',JSON.stringify(result,null,2)+'\n')
  }
  if(replay)assert.deepEqual(result.map(({i,edge,scans,rows})=>({i,edge,scans,rows})),JSON.parse(readFileSync('plan-replay/stats-samples/plans.json')).map(({i,edge,scans,rows})=>({i,edge,scans,rows})))
} finally {
  for(const id of [stock,research]) restore(id,original)
}

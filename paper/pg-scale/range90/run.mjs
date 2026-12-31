import {execFileSync,spawn} from 'node:child_process'
import {readFileSync, writeFileSync, mkdirSync, existsSync} from 'node:fs'
import {gunzipSync,gzipSync} from 'node:zlib'
import {createHash} from 'node:crypto'
import {fileURLToPath} from 'node:url'
import assert from 'node:assert/strict'
process.chdir(fileURLToPath(new URL('.',import.meta.url)))
const dir=process.argv[2]??'run'
assert(/^[a-zA-Z0-9_-]+$/.test(dir))
const stock=process.env.PG147_STOCK||'congru-stock-186', research=process.env.PG147_RESEARCH||'congru-research-186'
const bench='./', base='../../../experiments/inference/workloads/extra/'
const read=f=>JSON.parse(readFileSync(bench+f+'.json'))
const sql=JSON.parse(gunzipSync(readFileSync(base+'slots.json.gz'))).find(x=>x.id==='147').raw.trim()
assert.equal(sql,read('settings').sql)
const bind=(a,b)=>sql.replaceAll('${profile_servers}','1').replaceAll('$startid',String(a)).replaceAll('$endid',String(b))
assert.equal(bind(181,201),readFileSync(base+'data/narrow/queries/147.sql','utf8').replaceAll('\r\n','\n').trim())
const query=n=>bind(129601-n,129601)
const modes=['stock','off','full'], all=[...modes,'single']
const sha=s=>createHash('sha256').update(s).digest('hex')
const save=(name,obj)=>writeFileSync(dir+'/'+name+'.json',JSON.stringify(obj,null,2)+'\n')
const gz=(name,obj)=>writeFileSync(dir+'/'+name+'.json.gz',gzipSync(JSON.stringify(obj)))
const docker=(...a)=>execFileSync('docker',a,{encoding:'utf8'}).trim()
const set=m=>m==='stock'?'':"SET congru.mode='"+m+"';\n"
const mark='__END_Q147__', split='__RESULT_147__'
const nodes=p=>[p,...(p.Plans||[]).flatMap(nodes)]
function shape(p){return nodes(p).map(v=>v['Node Type']+(v.Alias?' '+v.Alias:'')).join(' > ')}
function sd(p){return nodes(p).find(v=>v.Alias==='sd')}
function session(container) {
  const proc=spawn('docker',['exec','-i','-u','postgres',container,'/usr/local/bin/psql','-XqAt','-v','ON_ERROR_STOP=1','-h','/tmp','-d','postgres'],{stdio:['pipe','pipe','inherit'],windowsHide:true})
  let done,fail,buffer=''
  proc.stdout.setEncoding('utf8')
  proc.stdout.on('data',part=>{buffer+=part;if(buffer.endsWith(mark+'\n')){let response=buffer.slice(0,-mark.length-1).trim();buffer='';const cb=done;done=fail=null;cb(response)}})
  proc.on('exit',code=>{if(fail)fail(Error('psql exited with '+code+' for '+container))})
  return {
    ask:s=>new Promise((resolve,reject)=>{assert(!done);done=resolve;fail=reject;proc.stdin.write(s+';\n\\echo '+mark+'\n')}),
    end:()=>proc.stdin.end('\\q\n')
  }
}
const med=a=>[...a].sort((x,y)=>x-y)[2]
const now=()=>new Date().toISOString()
const focus=read('settings').points, oldEdge=read('edge-settings').points
const oldGrid=[...new Set([...read('grid'),...read('edge-grid')].map(v=>v.n))].sort((a,b)=>a-b)
assert.equal(oldGrid.length,274)
assert.equal(focus.length,27)
if(!existsSync(dir))mkdirSync(dir)
assert(!existsSync(dir+'/environment.json'),'Use a new run directory to avoid overwriting results')
const db={stock:session(stock),off:session(research)}
db.full=db.single=db.off
async function benchRun(){
  const meta={start:now(),sql,focus,oldEdge,docker:docker('info','--format','{{.NCPU}} CPUs, {{.MemTotal}} bytes, {{.KernelVersion}}'),cpu:docker('exec',stock,'sh','-c','grep -m1 "model name" /proc/cpuinfo'),inputs:{}}
  for (const f of [base+'data/repository.sql','../large.sql',base+'slots.json.gz','../../../experiments/inference/observations.inc','../../../experiments/inference/generated/transfers.h'])meta.inputs[f]=sha(readFileSync(f))
  for(const [key,name,bin] of [['stock',stock,'/tmp/stock186/binroot/bin'],['off',research,'/tmp/binroot/bin']]){
    const ask=db[key].ask
    await ask("SET statement_timeout='240s'; SET search_path=range90,public; SET default_transaction_read_only=on; SET timezone='UTC'")
    const e=meta[key]={image:docker('inspect',name,'--format','{{.Image}}'),configure:docker('exec',name,bin+'/pg_config','--configure'),cflags:docker('exec',name,bin+'/pg_config','--cflags'),binary:docker('exec',name,'sha256sum',bin+'/postgres').split(' ')[0]}
    e.executable=await ask("select pg_backend_pid()")
    e.path=docker('exec','-u','postgres',name,'readlink','/proc/'+e.executable+'/exe')
    assert.equal(e.path,bin+'/postgres')
    e.version=await ask("select version(),system_identifier from pg_control_system()")
    assert(e.version.startsWith('PostgreSQL 18.6 '))
    e.settings=JSON.parse(await ask("select json_object_agg(name,setting order by name) from pg_settings where name in ('shared_buffers','work_mem','jit','autovacuum','max_parallel_workers_per_gather','effective_cache_size','random_page_cost','seq_page_cost','default_statistics_target','TimeZone','fsync','lc_collate','server_encoding','hash_mem_multiplier','max_parallel_workers','cpu_tuple_cost','cpu_index_tuple_cost','cpu_operator_cost')"))
    e.stats=await ask("select count(*),md5(string_agg(s::text,E'\\n' order by tablename,attname,inherited)) from pg_stats s where schemaname='range90'")
    e.histograms=await ask("select tablename,attname,n_distinct,correlation,md5(histogram_bounds::text) from pg_stats where schemaname='range90' and attname='sample_id' order by 1")
    e.relations=await ask("select relname,relfilenode,relpages,reltuples,relallvisible,pg_relation_size(oid) from pg_class where relnamespace='range90'::regnamespace order by relname")
    e.count=await ask('select count(*),max(sample_id),(select count(*) from sample_stat_database) from samples')
    assert.equal(e.count,'129601|129601|12960100')
  }
  for(const k of ['image','cflags','version','settings','stats','relations','count'])assert.deepEqual(meta.stock[k],meta.off[k],k)
  assert.equal(meta.stock.configure.replace('/stock/','/inferred/'),meta.off.configure)
  console.log('Matched builds, snapshot, statistics and data',meta.stock.stats)
  save('environment',meta)
  const rawPlans={},grid={}
  async function probe(ns){
    if(!ns.length)return
    for(const m of all){
      const output=await db[m].ask(set(m)+ns.map(n=>'EXPLAIN (COSTS OFF, FORMAT JSON) '+query(n)).join(';\n\\echo '+split+'\n'))
      const plans=output.split(split+'\n').map(v=>JSON.parse(v)[0].Plan)
      assert.equal(plans.length,ns.length)
      ns.forEach((n,i)=>{
        const plan=plans[i], row=grid[n]??={n}
        ;(rawPlans[n]??={})[m]=plan
        row[m]={scan:sd(plan)['Node Type'],shape:shape(plan),hash:sha(JSON.stringify(plan))}
      })
    }
  }
  await probe(oldGrid)
  const i=oldGrid.findIndex(n=>grid[n].stock.scan==='Seq Scan')
  assert(i>0)
  const lo=oldGrid[i-1],hi=oldGrid[i]
  assert(hi-lo<3000)
  await probe(Array.from({length:hi-lo-1},(_,i)=>lo+i+1))
  const edge=Object.values(grid).find(x=>x.stock.scan==='Seq Scan').n
  const points=[...new Set([...focus,...oldEdge,edge-1,edge])].sort((a,b)=>a-b)
  for(const r of Object.values(grid)){
    r.original=oldGrid.includes(r.n)
    r.sameStockOff=r.stock.hash===r.off.hash
    r.sameSingleFull=r.single.hash===r.full.hash
  }
  const summary={points,edge,lo,hi,grid:Object.values(grid),stockOffDifferences:Object.values(grid).filter(x=>!x.sameStockOff).map(x=>x.n),singleFullDifferences:Object.values(grid).filter(x=>!x.sameSingleFull).map(x=>x.n)}
  save('plans',summary);gz('estimated',rawPlans)
  console.log('Grid',summary.grid.length,'first seq',edge,'Stock/Off diffs',summary.stockOffDifferences,'Single/Full diffs',summary.singleFullDifferences)
  if(process.argv.includes('--plans-only')){
    const saved=JSON.parse(gunzipSync(readFileSync('run/estimated.json.gz')))
    assert.deepEqual(Object.keys(saved),Object.keys(rawPlans))
    for(const n of Object.keys(saved))assert.deepEqual(rawPlans[n],saved[n],'Plan mismatch at '+n)
    console.log('All cost-free plans match the archived three-way run.')
    return
  }
  const records=[]
  const orders=[['stock','off','full'],['full','off','stock'],['off','full','stock'],['stock','full','off'],['full','stock','off'],['off','stock','full']]
  for(const [idx,n] of points.entries()){
    const row={n,start:now(),sql:query(n),rounds:[]}
    const actual=[]
    for(let r=-1;r<5;r++){
      const round={r,order:orders[(r+idx+6)%6]}, data={}
      for(const m of round.order){
        const [x]=JSON.parse(await db[m].ask(set(m)+'EXPLAIN (ANALYZE,BUFFERS,TIMING OFF,FORMAT JSON) '+query(n)))
        data[m]=x
        const p=x.Plan,s=sd(p)
        assert.equal(p['Actual Rows'],98*n)
        assert.equal(shape(p),grid[n][m].shape)
        round[m]={planning:x['Planning Time'],execution:x['Execution Time'],total:x['Planning Time']+x['Execution Time'],sd:s['Node Type'],examined:(s['Actual Rows']+(s['Rows Removed by Filter']||0)+(s['Rows Removed by Index Recheck']||0))*s['Actual Loops'],rows:p['Actual Rows'],hits:p['Shared Hit Blocks'],reads:p['Shared Read Blocks'],temp:p['Temp Written Blocks']}
      }
      actual.push(data)
      row.rounds.push(round)
    }
    gz('actual-'+n,actual)
    const measured=row.rounds.slice(1)
    for(const m of modes)row[m]=med(measured.map(x=>x[m].total))
    for(const [a,b] of [['stock','full'],['off','full'],['stock','off']]){
      const ratios=measured.map(x=>x[a].total/x[b].total)
      row[a+'_'+b]={median:med(ratios),min:Math.min(...ratios),max:Math.max(...ratios),wins:ratios.filter(x=>x>1).length}
    }
    records.push(row)
    save('times',records)
    console.log(now(),n,'ms',row.stock.toFixed(2),row.off.toFixed(2),row.full.toFixed(2),'Stock/Full',row.stock_full.median.toFixed(3),'Off/Full',row.off_full.median.toFixed(3))
  }
  const checks=[]
  for(const n of points){
    const result={n}
    for(const m of modes)result[m]=await db[m].ask(set(m)+'SELECT count(*),sum(hashtextextended(q::text,0)),sum(hashtextextended(q::text,751)) FROM (\n'+query(n)+'\n) q')
    assert.equal(+result.stock.split('|')[0],98*n)
    assert.equal(result.stock,result.off)
    assert.equal(result.stock,result.full)
    checks.push(result);save('checks',checks)
    console.log(now(),'verified',n)
  }
  meta.end=now();save('environment',meta)
}
try{await benchRun()}finally{db.stock.end();db.off.end()}

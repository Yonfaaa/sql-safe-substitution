import {readFileSync, writeFileSync, readdirSync} from 'node:fs'
import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {fileURLToPath} from 'node:url'
import assert from 'node:assert/strict'

process.chdir(fileURLToPath(new URL('.', import.meta.url)))
const base = '../../experiments/inference'
const text = f => readFileSync(base+'/'+f,'utf8').replace(/\r\n/g,'\n')
const digest = x => createHash('sha256').update(x).digest('hex')
const save = (file, data) => writeFileSync(file+'.json',JSON.stringify(data,null,2)+'\n')
const inputs = {}
for (const [suite,count] of Object.entries({tpch:22,tpcds:99,pgexercises:62,profile:103,narrow:103})) {
  const dashboard = suite==='profile'||suite==='narrow'
  const folder = 'workloads/'+(dashboard?'extra/':'')+'data/'+suite+'/queries'
  const archive = text('results/'+suite+'.jsonl').trim().split('\n').map(x=>JSON.parse(x))
  const files = readdirSync(base+'/'+folder).filter(x=>x.endsWith('.sql')).sort()
  assert.equal(files.length, dashboard?163:count)
  const seen = new Set()
  inputs[suite]=[]
  for(const file of files) {
    const id=file.slice(0,-4)
    const sql=text(folder+'/'+file).trim().replace(/;+$/,'')
    const ref=archive.find(a=>a.id===id)
    assert.equal(digest(sql),ref.sql,suite+'/'+id)
    if(dashboard && seen.has(ref.sql)) continue
    seen.add(ref.sql)
    inputs[suite].push({id,sql,ref})
  }
  assert.equal(inputs[suite].length,count)
}
if(process.argv[2]==='inputs') {
  console.log(Object.fromEntries(Object.entries(inputs).map(([s,v])=>[s,v.length])))
  process.exit(0)
}
const marker='__RECHECK_ROWSET__'
function query(v,db,sql) {
  const out=execFileSync('docker',['exec','-i','-u','postgres','congru-recheck-'+v,
    'psql','-XqAt','-v','ON_ERROR_STOP=1','-d',db],{input:sql+'\n',encoding:'utf8',maxBuffer:128*1024*1024})
  return out.split(marker+'\n').slice(1).map(x=>x.split('\n').slice(0,-1))
}
const prefix='\\echo '+marker+'\n'
const publicCases=text('upstream/public.sql').split(/^-- case /m)
const setup=publicCases.shift()
const allowed=JSON.parse(text('upstream/public.json'))
const ids=publicCases.map(c=>c.split('\n')[0].trim())
assert.equal(ids.length,20)
const settings="SET statement_timeout='120s'; SET default_transaction_read_only=on;\n"
function barriers(v) {
  const q78=inputs.tpcds.find(r=>r.id==='078').sql
  const materialized=q78.replace(/\b(ws|cs|ss) AS\s*\(/gi,'$1 AS MATERIALIZED (')
  assert.equal(materialized.match(/AS MATERIALIZED/g).length,3)
  const pair=[q78,materialized]
  const rows=query(v,'tpcds',settings+pair.map(sql=>prefix+'EXPLAIN (COSTS OFF) '+sql+';\n'+prefix+'COPY (\n'+sql+'\n) TO STDOUT;\n').join(''))
  assert.equal(rows.length,4)
  const summary=pair.map((_,i)=>({plan:rows[i*2],n:rows[i*2+1].length,bag:digest(rows[i*2+1].map(r=>digest(r+'\n')).sort().join(''))}))
  const sql=publicCases.find(c=>c.startsWith('19713-window\n')).split('\n').slice(1).join('\n').trim()
  const blocked=sql.replace(') s\nWHERE','  OFFSET 0\n) s\nWHERE')
  assert.notEqual(sql,blocked)
  const sample=query(v,'postgres','BEGIN;\n'+setup+[sql,blocked].map(s=>prefix+'EXPLAIN (COSTS OFF) '+s+'\n'+prefix+s+'\n').join('')+'ROLLBACK;')
  assert.equal(sample.length,4)
  save(v+'-barriers',{q78:summary,window:[{sql,plan:sample[0],rows:sample[1]},{sql:blocked,plan:sample[2],rows:sample[3]}]})
  console.log(v,'Q78',summary.map(x=>[x.n,x.bag]),'window',sample)
}
if(process.argv[2]==='barriers') {
  for(const v of ['186','187']) barriers(v)
  process.exit(0)
}
for (const v of process.argv.slice(2)) {
  assert(['186','187'].includes(v))
  const [env] = query(v,'postgres',prefix+"SELECT version(),datcollate,current_setting('server_encoding'),current_setting('jit'),current_setting('max_parallel_workers_per_gather'),current_setting('work_mem'),current_setting('shared_buffers') FROM pg_database WHERE datname=current_database();")
  console.log(v,env)
  const tests=query(v,'postgres','BEGIN;\n'+setup+publicCases.map(c=>prefix+c.slice(c.indexOf('\n')+1)).join('\n')+'\nROLLBACK;')
  assert.equal(tests.length,20)
  const cases=tests.map((actual,i)=>{
    const id=ids[i], rule=allowed[id]
    return {id,actual,...rule,ok:rule.allowed.some(bag=>JSON.stringify([...bag].sort())===JSON.stringify([...actual].sort()))}
  })
  save(v+'-cases',{env,cases})
  console.log('outside allowed answers',cases.filter(c=>!c.ok).map(c=>c.id))
  for (const suite of ['pgexercises','profile','narrow','tpch','tpcds']) {
    const items=inputs[suite]
    const db=suite==='narrow'?'profile':suite
    const results=query(v,db,settings+items.map(r=>prefix+'COPY (\n'+r.sql+'\n) TO STDOUT;\n').join(''))
    assert.equal(results.length,items.length)
    const records=items.map(({id,ref},i)=>{
      const rows=results[i].map(r=>digest(r+'\n'))
      const seq=digest(rows.join('')),bag=digest(rows.sort().join(''))
      const matches=Object.entries(ref.runs).filter(([m])=>['off','single','full'].includes(m))
        .filter(([,r])=>r.bag===bag&&r.n===rows.length).map(([m])=>m).sort()
      return {id,sql:ref.sql,n:rows.length,bag,seq,matches,orderAsOff:seq===ref.runs.off.seq}
    })
    save(v+'-'+suite,records)
    console.log(v,suite,records.length,'nonempty',records.filter(r=>r.n).length,'bag differences',records.filter(r=>r.matches.length!==3).map(r=>r.id),'seq differences',records.filter(r=>!r.orderAsOff).length)
  }
}

import assert from 'node:assert/strict'
import {readFileSync,writeFileSync,existsSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {gunzipSync} from 'node:zlib'
import {createHash} from 'node:crypto'
process.chdir(fileURLToPath(new URL('.',import.meta.url)))
const dir=process.argv[2]??'run'
assert(/^[a-zA-Z0-9_-]+$/.test(dir))
const read=f=>JSON.parse(readFileSync(dir+'/'+f+'.json'))
const plans=f=>JSON.parse(gunzipSync(readFileSync(dir+'/'+f+'.json.gz')))
const digest=v=>createHash('sha256').update(JSON.stringify(v)).digest('hex')
const partial=process.argv.includes('--partial')
const env=read('environment'), grid=read('plans'), times=read('times')
const checks=existsSync(dir+'/checks.json')?read('checks'):[]
const estimated=plans('estimated')
const modes=['stock','off','full']
const med=a=>[...a].sort((x,y)=>x-y)[Math.floor(a.length/2)]
const nodes=p=>[p,...(p.Plans??[]).flatMap(nodes)]
const oldDir='./'
const oldChecks=new Map()
if (existsSync(oldDir+'checks.json')) for(const prefix of ['','edge-']){
  for(const {n,pair} of JSON.parse(readFileSync(oldDir+prefix+'checks.json'))){
    assert.equal(pair[0],pair[1])
    oldChecks.set(n,pair[0])
  }
}
const ARCHIVED_DEC27_INFERRED_SHA='6eec13a9a17c37891939207fff33ec5e299f708e109db2cdfb25637b350e41f4'
const manifest='../../../experiments/inference/results/environment.json'
if (existsSync(manifest)) {
  const {builds}=JSON.parse(readFileSync(manifest))
  assert.equal(env.stock.binary,builds.stock.sha)
  assert.equal(env.stock.configure,builds.stock.configuration)
  assert.equal(env.off.configure,builds.inferred.configuration)
  if (env.off.binary !== builds.inferred.sha) {
    assert(dir === 'run' && env.off.binary === ARCHIVED_DEC27_INFERRED_SHA,
      'Unexpected inferred binary digest: ' + env.off.binary)
    console.error('Note: archived run/ used the 19-family PostgreSQL 18.6 binary (' +
      env.off.binary.slice(0,12) + '...), identical to the 29-family build on INT4OID CMP join-copy.')
  }
}
for(const k of ['image','cflags','version','settings','stats','relations','histograms','count'])assert.deepEqual(env.stock[k],env.off[k],k)
assert.notEqual(env.stock.binary,env.off.binary)
assert.equal(env.stock.count,'129601|129601|12960100')
assert.equal(grid.grid.filter(v=>v.original).length,274)
assert.deepEqual(Object.keys(estimated).map(Number),grid.grid.map(v=>v.n))
for(const v of grid.grid){
  const p=estimated[v.n]
  for (const k of [...modes,'single'])assert.equal(digest(p[k]),v[k].hash)
  assert.deepEqual(p.stock,p.off,'Stock/Off plans at '+v.n)
  assert.deepEqual(p.single,p.full,'Single/Full plans at '+v.n)
}
assert.equal(grid.edge,grid.grid.find(v=>v.stock.scan==='Seq Scan').n)
assert.equal(grid.grid.find(v=>v.n===grid.edge-1).stock.scan,'Index Scan')
const points=[...new Set([...env.focus,...env.oldEdge,grid.edge-1,grid.edge])].sort((x,y)=>x-y)
assert.deepEqual(grid.points,points)
assert.deepEqual(times.map(v=>v.n),points.slice(0,times.length))
assert.deepEqual(checks.map(v=>v.n),points.slice(0,checks.length))
if (!partial){
  assert(env.end,'Run has not finished')
  assert.equal(times.length,points.length)
  assert.equal(checks.length,points.length)
}
function metric(p){
  const s=nodes(p).find(v=>v.Alias==='sd')
  return {sd:s['Node Type'],examined:(s['Actual Rows']+(s['Rows Removed by Filter']??0)+(s['Rows Removed by Index Recheck']??0))*s['Actual Loops']}
}
function validatePlan(p,e){
  // Every field of EXPLAIN (COSTS OFF) must appear in the measured tree.
  const {Plans:children,...fields}=e
  for (const [k,v] of Object.entries(fields)) assert.deepEqual(p[k],v,k)
  assert.equal((p.Plans??[]).length,(children??[]).length)
  for (const [i,c] of (children??[]).entries())validatePlan(p.Plans[i],c)
}
const lines=['minutes,series,output_rows,stock_ms,off_ms,full_ms,stock_full,stock_full_min,stock_full_max,stock_full_wins,off_full,stock_off,stock_scan,full_scan,stock_sd_rows,full_sd_rows,three_way_hash_match,previous_hash_match']
const pairs=['minutes,round,order,stock_ms,off_ms,full_ms,stock_full,off_full,stock_off']
const decimal=v=>v.toFixed(3)
let previousMatches=0
for (const t of times){
  const {n,rounds}=t, actual=plans('actual-'+n)
  assert.equal(actual.length,6)
  assert.deepEqual(rounds.map(v=>v.r),[-1,0,1,2,3,4])
  assert.equal(new Set(rounds.map(r=>r.order.join('-'))).size,6)
  for (const [i,round] of rounds.entries()){
    assert.deepEqual([...round.order].sort(),[...modes].sort())
    for(const m of modes){
      const x=actual[i][m],p=x.Plan
      validatePlan(p,estimated[n][m])
      assert.equal(p['Actual Rows'],n*98)
      assert.equal(p['Actual Loops'],1)
      assert.equal(round[m].total,x['Execution Time']+x['Planning Time'])
      const {sd,examined}=metric(p)
      assert.equal(round[m].sd,sd)
      assert.equal(round[m].examined,examined)
      assert.equal(examined,rounds[1][m].examined)
    }
    if(i>0){
      const [s,o,f]=modes.map(m=>round[m].total)
      pairs.push([n,i,round.order.join(' '),...([s,o,f].map(decimal)),s/f,o/f,s/o].join(','))
    }
  }
  const measure=rounds.slice(1)
  for(const m of modes)assert.equal(t[m],med(measure.map(v=>v[m].total)))
  for(const [a,b] of [['stock','full'],['off','full'],['stock','off']]){
    const values=measure.map(v=>v[a].total/v[b].total)
    assert.deepEqual(t[a+'_'+b],{median:med(values),min:Math.min(...values),max:Math.max(...values),wins:values.filter(v=>v>1).length})
  }
  const check=checks.find(v=>v.n===n)
  if(check){
    assert.equal(check.stock,check.off)
    assert.equal(check.stock,check.full)
    assert.match(check.stock,/^\d+\|-?\d+\|-?\d+$/)
    assert.equal(+check.stock.split('|')[0],98*n)
    if(oldChecks.has(n)){assert.equal(check.stock,oldChecks.get(n));previousMatches++}
  }
  const r=rounds[1],sf=t.stock_full
  lines.push([n,env.focus.includes(n)?'main':env.oldEdge.includes(n)?'previous_edge':'current_edge',n*98,
    ...modes.map(m=>decimal(t[m])),sf.median.toFixed(6),sf.min.toFixed(6),sf.max.toFixed(6),sf.wins,
    t.off_full.median.toFixed(6),t.stock_off.median.toFixed(6),r.stock.sd,r.full.sd,r.stock.examined,r.full.examined,!!check,oldChecks.has(n)&&!!check?'true':''].join(','))
}
const best=times.reduce((a,b)=>a.stock_full.median>b.stock_full.median?a:b)
console.log({measured:times.length,triples:5*times.length,plans:grid.grid.length,checks:checks.length,previousMatches,bestWindow:best.n,bestStockFull:best.stock_full,medianStockOff:med(times.map(v=>v.stock_off.median))})
if(!partial){
  writeFileSync(dir+'/summary.csv',lines.join('\n')+'\n')
  writeFileSync(dir+'/triples.csv',pairs.join('\n')+'\n')
}

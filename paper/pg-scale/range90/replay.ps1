#requires -Version 7.4
[CmdletBinding()]
param(
  [string] $BuildContainer = 'observation-run',
  [string] $Image = 'postgres:18.6-alpine',
  [switch] $PlansOnly,
  [switch] $FreshStats,
  [ValidateSet('None','Sample','Replay')]
  [string] $Sensitivity = 'None'
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
if ($FreshStats -and $PlansOnly) { throw 'Plan replay requires the archived statistics.' }
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
$inputs = Join-Path $repo 'experiments/inference/workloads/extra/data'
$large = Join-Path $repo 'paper/pg-scale/large.sql'
$cfg = "-F -h '' -k /tmp -c max_parallel_workers_per_gather=0 -c jit=off -c work_mem=64MB -c shared_buffers=256MB -c autovacuum=off"
$run = 'replay-' + [Guid]::NewGuid().ToString('N').Substring(0,10)
$oldStock = $env:PG147_STOCK
$oldResearch = $env:PG147_RESEARCH
$ids = @()
try {
  foreach ($variant in @('stock','research')) {
    $instance = docker run -d --pull never --rm --network none --shm-size 512m --name "pg147-$variant-$run" --entrypoint sleep $Image infinity
    if ($instance -notmatch '^[0-9a-f]{64}$') { throw "Cannot start temporary $variant container" }
    $ids += $instance
  }
  $stock, $research = $ids
  $env:PG147_STOCK = $stock
  $env:PG147_RESEARCH = $research
  docker exec $stock mkdir /tmp/stock186
  docker cp "${BuildContainer}:/tmp/obs/stock/binroot" - | docker cp - "${stock}:/tmp/stock186/"
  docker cp "${BuildContainer}:/tmp/obs/inferred/binroot" - | docker cp - "${research}:/tmp/"
  $manifest = Get-Content -Raw -LiteralPath (Join-Path $repo 'experiments/inference/results/environment.json') | ConvertFrom-Json
  $s = docker exec $stock sha256sum /tmp/stock186/binroot/bin/postgres
  $r = docker exec $research sha256sum /tmp/binroot/bin/postgres
  if ($s.Split(' ')[0] -ne $manifest.builds.stock.sha -or $r.Split(' ')[0] -ne $manifest.builds.inferred.sha) {
    throw 'Server binaries differ from the ones recorded in the project manifest.'
  }
  docker exec -u postgres $stock /usr/local/bin/initdb --encoding=UTF8 --locale=C -A trust -D /tmp/pgdata
  docker exec -u postgres $stock /usr/local/bin/pg_ctl -w -D /tmp/pgdata -l /tmp/pgdata/server.log -o $cfg start
  Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $inputs 'repository.sql') | docker exec -i -u postgres $stock psql -h /tmp -XqAt -d postgres -v ON_ERROR_STOP=1
  Get-Content -Raw -Encoding utf8 -LiteralPath $large | docker exec -i -u postgres $stock psql -h /tmp -XqAt -d postgres -v ON_ERROR_STOP=1 -v scope=range90 -v last=129601
  if (!$FreshStats) {
    $clear = "SELECT pg_clear_attribute_stats(schemaname::text,tablename::text,attname::text,inherited) FROM pg_stats WHERE schemaname='range90';"
    $stats = Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $PSScriptRoot 'run/pg147-stats.sql')
    ($clear + [Environment]::NewLine + $stats) | docker exec -i -u postgres $stock psql -h /tmp -XqAt -d postgres -v ON_ERROR_STOP=1 | Out-Null
  }
  docker exec -u postgres $stock /usr/local/bin/pg_ctl -w -D /tmp/pgdata -m fast stop
  docker exec -u postgres $research mkdir /tmp/matched186
  docker exec -u postgres $stock tar cf - -C /tmp pgdata | docker exec -i -u postgres $research tar xf - -C /tmp/matched186
  docker exec -u postgres $stock /tmp/stock186/binroot/bin/pg_ctl -w -D /tmp/pgdata -l /tmp/stock.log -o $cfg start
  docker exec -u postgres $research /tmp/binroot/bin/pg_ctl -w -D /tmp/matched186/pgdata -l /tmp/matched186/server.log -o $cfg start
  docker exec -u postgres $stock /tmp/stock186/binroot/bin/pg_dump -h /tmp -d postgres --statistics-only --schema=range90 --file=/tmp/pg147-stats.sql
  $extra = @()
  if ($PlansOnly) { $extra += '--plans-only' }
  node (Join-Path $PSScriptRoot 'run.mjs') $run @extra
  docker cp "${stock}:/tmp/pg147-stats.sql" (Join-Path $PSScriptRoot "$run/pg147-stats.sql")
  if (!$PlansOnly) { node (Join-Path $PSScriptRoot 'verify.mjs') $run }
  if ($Sensitivity -ne 'None') {
    $flags = @()
    if ($Sensitivity -eq 'Replay') { $flags += '--replay' }
    node (Join-Path $PSScriptRoot 'sensitivity.mjs') $run @flags
  }
  Write-Output (Join-Path $PSScriptRoot $run)
} finally {
  $env:PG147_STOCK = $oldStock
  $env:PG147_RESEARCH = $oldResearch
  foreach ($container in $ids) { docker stop --timeout 2 $container | Out-Null }
}

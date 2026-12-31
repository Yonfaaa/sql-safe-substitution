[CmdletBinding()]
param(
    [switch]$Submission,
    [string]$PdflatexPath
)

$ErrorActionPreference = 'Stop'

Push-Location -LiteralPath $PSScriptRoot
try {
    $sourceText = Get-Content -LiteralPath 'main.tex' -Raw -Encoding UTF8
    $authorText = ($sourceText -split '\\begin\{document\}', 2)[1]
    $authorText = ($authorText -split '\\begin\{abstract\}', 2)[0]
    $authorText = $authorText -replace '(?m)^\s*%.*$', ''
    $pending = @()
    $authors = [regex]::Matches($authorText, '(?m)^\s*\\author\s*\{').Count
    if ($authors -eq 0 -or $authorText -match 'First Author|Second Author|First Institution|Second Institution|@example\.org|\\city\{City\}|\\country\{Country\}') {
        $pending += 'Replace the example authors and affiliations in main.tex.'
    }
    foreach ($field in @('author','institution','city','country','email')) {
        if ([regex]::Matches($authorText, "\\$field\s*\{\s*[^}\s]").Count -lt $authors) {
            $pending += "Complete the \$field field for every author in main.tex."
        }
    }
    if ($authorText -notmatch '(?m)^\\renewcommand\\vldbavailabilityurl\{https?://[^}]+\}') {
        $pending += 'Set the public artifact URL in main.tex, or explain the exception in CMT.'
    }
    foreach ($item in $pending) { Write-Warning $item }
    if ($Submission -and $pending.Count) {
        throw 'The preflight check found draft metadata. Omit -Submission to compile a draft.'
    }

    if ($PdflatexPath -and (Test-Path -LiteralPath $PdflatexPath -PathType Leaf)) {
        $pdftex = $PdflatexPath
    } else {
        $localBin = Join-Path $PSScriptRoot 'build\tex\TinyTeX\bin\windows\pdflatex.exe'
        if (Test-Path -LiteralPath $localBin -PathType Leaf) {
            $pdftex = $localBin
        } else {
            $pdftex = (Get-Command pdflatex -CommandType Application).Source
        }
    }

    $out = 'build/release'
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    $docs = @('main')
    if ($Submission) { $docs += 'supplement' }
    foreach ($doc in $docs) {
        $source = 'main.tex'
        if ($doc -eq 'supplement') {
            $source = '\def\SupplementOnly{}\input{main.tex}'
        } elseif ($Submission) {
            $source = '\def\PaperOnly{}\input{main.tex}'
        }
        $texArgs = @('-interaction=nonstopmode','-halt-on-error','-file-line-error',"-output-directory=$out","-jobname=$doc",$source)
        foreach ($round in 1..3) {
            & $pdftex @texArgs | Out-Null
            if ($LASTEXITCODE -ne 0) {
                Get-Content -LiteralPath "$out/$doc.log" -Tail 35
                throw "Failed to compile $doc."
            }
        }
        $log = Get-Content -LiteralPath "$out/$doc.log" -Raw
        if ($log -match 'undefined references|undefined citations|There were multiply-defined|Citation .+ undefined|Overfull \\hbox|Missing character:') {
            throw "Resolve typesetting diagnostics in $out/$doc.log."
        }
        if ($log -match 'Output written on .*?\((\d+) page') {
            Write-Host "$doc.pdf has $($Matches[1]) pages."
        }
    }
    $aux = Get-Content -LiteralPath "$out/main.aux" -Raw
    if ($aux -notmatch '\\newlabel\{paper:bodyend\}\{\{[^}]*\}\{(\d+)\}') {
        throw 'Could not read the last body page.'
    }
    $bodyPage = [int]$Matches[1]
    Write-Host "Last body page is $bodyPage. The PVLDB research limit is 12."
    if ($bodyPage -gt 12) { throw 'The main text exceeds the page limit.' }
    if ($Submission) {
        foreach ($doc in $docs) {
            Copy-Item -LiteralPath "$out/$doc.pdf" -Destination "$doc.pdf" -Force
        }
        Write-Host "Compiled main.pdf (submission) and supplement.pdf (Appendices A-C)."
    } else {
        New-Item -ItemType Directory -Force -Path 'dist' | Out-Null
        Copy-Item -LiteralPath "$out/main.pdf" -Destination 'dist/main.pdf' -Force
        Write-Host "Compiled dist/main.pdf (full manuscript with Appendices A-C)."
    }
} finally {
    Pop-Location
}

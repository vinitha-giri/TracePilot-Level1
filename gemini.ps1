# Local opt-in only. Uses an already provisioned process environment.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Smoke','Demo','Compare')][string]$Step,
    [int]$AuthorizeAttempts = 0,
    [string]$Model = 'gemini-3.5-flash-lite',
    [ValidateSet('3','4','5')][int]$ToolBudget = 4,
    [ValidateSet('B','C','D')][string]$Arm = 'C',
    [ValidateRange(1,9)][int]$Count = 3
)
$ErrorActionPreference = 'Stop'
$Arm = $Arm.ToUpperInvariant()
$cap = if ($Arm -eq 'B') { 1 } else { 2 }
$required = switch ($Step) {
    'Smoke' { 1 }
    'Demo' { 2 }
    'Compare' { $Count * $cap }
}
if ($AuthorizeAttempts -ne $required) {
    throw "This step requires an explicit maximum of $required attempts."
}
if ($Step -eq 'Compare' -and $Arm -eq 'B' -and $ToolBudget -ne 5) {
    throw 'The one-shot arm needs a five-read comparison.'
}
if (-not $env:GEMINI_API_KEY) {
    throw 'No configured Gemini credential. No requests were sent.'
}
$previousModel = $env:TRACEPILOT_MODEL
Push-Location -LiteralPath $PSScriptRoot
try {
    $env:TRACEPILOT_MODEL = $Model
    if ($Step -eq 'Smoke') {
        py -3 -B -m tracepilot.smoke --provider gemini --authorize-live-request
        if ($LASTEXITCODE -ne 0) { throw 'No validated Gemini ranking.' }
    } elseif ($Step -eq 'Demo') {
        py -3 -B -m tracepilot.demo --case drift --seed 17 --at 2026-12-17T12:00:00Z --planner gemini --tool-budget $ToolBudget --authorize-provider-attempts $required
        if ($LASTEXITCODE -ne 0) { throw 'Investigation failed.' }
    } else {
        # Known synthetic examples only. Freeze both prediction files before grading.
        py -3 -B -m evaluation.evaluate --export-dev | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Development export failed.' }
        $dest = Join-Path 'output' ('comparison-' + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $dest | Out-Null
        Write-Output "Comparison files saved under $dest"
        foreach ($part in 'public','gold') {
            Get-Content -LiteralPath "output/development/$part.jsonl" -TotalCount $Count |
                Set-Content -LiteralPath "$dest/$part.jsonl" -Encoding utf8
        }
        py -3 -B -m evaluation.benchmark "$dest/public.jsonl" --arm A --tool-budget $ToolBudget |
            Set-Content -LiteralPath "$dest/A.jsonl" -Encoding utf8
        if ($LASTEXITCODE -ne 0) { throw 'Rules run failed.' }
        py -3 -B -m evaluation.benchmark "$dest/public.jsonl" --arm $Arm --tool-budget $ToolBudget --provider gemini --authorize-provider-attempts $required |
            Set-Content -LiteralPath "$dest/$Arm.jsonl" -Encoding utf8
        if ($LASTEXITCODE -ne 0) { throw 'Prediction failed. Check attempts before retrying.' }
        foreach ($name in 'A',$Arm) {
            py -3 -B -m evaluation.scorecard "$dest/public.jsonl" "$dest/gold.jsonl" "$dest/$name.jsonl" |
                Set-Content -LiteralPath "$dest/$name.json" -Encoding utf8
            if ($LASTEXITCODE -ne 0) { throw 'Scoring failed.' }
            $result = Get-Content -Raw -LiteralPath "$dest/$name.json" | ConvertFrom-Json
            Write-Output "Arm $name"
            $result.summary | ConvertTo-Json -Depth 8
            if ($result.summary.fallback_cases -or $result.summary.no_answer) {
                Write-Warning 'Fallback or missing answers are present. Inspect individual attempts.'
            }
        }
    }
} finally {
    $env:TRACEPILOT_MODEL = $previousModel
    Pop-Location
}

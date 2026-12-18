param(
    [string]$OutputDir = "",
    [string]$ApiPython = "python"
)
$ErrorActionPreference = 'Stop'
$project = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $project
$data = if ($env:STRATA_DATA_DIR) { (Resolve-Path $env:STRATA_DATA_DIR).Path } else { (Resolve-Path (Join-Path $project '..\agent-lab-local')).Path }
$env:STRATA_DATA_DIR = $data
$env:STRATA_EXTRA_MANIFEST = Join-Path $data 's1-blind-v2\manifest.json'
if (!$OutputDir) { $OutputDir = Join-Path $data 's4-blind-v2-first' }
if (Test-Path -LiteralPath $OutputDir) { throw '首次盲测目录已存在，请保留原结果。' }
$runDir = (New-Item -ItemType Directory -Path $OutputDir).FullName
$env:STRATA_OUTPUT_DIR = $runDir
$seal = Get-Content -Raw -Encoding utf8 (Join-Path $data 's1-blind-v2\freeze.json') | ConvertFrom-Json
$actual = (Get-FileHash -LiteralPath $env:STRATA_EXTRA_MANIFEST -Algorithm SHA256).Hash.ToLower()
if ($actual -ne $seal.manifest_sha256) { throw '冻结清单指纹不符' }
$files = Get-Content -Raw -Encoding utf8 $env:STRATA_EXTRA_MANIFEST | ConvertFrom-Json
$meta = [ordered]@{
    commit = (git rev-parse HEAD).Trim()
    manifest_sha256 = $actual
    workflow = 'auto-header-v9, deepseek local-number cells max 25, local OCR refine'
    started = (Get-Date -Format o)
    samples = @()
}
# Log only status to the console. Predictions and detailed logs remain in the sealed run directory.
$meta | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 (Join-Path $runDir 'run.json')
foreach ($file in $files) {
    $id = $file.id
    $status = [ordered]@{ id=$id; ocr=$null; vision=$null; refine=$null }
    $ErrorActionPreference = 'Continue'
    conda run --no-capture-output -n engnest python -B -X utf8 -m tools.s4_ocr --blind $id *> (Join-Path $runDir "$id-ocr.log")
    $status.ocr = $LASTEXITCODE
    if ($status.ocr -eq 0) {
        & $ApiPython -B -X utf8 -m strata.parse.vision --blind $id --provider deepseek --limit 25 *> (Join-Path $runDir "$id-vision.log")
        $status.vision = $LASTEXITCODE
        conda run --no-capture-output -n engnest python -B -X utf8 -m tools.refine_local --blind $id *> (Join-Path $runDir "$id-refine.log")
        $status.refine = $LASTEXITCODE
    }
    $ErrorActionPreference = 'Stop'
    $meta.samples += $status
    $meta | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 (Join-Path $runDir 'run.json')
    Write-Host "$id OCR=$($status.ocr) VIS=$($status.vision) LOCAL=$($status.refine)"
}
$meta['finished'] = (Get-Date -Format o)
$meta | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 (Join-Path $runDir 'run.json')
Write-Host '首次预测已保存；独立签认完成后使用 tools.score_blind 评分。'

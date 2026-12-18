param(
    [string]$OutputDir = "",
    [string]$ApiPython = "python",
    [ValidatePattern('^v[0-9]+$')][string]$Cohort = "v2",
    [string]$OcrPython = "",
    [ValidateSet('none','local','deepseek')][string]$VisionProvider = "deepseek"
)
$ErrorActionPreference = 'Stop'
$project = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $project
$safeProject = $project.Replace('\','/')
$commit = git -c "safe.directory=$safeProject" rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw '无法记录当前 Git 版本' }
git -c "safe.directory=$safeProject" diff HEAD --quiet -- strata tools
if ($LASTEXITCODE -ne 0) { throw '请先提交将要执行的提取代码' }
if ($OcrPython) { $OcrPython = (Get-Command $OcrPython -ErrorAction Stop).Source }
else { $null = Get-Command conda -ErrorAction Stop }
if ($VisionProvider -ne 'none') { $null = Get-Command $ApiPython -ErrorAction Stop }
$ocrCommand = if ($OcrPython) { $OcrPython } else { 'conda' }
$ocrArgs = if ($OcrPython) { @() } else { @('run','--no-capture-output','-n','engnest','python') }
$data = if ($env:STRATA_DATA_DIR) { (Resolve-Path $env:STRATA_DATA_DIR).Path } else { (Resolve-Path (Join-Path $project '..\agent-lab-local')).Path }
$env:STRATA_DATA_DIR = $data
$env:STRATA_EXTRA_MANIFEST = Join-Path $data ("s1-blind-$Cohort\manifest.json")
if (!$OutputDir) { $OutputDir = Join-Path $data ("s4-blind-$Cohort-first") }
$seal = Get-Content -Raw -Encoding utf8 (Join-Path $data ("s1-blind-$Cohort\freeze.json")) | ConvertFrom-Json
$actual = (Get-FileHash -LiteralPath $env:STRATA_EXTRA_MANIFEST -Algorithm SHA256).Hash.ToLower()
if ($actual -ne $seal.manifest_sha256) { throw '冻结清单指纹不符' }
$files = Get-Content -Raw -Encoding utf8 $env:STRATA_EXTRA_MANIFEST | ConvertFrom-Json
if (Test-Path -LiteralPath $OutputDir) { throw '首次盲测目录已存在，请保留原结果。' }
$runDir = (New-Item -ItemType Directory -Path $OutputDir).FullName
$env:STRATA_OUTPUT_DIR = $runDir
$meta = [ordered]@{
    commit = $commit.Trim()
    cohort = $Cohort
    manifest_sha256 = $actual
    workflow = "OCR, vision=$VisionProvider (up to 25 number pairs), local OCR refine"
    started = (Get-Date -Format o)
    samples = @()
}
# Log only status to the console. Predictions and detailed logs remain in the sealed run directory.
$meta | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 (Join-Path $runDir 'run.json')
foreach ($file in $files) {
    $id = $file.id
    $status = [ordered]@{ id=$id; ocr=$null; vision=$null; refine=$null }
    $ErrorActionPreference = 'Continue'
    & $ocrCommand @ocrArgs -B -X utf8 -m tools.s4_ocr --blind $id *> (Join-Path $runDir "$id-ocr.log")
    $status.ocr = $LASTEXITCODE
    if ($status.ocr -eq 0) {
        if ($VisionProvider -ne 'none') {
            & $ApiPython -B -X utf8 -m strata.parse.vision --blind $id --provider $VisionProvider --limit 25 *> (Join-Path $runDir "$id-vision.log")
            $status.vision = $LASTEXITCODE
        }
        & $ocrCommand @ocrArgs -B -X utf8 -m tools.refine_local --blind $id *> (Join-Path $runDir "$id-refine.log")
        $status.refine = $LASTEXITCODE
    }
    $ErrorActionPreference = 'Stop'
    $status.artifacts = [ordered]@{}
    foreach ($name in @("$id.json","$id-failed.json","$id-vision.json")) {
        $artifact = Join-Path $runDir $name
        if (Test-Path -LiteralPath $artifact -PathType Leaf) {
            $status.artifacts[$name] = (Get-FileHash -LiteralPath $artifact -Algorithm SHA256).Hash.ToLower()
        }
    }
    $meta.samples += $status
    $meta | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 (Join-Path $runDir 'run.json')
    Write-Host "$id OCR=$($status.ocr) VIS=$($status.vision) LOCAL=$($status.refine)"
}
$meta['finished'] = (Get-Date -Format o)
$meta | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 (Join-Path $runDir 'run.json')
Write-Host '首次预测已保存；独立签认完成后使用 tools.score_blind 评分。'

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectRoot

foreach ($RelativeDirectory in @('data/incoming/vunesp', 'data/incoming/cebraspe', 'data/assets', 'data/checkpoints', 'data/runs', 'exports/doctor', 'exports/cebraspe-review')) {
    New-Item -ItemType Directory -Path (Join-Path $ProjectRoot $RelativeDirectory) -Force | Out-Null
}

$Python = Get-Command python -ErrorAction SilentlyContinue
if (-not $Python) {
    throw 'Python 3.10+ nao encontrado. Instale Python e habilite o comando python no PATH.'
}
$VersionText = & $Python.Source --version 2>&1
if ($VersionText -notmatch 'Python (\d+)\.(\d+)') {
    throw "Nao consegui identificar a versao do Python: $VersionText"
}
if ([int]$Matches[1] -lt 3 -or ([int]$Matches[1] -eq 3 -and [int]$Matches[2] -lt 10)) {
    throw "O projeto requer Python 3.10+. Encontrado: $VersionText"
}

$VenvPython = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $VenvPython)) {
    & $Python.Source -m venv (Join-Path $ProjectRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao criar o ambiente virtual.' }
}

& $VenvPython -m pip install -r requirements-browser.txt
if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar dependencias. Confira a conexao e rode setup.ps1 novamente.' }

& $VenvPython qc_dataset.py doctor
if ($LASTEXITCODE -ne 0) { throw 'O diagnostico encontrou dependencias obrigatorias ou banco com erro. Veja exports/doctor/latest.json.' }
& $VenvPython qc_dataset.py psychometric-readiness
if ($LASTEXITCODE -ne 0) { throw 'Falha ao gerar diagnostico psicometrico.' }

Write-Host ''
Write-Host 'Ambiente pronto.'
Write-Host 'Para abrir o app local: .\.venv\Scripts\python.exe qc_dataset.py serve'
Write-Host 'Para estudar no terminal: .\.venv\Scripts\python.exe qc_dataset.py study --mode unseen --count 10'
Write-Host 'QConcursos permanece pausado sem autorizacao escrita/API licenciada; nao carregue a extensao para capturar conteudo.'
Write-Host 'Para provas policiais, use os comandos police-raw sync e police-raw inventory.'

# 在 PowerShell 中使用：. .\进入环境.ps1
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONNOUSERSITE = '1'
$env:CONDA_PKGS_DIRS = Join-Path $PSScriptRoot '.conda-pkgs'
$env:PIP_NO_CACHE_DIR = '1'
$taskCondaPrefix = Join-Path $PSScriptRoot '.conda-env'
if (!(Test-Path -LiteralPath (Join-Path $taskCondaPrefix 'conda-meta\history'))) {
    throw '尚未安装项目 Conda 环境，请先阅读 Conda安装与启动.md。'
}
$taskCondaExecutable = $env:CONDA_EXE
if (!$taskCondaExecutable -or !(Test-Path -LiteralPath $taskCondaExecutable)) {
    $taskCondaExecutable = 'C:\conda\Scripts\conda.exe'
}
if (!(Test-Path -LiteralPath $taskCondaExecutable)) {
    throw '未找到 Conda，请从 Anaconda Prompt 激活项目环境。'
}
$taskCondaHook = & $taskCondaExecutable shell.powershell hook
if ($LASTEXITCODE -ne 0) { throw '无法加载 Conda PowerShell 支持。' }
$taskCondaHook | Out-String | Invoke-Expression
conda activate $taskCondaPrefix
if ($LASTEXITCODE -ne 0) { throw 'Conda 环境激活失败。' }
Set-Location -LiteralPath $PSScriptRoot
Write-Host ('已进入项目环境：' + $taskCondaPrefix)

# 在仓库根目录使用：. .\scripts\stage3\进入环境.ps1
$taskRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "../..")).Path
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONNOUSERSITE = '1'
$env:CONDA_PKGS_DIRS = Join-Path $taskRoot '.conda-pkgs'
$env:PIP_NO_CACHE_DIR = '1'
$taskCondaPrefix = Join-Path $taskRoot '.conda-env'
if (!(Test-Path -LiteralPath (Join-Path $taskCondaPrefix 'conda-meta\history'))) {
    $taskVenv = Join-Path $taskRoot '.venv'
    if (Test-Path -LiteralPath (Join-Path $taskVenv 'Scripts\Activate.ps1')) {
        . (Join-Path $taskVenv 'Scripts\Activate.ps1')
    } elseif (Test-Path -LiteralPath (Join-Path $taskVenv 'Scripts\python.exe')) {
        # 有些本地环境只保留了解释器和包，缺少激活脚本。
        $env:VIRTUAL_ENV = $taskVenv
        $env:PATH = (Join-Path $taskVenv 'Scripts') + ';' + $env:PATH
    } else {
        throw '未找到 .venv 或 .conda-env，请按根目录 README 安装项目环境。'
    }
    Set-Location -LiteralPath $taskRoot
    return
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
Set-Location -LiteralPath $taskRoot
Write-Host ('已进入项目环境：' + $taskCondaPrefix)

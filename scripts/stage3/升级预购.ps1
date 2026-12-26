# 使用当前 Windows 用户对已有课程样例库执行增量升级。
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '进入环境.ps1')
$sourceDirectory = Join-Path $taskRoot 'web'
$upgrade = Join-Path $sourceDirectory 'scripts/upgrade_presale.py'
foreach ($relative in @('web/config.local.json','scripts/stage3/config.local.json','scripts/stage3/acceptance.local.json')) {
    $sampleConfig = Join-Path $taskRoot $relative
    if (Test-Path -LiteralPath $sampleConfig) {
        python $upgrade --config $sampleConfig
        if ($LASTEXITCODE -ne 0) { throw "升级失败，请查看上面的 SQL Server 信息。可修复后重新运行。" }
    }
}

# 使用当前 Windows 用户对已有课程样例库执行增量升级。
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '进入环境.ps1')
$sourceDirectory = Join-Path $PSScriptRoot '第7-9周业务产出'
$upgrade = Join-Path $sourceDirectory 'scripts/upgrade_presale.py'
foreach ($relative in @('第7-9周业务产出/config.local.json','第三阶段提交/config.local.json','第三阶段提交/acceptance.local.json')) {
    $sampleConfig = Join-Path $PSScriptRoot $relative
    if (Test-Path -LiteralPath $sampleConfig) {
        python $upgrade --config $sampleConfig
        if ($LASTEXITCODE -ne 0) { throw "升级失败，请查看上面的 SQL Server 信息。可修复后重新运行。" }
    }
}

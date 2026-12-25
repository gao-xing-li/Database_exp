# 单门店周边店 · 第四阶段实验

**第 14–17 周两条流程已在独立 SQL Server 副本复现。** [阶段报告](../../reports/第四阶段/第四阶段实验报告.md) · [展示顺序](实机复现/README.md#课堂展示顺序) · [预测与普通补货](#预测与普通补货) · [设计与交接](第16-17周交接.md) · [任务书](../../docs/课程要求/第14-17周/) · [小组分工](../../docs/小组分工.md) · [AI 辅助记录](ai_log.md)

请使用包含本次更新的完整仓库。建库读取前三阶段的 20 份 SQL。下文命令均在仓库根目录用 PowerShell 执行。第 14–15 周可按原环境复验，要完成四周请先安装[预测依赖](../../analytics/requirements.txt)。

- 首次复现按[新建独立副本](#运行环境与新建独立副本)操作。保留通过复验的基线库，另选 `STAGE4_ID` 建开发库，供第 16–17 周预测写回和补货测试使用。
- 已有基线库时直接[只读复查](#已有实验库时复查)。补货会改变实时库存，入库后的开发库不能用原库存快照验收。

## 前期依赖与执行顺序

[prepare.py](../../scripts/stage4/prepare.py) 创建独立库后，按下表顺序自动执行。保留下列路径，无需手工逐个运行脚本。

| 顺序 | 前期来源 | 实际读取的 SQL | 沿用的项目设计 |
| --- | --- | --- | --- |
| 1 | 第一阶段 [第 1–4 周](../第一阶段/) | 01 至 07 共 7 份，从 `01_create_tables.sql` 到 `07_role.sql` | 商品、作品、会员、销售单和采购单等基础表、样例及约束 |
| 2 | 第二阶段 [第六周迁移](../../database/migrations/migration.sql) | `migration.sql` | 将基础表迁移到后续门店工作台使用的结构 |
| 3 | 第二阶段 [第 7–9 周权限](../../database/security/01_web_security.sql) | `01_web_security.sql` | 为后续对象准备数据库角色与行级权限 |
| 4 | 第三阶段 [第 10–13 周](../../database/) | 依次为 `inventory_schema.sql`、`sales_schema.sql`、`sales_views.sql`、`function.sql`、`procedure.sql`、`trigger.sql`、`order_transaction.sql`、`restock_transaction.sql`、`recursive_query.sql` | 沿用现货计价、结账、整单入库和库存审计逻辑 |
| 5 | 第二阶段 [第 7–9 周门店扩展](../../database/) | 建好工作台序列后执行 `02_presale.sql`、`03_store.sql` | 同款可以预售和卖现货。取消时按截止时间判断退订金，到货时先留有效预订，余量转现货 |

按[第一周经营设计](../第一阶段/第一周%20业务设计.md)，同款周边的预售和现货共用库存。Q14 核对取消时是否应退订金，Q15 核对到货时还要留几件。例如，预订 3 在截止后、到货前取消，订金不退，到货时也不用再留那一件。第 15 周只按已成交的现货明细统计件数，预售提货和采购入库都不计为现货销量。

建库不执行 `00_create_database.sql`，不读取原验收库，也无需启动 Flask 工作台、解压旧提交包或运行第三阶段演示脚本。第 15 周样例与特征先装入专用库，再用同一份数据验证第 14 周两轮查询。已保存结果的复验不需要模型或网络。

## 已有实验库时复查

在当前终端指定已有基线库的 8 位后缀。示例 `1224R002` 来自[组员的实机记录](实机复现/README.md)，请替换为本机实际值。复查只读数据库，临时重导后与已保存文件比较。

```powershell
$py = 'python'  # 使用已安装 pyodbc 的 Python 3.12
$env:STAGE4_ID = '1224R002'
& $py .\第四阶段提交\verify.py
```

末行应为 `PASS`。首轮 15 条可执行，13 条正确。第二轮 15 条可执行，14 条正确。Q01 的列序另存修正后复核通过。第 15 周全量 540 行，前 432 行训练，后 108 行测试。

| 需要查的内容 | 文件 |
| --- | --- |
| 原始提问、模式、两轮提示 | [问题与核对方法](../../analytics/nl2sql/questions.tsv) · [脱敏字段及主外键](../../analytics/nl2sql/schema.md) · [初版](../../analytics/nl2sql/prompt1.txt) · [优化版](../../analytics/nl2sql/prompt2.txt) |
| 第 14 周人工核对 | [15 题的判断与依据](第14周/人工核对练习.md)，逐题对照 SQL、结果和原始业务规则 |
| 每题原始 SQL、错误分类与单独修正 | [逐题核对](第14周/逐题核对.md) · [首轮执行结果](第14周/r1/results.json) · [第二轮执行结果](第14周/r2/results.json) |
| 历史、日历、库存和数据集 | [数据说明及下一周输入](第15周/数据说明.md) · [特征 SQL](../../analytics/dataset/feature_dataset.sql) · [CSV](第15周/data/) · [质量检查](第15周/data/quality.json) |
| 当时怎么做、出错时怎么处理 | [四张 SSMS 原图](实机复现/SSMS原图/) · [实机步骤与补充截图](实机复现/README.md) · [AI 辅助记录](ai_log.md) |

## 运行环境与新建独立副本

组员实测环境为 Windows 本机默认实例，SQL Server 2025 Express 17.0.1000.7，兼容级别 170，Windows 集成身份，ODBC Driver 18，Python 3.12.15 与 pyodbc 5.3.0。换机先准备本机 SQL Server 与驱动，在 Python 3.12 环境运行 `python -m pip install pyodbc==5.3.0`。初始化需要建库和部署对象权限。查询复验使用可模拟库内 Stage4Reader 的身份。没有写入任何服务器登录、口令或 Web 配置。

已有库会拒绝重新初始化。首次在空环境安装可使用默认库名，重复实验时设置尚未使用的 8 位英文字母或数字后缀。后续复查该副本时，仍需在当前 PowerShell 窗口设置相同的 `STAGE4_ID`。

```powershell
$py = 'python'  # 指向已安装 pyodbc 的 Python 3.12
$env:STAGE4_ID = '1224R003'  # 省略此行则使用默认后缀 1224R002
& $py .\第四阶段提交\prepare.py
if ($LASTEXITCODE -ne 0) { throw '请核查初始化输出，不要重放原库。' }
& $py .\第四阶段提交\verify.py
if ($LASTEXITCODE -ne 0) { throw '复验未通过，请检查上面的输出。' }
```

[原应用初始化脚本](../../web/scripts/init_demo.py)仅供对照。[数据库连接与批处理](../../analytics/common/db.py)按 GB18030 读取第 1–4 周 01–05，按 UTF-8 读取 06–07 和后续 SQL。01 会重建表，请勿在已有业务库直接执行。准备程序只在内存中将 01–07 的 USE 目标和第三阶段库存脚本的库名保护限定到刚建的副本，原文件保持不变。

新增文件依次执行 [日历](../../analytics/dataset/calendar.sql)、[现货单与入库](../../analytics/dataset/history.sql)、[预售到货](../../analytics/dataset/presale.sql)、[每日销量](../../analytics/dataset/feature_dataset.sql) 和 [查询列授权](../../analytics/nl2sql/reader.sql)。先建统一数据再复验两轮，避免两次查询的输入发生变化。不要从工作台打开此库，实时过期处理会改变冻结样例。

## 再次导出或逐轮运行

在 PowerShell 中从仓库根目录执行。每次新建带时间的本地目录。每轮结果包含每题的预期值、实际列与行、执行情况和判断。

```powershell
$run = "output/第四阶段/$(Get-Date -Format yyyyMMdd-HHmmss)"
& $py 第四阶段提交/第14周/replay.py 1 --out "$run/r1.json"
& $py 第四阶段提交/第14周/replay.py 2 --out "$run/r2.json"
& $py 第四阶段提交/第15周/export.py --out "$run/data"
```

[复验程序](../../scripts/stage4/verify.py)会比对两轮的实际差异与预期差异，另行执行 Q01 修正，检查演示 SQL 与原文的一致性，再临时重导全部 CSV。通过复验表示原始错误和修正均可重现。

## 需要新一轮模型输出时

仅此步骤消耗模型额度。实测用已登录的 Codex CLI 0.179.0-alpha.5.1、`gpt-6.2-sol`、low。优先使用桌面环境中的 CLI 路径，也可从 PATH 获取。需要支持 `exec --ephemeral --ignore-user-config` 的版本。复跑原始 SQL 不要求安装 CLI。若换模型，通过 `--model` 指定账户可用型号并保留运行记录。

```powershell
$run = "output/第四阶段/生成-$(Get-Date -Format yyyyMMdd-HHmmss)"
& $py 第四阶段提交/第14周/generate.py 1 --out "$run/r1"
& $py 第四阶段提交/第14周/generate.py 1 --batch presale --out "$run/r1/presale"
# 先逐条检查首轮并执行，对照第 14 周逐题核对记录，再使用优化版。
& $py 第四阶段提交/第14周/generate.py 2 --out "$run/r2"
& $py 第四阶段提交/第14周/generate.py 2 --batch presale --out "$run/r2/presale"
```

[调用脚本](../../analytics/nl2sql/generate.py)在临时工作目录中通过标准输入发送模板、脱敏模式和题号与题干。不会提供 check 列、结果、数据库连接或表内客户数据。按 Q01–Q13 和 Q14–Q15 两批调用，四份 `raw.json` 保留模型解释，同行 `run.json` 记录调用时间、模型、版本和摘要。生成有随机性，新回答可能不同。新建输出目录若已存在则停止。

新回答不会自动执行。先按[核对表](第14周/逐题核对.md)检查表名、列名、连接键、日期、状态、聚合和返回顺序。只复验只读查询。对新一轮，可在副本里用 SSMS 执行 `EXECUTE AS USER='Stage4Reader';`，再单独执行已检查的查询，最后运行 `REVERT;` 或断开该连接。比较结果时以[独立计算](../../analytics/nl2sql/reference.py)为准。[已归档重放入口](../../analytics/nl2sql/replay.py)使用固定摘要，不接受未检查的模型输出。

## 预测与普通补货

2026-12-25 使用本机 SQL Server 2025 Express 17.0.1165.4、ODBC Driver 18、Windows 集成身份、Python 3.13.7、pyodbc 5.3.0 和 scikit-learn 1.8.0。全程无需启动 Web。模拟业务日是 2026-12-24，运行时间和收货审计保留本机实际时刻。

```text
prepare.py → 第15周/calendar.sql、history.sql、presale.sql
           → feature_dataset.sql → Stage4DailySales、Stage4Calendar、Stage4Stock
           → verify.py → 第14周/replay.py、参考答案核对 + 第15周/export.py、六份 CSV 对账
第16周/train_predict.py → features.py 按商品构造历史窗口 → forecast.py 回测、重新拟合
           → prediction_run、prediction_evaluation、prediction_result
第17周/demo.sql → 选整批 → 仓管申请 → 店长审批 → 结束采购 → 整单验收
           → 采购单、库存、审计、restock_feedback → Stage4RestockTrace
```

**从空库开始。** 在同一 PowerShell 终端中操作。后缀示例均为 8 位字母数字，换成未用值。已有通过复验的基线时，设好 `STAGE4_BASE_ID` 后跳过第一次建库。新机器可按下列方式准备 Python 环境。本机已配置 `第四阶段提交/.venv`，复用了系统的科学计算库，直接设 `$py` 即可。

```powershell
python -m venv 第四阶段提交/.venv
$py = '.\第四阶段提交\.venv\Scripts\python.exe'
& $py -m pip install -r 第四阶段提交/requirements.txt
if ($LASTEXITCODE) { throw '依赖安装失败' }
```

```powershell
$py = '.\第四阶段提交\.venv\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
function Invoke-StageFourPython {
    & $py -B @args
    if ($LASTEXITCODE) { throw "执行失败，停止后续步骤 $args" }
}
function New-StageFourSample([string]$Suffix) {
    $env:STAGE4_ID = $Suffix
    $env:STAGE4_WRITE_DB = ''
    Invoke-StageFourPython 第四阶段提交/prepare.py
    Invoke-StageFourPython 第四阶段提交/verify.py
}
$env:STAGE4_BASE_ID = 'W16REF01'
New-StageFourSample $env:STAGE4_BASE_ID
New-StageFourSample 'W16DEV01'
```

**写入开发库。** 核对第二次建库的 READY 行，独立填入完整库名。避免把基线当开发库。新入口检查三个变量及实际连接库名。第 16 周只安装一次。连续两轮训练各自有新编号。只做一次训练也可以演示。

```powershell
$env:STAGE4_WRITE_DB = 'AnimeGoodsStoreDB_Week6_Stage4_W16DEV01'
Invoke-StageFourPython 第四阶段提交/dev_db.py install 16
Invoke-StageFourPython 第四阶段提交/第16周/train_predict.py
Invoke-StageFourPython 第四阶段提交/第16周/train_predict.py
Invoke-StageFourPython 第四阶段提交/dev_db.py install 17
Invoke-StageFourPython 第四阶段提交/dev_db.py demo
```

输出写入仓库下的 `output/第四阶段/` 新目录。末组 `demo_result = PASS` 时应见 P004 入库 4 件，实存 4 到 8。演示分笔提交，重复执行会拒绝重置。若意外中断，先按单号查现场，完整重演另建副本。请通过 [dev_db.py](../../scripts/stage4/dev_db.py) 安装，不能在任意库直接整份执行带 GO 的部署脚本。

**只读查看。** [第 16 周的四份 CSV](第16周/结果/)和[第 17 周的演示结果](第17周/结果/demo.json)可直接打开。用 SSMS 选中演示库执行[测试集与输出](../../tests/prediction/查看预测.sql)、[预测批次](实机复现/05-prediction.sql)和[补货追溯](实机复现/06-restock.sql)。无需重新训练。重导已有运行见[第 16 周](第16周/README.md)，过程、错误号和业务规则见[第 17 周](第17周/README.md)。

## 自动化测试

离线测试不连数据库。两套集成测试会主动制造错误、改库存或插入单据，分别使用新的测试副本，沿用上面的 PowerShell 函数及基线设置。新库的完整名称须与 READY 行一致。第 17 周测试从空的预测表自行开始训练。

```powershell
Invoke-StageFourPython -m unittest discover -s 第四阶段提交/第16周/测试 -v
New-StageFourSample 'W16TST01'
$env:STAGE4_WRITE_DB = 'AnimeGoodsStoreDB_Week6_Stage4_W16TST01'
Invoke-StageFourPython 第四阶段提交/dev_db.py install 16
Invoke-StageFourPython 第四阶段提交/第16周/测试/integration.py --test-id W16TST01
New-StageFourSample 'W17TST01'
$env:STAGE4_WRITE_DB = 'AnimeGoodsStoreDB_Week6_Stage4_W17TST01'
Invoke-StageFourPython 第四阶段提交/dev_db.py install 16
Invoke-StageFourPython 第四阶段提交/dev_db.py install 17
Invoke-StageFourPython 第四阶段提交/第17周/测试/integration.py --test-id W17TST01
```

[预测测试摘录](第16周/结果/集成测试摘录.txt)保留成功及失败批次。[采购测试摘录](第17周/结果/集成测试摘录.txt)保留双会话返回值、注入错误和前后对账。摘录省略机器路径、反复打印的指标与逐款预测。测试后在同一测试库执行[回滚核对](实机复现/07-rollback.sql)。

## 学期代码索引

完整项目保留原目录，以前文建库表定位依赖。第三阶段的 [procedure.sql](../../database/objects/procedure.sql)、[function.sql](../../database/objects/function.sql)、[trigger.sql](../../database/objects/trigger.sql)、[window_query.sql](../../database/queries/window_query.sql)、[recursive_query.sql](../../database/queries/recursive_query.sql)、[order_transaction.sql](../../database/sales/order_transaction.sql)、[restock_transaction.sql](../../database/restock/restock_transaction.sql) 及[双会话锁等待、隔离与死锁脚本](../../tests/concurrency/)保留在原处。窗口查询和第 13 周并发演示不属于第四阶段建库步骤。第四阶段仅通过[新补货过程](../../database/restock/prediction_restock.sql)处理预测单。

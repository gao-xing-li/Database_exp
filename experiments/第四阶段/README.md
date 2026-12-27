# 单门店周边店 · 第四阶段实验

[阶段报告](../../reports/第四阶段/第四阶段实验报告.pdf) · [课堂展示](实机复现/README.md#课堂展示顺序) · [设计与交接](第16-17周交接.md) · [任务书](../../docs/课程要求/第14-17周/) · [小组分工](../../docs/小组分工.md) · [AI 辅助记录](ai_log.md)

**从仓库或解压后的项目根目录运行。** 在包含 `analytics/`、`database/`、`scripts/`、`tests/` 和 `experiments/` 的目录打开 PowerShell。保留这些目录的相对位置。以下命令使用同一终端，不启动 Web，不连接原验收库。重放已保存的 SQL 无需模型账号。

| 目标 | 执行顺序 | 预期结果 |
| --- | --- | --- |
| 第 14–15 周，复验两轮 SQL 和销量数据集 | [安装依赖并新建基线库](#运行环境与新建独立副本)，已有环境可[只读复查](#已有实验库时复查) | 两轮各执行 15 题，原始正确数分别为 13 和 14。六份 CSV 与冻结文件逐字节一致。 |
| 第 16–17 周，从预测到入库 | 保留基线库，另建开发库，运行[预测与普通补货](#预测与普通补货) | 108 条回测、6 条预测，P004 少送时拒收，补齐后实存从 4 增至 8。 |
| 验证异常与并发 | [离线测试和两个独立测试库](#自动化测试) | 预测发布失败无残行，写入成功反馈时出错可回滚，两连接验收同一单只有一次成功。 |

本目录中的原始回答、CSV、截图和测试摘录来自 2026-12-24 至 25 日的实验，整理前基线为 `7119f7a`。新建库的运行编号、时刻和单号可能不同。实际对账请按本次输出的库名、批次和采购号查回明细。

## 运行环境与新建独立副本

准备 Windows x64、Python 3.13、本机 SQL Server 默认实例和 ODBC Driver 18 for SQL Server。[连接配置](../../analytics/common/db.py)使用 `localhost` 与 Windows 集成身份。当前用户须能建库、部署对象、创建无登录的数据库用户并在库内模拟 `Stage4Reader`。脚本不创建服务器登录，不读取 Web 配置。

原始查询实测使用 SQL Server 2025 Express 17.0.1000.7、兼容级别 170、Python 3.12.15 和 pyodbc 5.3.0。预测与补货实测使用 Express 17.0.1165.4、Python 3.13.7、pyodbc 5.3.0 和 scikit-learn 1.8.0。下列环境覆盖两条流程。[依赖表](../../analytics/requirements.txt)固定了 Python 包的版本。

### 准备 Python 环境

首次使用执行一次。若没有 `py` 启动器且 `python --version` 已指向 3.13，可将第一行的 `py -3.13` 换成 `python`。

```powershell
py -3.13 -m venv .venv-stage4
if (-not $?) { throw '创建 Python 环境失败' }
& .\.venv-stage4\Scripts\python.exe -m pip install -r .\analytics\requirements.txt
if (-not $?) { throw '依赖安装失败' }
```

### 设置本次会话

每次打开新终端时执行这一段。`STAGE4_ID` 是库名最后 8 位，只能用英文字母和数字。所有示例后缀均可替换，新建时选未用的值。未设该变量时脚本默认指向原归档后缀 `1224R002`，请显式指定。

```powershell
$py = '.\.venv-stage4\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$env:STAGE4_BASE_ID = 'W16REF01'
function Invoke-StageFourPython {
    & $py -B @args
    if (-not $?) { throw "执行失败，停止后续步骤 $args" }
}
function New-StageFourSample([string]$Suffix) {
    $env:STAGE4_ID = $Suffix
    $env:STAGE4_WRITE_DB = ''
    Invoke-StageFourPython scripts/stage4/prepare.py
    Invoke-StageFourPython scripts/stage4/verify.py
}
```

### 新建基线库

首次运行下面一行。[建库程序](../../scripts/stage4/prepare.py)会拒绝覆盖已有库。若已建好基线库，跳到[只读复查](#已有实验库时复查)。

```powershell
New-StageFourSample $env:STAGE4_BASE_ID
```

先确认 `READY` 行列出 `AnimeGoodsStoreDB_Week6_Stage4_W16REF01` 和 540，再看[复验程序](../../scripts/stage4/verify.py)末行是否以 `PASS` 开头。若初始化中断，先检查最后执行的脚本和库名，完整重建使用新后缀。不要从工作台打开该库，实时过期处理会改变冻结样例。

## 已有实验库时复查

按上文[设置本次会话](#设置本次会话)，把 `STAGE4_BASE_ID` 设成实际基线后缀。例如[组员的实机记录](实机复现/README.md)使用 `1224R002`。以下命令只读数据库，临时重导后与保存的文件比较。入库后的开发库库存已经变化，请切回基线库。

```powershell
$env:STAGE4_ID = $env:STAGE4_BASE_ID
$env:STAGE4_WRITE_DB = ''
Invoke-StageFourPython scripts/stage4/verify.py
```

复验通过表示原始错误和单独修正都能重现。另有一组只读反例验证 Q14 能区别应退和实退，单独测试不计入成绩。首轮 Q14、Q15 不正确，第二轮两题改善，Q01 列序退步。第二轮原始成绩为 **14/15**，另存修正 Q01 后才是 15/15。程序还会核对演示 SQL 与原文、查询权限、数据质量和六份 CSV。540 个商品日共 862 件，207 行为零，前 432 行训练、后 108 行测试。

| 需要查的内容 | 文件 |
| --- | --- |
| 原始提问、模式、两轮提示 | [问题与核对方法](../../analytics/nl2sql/questions.tsv) · [脱敏字段及主外键](../../analytics/nl2sql/schema.md) · [初版](../../analytics/nl2sql/prompt1.txt) · [优化版](../../analytics/nl2sql/prompt2.txt) |
| 第 14 周人工核对 | [15 题的判断与依据](第14周/人工核对练习.md)，逐题对照 SQL、结果和原始业务规则 |
| 每题原始 SQL、错误分类与单独修正 | [逐题核对](第14周/逐题核对.md) · [首轮执行结果](第14周/r1/results.json) · [第二轮执行结果](第14周/r2/results.json) |
| 历史、日历、库存和数据集 | [数据说明及下一周输入](第15周/数据说明.md) · [特征 SQL](../../analytics/dataset/feature_dataset.sql) · [CSV](第15周/data/) · [质量检查](第15周/data/quality.json) |
| 当时怎么做、出错时怎么处理 | [四张 SSMS 原图](实机复现/SSMS原图/) · [实机步骤与补充截图](实机复现/README.md) · [AI 辅助记录](ai_log.md) |

## 预测与普通补货

先完成[环境配置和基线复验](#运行环境与新建独立副本)。模拟业务日是 2026-12-24，运行时间和收货审计保留本机实际时刻。在同一终端执行下列步骤。

**另建开发库。** 用与基线不同的未用后缀，不可用 `1224R002`。同样先核对 `READY` 和 `PASS`。

```powershell
New-StageFourSample 'W16DEV01'
```

**安装、预测并入库。** 从刚才的 `READY` 行独立核对并填入开发库全名。写入前程序会核验三个环境变量和实际连接库名。每库只安装一次。这里连续预测两次，确认每次产生新批次，再用最新有效整批演示。

```powershell
$env:STAGE4_WRITE_DB = 'AnimeGoodsStoreDB_Week6_Stage4_W16DEV01'
Invoke-StageFourPython scripts/stage4/dev_db.py install 16
Invoke-StageFourPython analytics/prediction/train_predict.py
Invoke-StageFourPython analytics/prediction/train_predict.py
Invoke-StageFourPython scripts/stage4/dev_db.py install 17
Invoke-StageFourPython scripts/stage4/dev_db.py demo
```

**审批和收货的入口。** 第 17 周安装会在开发副本更新门店下单过程并保护已有预测关联。预测单一律走 `Stage4Approve` 和 `Stage4Receive`，不能直接用旧下单或收货过程。同批重试展示首次决定时的库存缺口。跳过后发生盘亏，如仍在采购期，重新发布预测批次再申请。关单后不能补提。详见[第 17 周业务规则](第17周/README.md#实现与调用顺序)。

输出保存在 `output/第四阶段/` 的新目录。每批应有 108 条回测和 6 条预测，P001–P006 的建议件数依次为 `2、0、2、3、0、0`。P004 建议 3 件，店长批 4 件，第一次送 3 件时报 54720，库存不变。补齐后只入库一次，末组 `demo_result` 为 `PASS`，实存从 4 增至 8。

[演示脚本](../../scripts/stage4/demo.sql)分笔提交，重复执行会拒绝重置。若中断，先按单号查现场，完整重演另建副本。请用 [dev_db.py](../../scripts/stage4/dev_db.py) 安装，不要在其他库直接运行分批部署 SQL。

**只读查看。** [第 16 周的四份 CSV](第16周/结果/)和[第 17 周的演示结果](第17周/结果/demo.json)可直接打开。用 SSMS 选中演示库执行[测试集与输出](../../tests/prediction/查看预测.sql)、[预测批次](实机复现/05-prediction.sql)和[补货追溯](实机复现/06-restock.sql)。无需重新训练。重导已有运行见[第 16 周](第16周/README.md)，过程、错误号和业务规则见[第 17 周](第17周/README.md)。

## 自动化测试

离线测试只读取冻结输入。在已[配置会话](#设置本次会话)的终端运行。

```powershell
Invoke-StageFourPython -m unittest discover -s tests/prediction -v
```

数据库集成测试会主动制造错误、改库存和插入单据，**分别使用两个新库**。每次建库后检查 `READY`、`PASS`，将写入库全名与 `--test-id` 换成与该次建库一致的值。

**第 16 周，发布失败与回滚。**

```powershell
New-StageFourSample 'W16TST01'
$env:STAGE4_WRITE_DB = 'AnimeGoodsStoreDB_Week6_Stage4_W16TST01'
Invoke-StageFourPython scripts/stage4/dev_db.py install 16
Invoke-StageFourPython tests/prediction/integration.py --test-id W16TST01
```

**第 17 周，审批、故障注入和双会话验收。** 测试程序会从空预测表开始训练，无需预先执行预测或演示。

```powershell
New-StageFourSample 'W17TST01'
$env:STAGE4_WRITE_DB = 'AnimeGoodsStoreDB_Week6_Stage4_W17TST01'
Invoke-StageFourPython scripts/stage4/dev_db.py install 16
Invoke-StageFourPython scripts/stage4/dev_db.py install 17
Invoke-StageFourPython tests/restock/integration.py --test-id W17TST01
```

两套测试均应以 `PASS` 开头的汇总行结束。[预测测试摘录](第16周/结果/集成测试摘录.txt)保留成功及失败批次。[采购测试摘录](第17周/结果/集成测试摘录.txt)保留双会话返回值、注入错误和前后对账。摘录省略机器路径、反复打印的指标与逐款预测。测试后在第 17 周测试库执行[回滚核对](实机复现/07-rollback.sql)，回到基线库[只读复查](#已有实验库时复查)。

## 前期依赖与执行顺序

[prepare.py](../../scripts/stage4/prepare.py) 新建独立库后，按下表顺序读取 `database/` 下 20 份 SQL，无需手工执行。

| 顺序 | 来源 | 自动执行的文件 | 沿用的项目设计 |
| --- | --- | --- | --- |
| 1 | [第 1–4 周](../../database/base/) | `01_create_tables.sql` 至 `07_role.sql`，共 7 份 | 商品、作品、会员、销售单和采购单等基础表、样例及约束 |
| 2 | [第六周迁移](../../database/migrations/migration.sql) | `migration.sql` | 将基础表迁移到门店工作台使用的结构 |
| 3 | [第 7–9 周权限](../../database/security/01_web_security.sql) | `01_web_security.sql` | 数据库角色与行级权限 |
| 4 | [第 10–13 周](../../database/) | `inventory_schema.sql`、`sales_schema.sql`、`sales_views.sql`、`function.sql`、`procedure.sql`、`trigger.sql`、`order_transaction.sql`、`restock_transaction.sql`、`recursive_query.sql` | 现货计价、结账、整单入库和库存审计逻辑 |
| 5 | 第 7–9 周门店扩展 | 建好工作台序列后执行 [02_presale.sql](../../database/presale/02_presale.sql)、[03_store.sql](../../database/store/03_store.sql) | 同款可预售和卖现货，到货先留有效预订，余量转现货 |

按[第一周经营设计](../第一阶段/第一周%20业务设计.md)，同款周边的预售和现货共用库存。Q14 核对取消时是否应退订金，Q15 核对到货时还要留几件。例如，预订 3 在截止后、到货前取消，订金不退，到货时也不用再留那一件。第 15 周只按已成交的现货明细统计件数，预售提货和采购入库都不计为现货销量。

[数据库连接与批处理](../../analytics/common/db.py)按 GB18030 读取基础脚本 01–05，按 UTF-8 读取 06–07 和后续 SQL。跳过 `00_create_database.sql`，只在内存中将 01–07 的 USE 目标和第三阶段库存脚本的库名保护限定到刚建的副本。01 会重建表，请勿在已有业务库直接执行。

新增文件依次执行 [日历](../../analytics/dataset/calendar.sql)、[现货单与入库](../../analytics/dataset/history.sql)、[预售到货](../../analytics/dataset/presale.sql)、[每日销量](../../analytics/dataset/feature_dataset.sql) 和 [查询列授权](../../analytics/nl2sql/reader.sql)。先建统一数据再复验两轮，避免两次查询的输入发生变化。

```text
scripts/stage4/prepare.py → analytics/dataset/ → Stage4DailySales、Stage4Calendar、Stage4Stock
scripts/stage4/verify.py  → analytics/nl2sql/replay.py + reference.py → 两轮结果和另存修正
                         → analytics/dataset/export.py → 六份 CSV 和质量记录
analytics/prediction/train_predict.py → features.py 按商品构造历史窗口 → forecast.py 回测、重新拟合
                         → prediction_run、prediction_evaluation、prediction_result
scripts/stage4/demo.sql  → 选整批 → 仓管申请 → 店长审批 → 结束采购 → 整单验收
                         → 采购单、库存、审计、restock_feedback → Stage4RestockTrace
```

## 再次导出或逐轮运行

先[设置本次会话](#设置本次会话)。以下命令从基线库单独导出每题的预期值、实际列与行、执行情况和判断，以及数据集与质量记录。每次指定新目录。

```powershell
$env:STAGE4_ID = $env:STAGE4_BASE_ID
$env:STAGE4_WRITE_DB = ''
$run = "output/第四阶段/$(Get-Date -Format yyyyMMdd-HHmmss)"
Invoke-StageFourPython analytics/nl2sql/replay.py 1 --out "$run/r1.json"
Invoke-StageFourPython analytics/nl2sql/replay.py 2 --out "$run/r2.json"
Invoke-StageFourPython analytics/dataset/export.py --out "$run/data"
```

## 需要新一轮模型输出时

先[设置本次会话](#设置本次会话)。仅此步骤消耗模型额度。实测用已登录的 Codex CLI 0.179.0-alpha.5.1、`gpt-6.2-sol`、low。优先使用桌面环境中的 CLI 路径，也可从 PATH 获取。需要支持 `exec --ephemeral --ignore-user-config` 的版本。复跑原始 SQL 不要求安装 CLI。若换模型，通过 `--model` 指定账户可用型号并保留运行记录。

```powershell
$run = "output/第四阶段/生成-$(Get-Date -Format yyyyMMdd-HHmmss)"
Invoke-StageFourPython analytics/nl2sql/generate.py 1 --out "$run/r1"
Invoke-StageFourPython analytics/nl2sql/generate.py 1 --batch presale --out "$run/r1/presale"
# 先逐条检查首轮并执行，对照第 14 周逐题核对记录，再使用优化版。
Invoke-StageFourPython analytics/nl2sql/generate.py 2 --out "$run/r2"
Invoke-StageFourPython analytics/nl2sql/generate.py 2 --batch presale --out "$run/r2/presale"
```

[调用脚本](../../analytics/nl2sql/generate.py)在临时工作目录中通过标准输入发送模板、脱敏模式和题号与题干。不会提供 check 列、结果、数据库连接或表内客户数据。按 Q01–Q13 和 Q14–Q15 两批调用，四份 `raw.json` 保留模型解释，同目录 `run.json` 记录调用时间、模型、版本和摘要。生成有随机性，新回答可能不同。新建输出目录若已存在则停止。

新回答不会自动执行。先按[核对表](第14周/逐题核对.md)检查表名、列名、连接键、日期、状态、聚合和返回顺序。只复验只读查询。对新一轮，可在副本里用 SSMS 执行 `EXECUTE AS USER='Stage4Reader';`，再单独执行已检查的查询，最后运行 `REVERT;` 或断开该连接。比较结果时以[独立计算](../../analytics/nl2sql/reference.py)为准。[已归档重放入口](../../analytics/nl2sql/replay.py)使用固定摘要，不接受未检查的模型输出。

## 学期代码索引

第三阶段的 [procedure.sql](../../database/objects/procedure.sql)、[function.sql](../../database/objects/function.sql)、[trigger.sql](../../database/objects/trigger.sql)、[window_query.sql](../../database/queries/window_query.sql)、[recursive_query.sql](../../database/queries/recursive_query.sql)、[order_transaction.sql](../../database/sales/order_transaction.sql)、[restock_transaction.sql](../../database/restock/restock_transaction.sql) 及[双会话锁等待、隔离与死锁脚本](../../tests/concurrency/)按职责分别维护。窗口查询和第 13 周并发演示不属于第四阶段建库步骤。第四阶段的[预测补货过程](../../database/restock/prediction_restock.sql)在验收时调用原 `ReceiveRestock` 完成整单入库。

# 单门店周边店 · 第 14–15 周复现入口

接手后两周请先看[第 16–17 周交接说明](第16-17周交接.md)，也可下载[一页 Word 版](第16-17周交接.docx)。演示时可直接打开 [SSMS 原始截图及对应 SQL](实机复现/README.md)。

**首次建库请完整检出 `预购功能增加` 分支的同一版本。** 单独下载第四阶段目录可以查阅两轮 SQL、人工判断和 CSV，但建库还需要前三阶段的 20 份 SQL。已有专用库时可以直接复查。下文命令均从仓库根目录执行。

## 前期依赖与执行顺序

[prepare.py](prepare.py) 创建独立库后，按下表顺序自动执行。保留下列路径，无需手工逐个运行脚本。

| 顺序 | 前期来源 | 实际读取的 SQL | 沿用的项目设计 |
| --- | --- | --- | --- |
| 1 | 第一阶段 [第 1–4 周](../第1-4周业务产出/) | 01 至 07 共 7 份，从 `01_create_tables.sql` 到 `07_role.sql` | 商品、作品、会员、销售单和采购单等基础表、样例及约束 |
| 2 | 第二阶段 [第六周迁移](../第六周业务产出/migration.sql) | `migration.sql` | 将基础表迁移到后续门店工作台使用的结构 |
| 3 | 第二阶段 [第 7–9 周权限](../第7-9周业务产出/sql/01_web_security.sql) | `01_web_security.sql` | 为后续对象准备数据库角色与行级权限 |
| 4 | 第三阶段 [第 10–13 周](../第三阶段提交/代码/) | 依次为 `inventory_schema.sql`、`sales_schema.sql`、`sales_views.sql`、`function.sql`、`procedure.sql`、`trigger.sql`、`order_transaction.sql`、`restock_transaction.sql`、`recursive_query.sql` | 沿用现货计价、结账、整单入库和库存审计逻辑 |
| 5 | 第二阶段 [第 7–9 周门店扩展](../第7-9周业务产出/sql/) | 建好工作台序列后执行 `02_presale.sql`、`03_store.sql` | 同款可以预售和卖现货。取消时按截止时间判断退订金，到货时先留有效预订，余量转现货 |

按[第一周经营设计](../第1-4周业务产出/第一周%20业务设计.md)，同款周边的预售和现货共用库存。Q14 核对取消时是否应退订金，Q15 核对到货时还要留几件。例如，预订 3 在截止后、到货前取消，订金不退，到货时也不用再留那一件。第 15 周只按已成交的现货明细统计件数，预售提货和采购入库都不计为现货销量。

建库不执行 `00_create_database.sql`，不读取原验收库，也无需启动 Flask 工作台、解压旧提交包或运行第三阶段演示脚本。第 15 周样例与特征先装入专用库，再用同一份数据验证第 14 周两轮查询。已保存结果的复验不需要模型或网络。

## 已有实验库时复查

本机已建好 `AnimeGoodsStoreDB_Week6_Stage4_1224R002`。下列命令只读专用库，临时重导后与已保存文件比较。换机首次建库请先看下方环境与安装步骤。

```powershell
$py = '.\.conda-env\python.exe'
& $py .\第四阶段提交\verify.py
```

末行应为 `PASS`。首轮 15 条可执行，13 条正确。第二轮 15 条可执行，14 条正确。Q01 的列序另存修正后复核通过。第 15 周全量 540 行，前 432 行训练，后 108 行测试。

| 需要查的内容 | 文件 |
| --- | --- |
| 原始提问、模式、两轮提示 | [问题与核对方法](第14周/questions.tsv) · [脱敏字段及主外键](第14周/schema.md) · [初版](第14周/prompt1.txt) · [优化版](第14周/prompt2.txt) |
| 第 14 周人工核对 | [15 题的判断与依据](第14周/人工核对练习.md)，逐题对照 SQL、结果和原始业务规则 |
| 每题原始 SQL、错误分类与单独修正 | [逐题核对](第14周/逐题核对.md) · [首轮执行结果](第14周/r1/results.json) · [第二轮执行结果](第14周/r2/results.json) |
| 历史、日历、库存和数据集 | [数据说明及下一周输入](第15周/数据说明.md) · [特征 SQL](第15周/feature_dataset.sql) · [CSV](第15周/data/) · [质量检查](第15周/data/quality.json) |
| 当时怎么做、出错时怎么处理 | [四张 SSMS 原图](实机复现/SSMS原图/) · [实机步骤与补充截图](实机复现/README.md) · [AI 辅助记录](ai_log.md) |

## 运行环境与新建独立副本

实测为 Windows 本机默认实例，SQL Server 2025 Express 17.0.1000.7，兼容级别 170，Windows 集成身份，ODBC Driver 18，Python 3.12.15 与 pyodbc 5.3.0。上面的 `$py` 指向本机环境。换机可令 `$py = 'python'`，在已有 Python 3.12 环境运行 `& $py -m pip install pyodbc==5.3.0`，并准备好本机 SQL Server 与驱动。初始化需要建库和部署对象权限。查询复验使用可模拟库内 Stage4Reader 的身份。没有写入任何服务器登录、口令或 Web 配置。

已有库会拒绝重新初始化。首次在空环境安装可使用默认库名，重复实验时设置尚未使用的 8 位英文字母或数字后缀。后续复查该副本时，仍需在当前 PowerShell 窗口设置相同的 `STAGE4_ID`。

```powershell
$py = 'python'  # 指向已安装 pyodbc 的 Python 3.12
$env:STAGE4_ID = '1224R003'  # 省略此行则使用默认后缀 1224R002
& $py .\第四阶段提交\prepare.py
if ($LASTEXITCODE -ne 0) { throw '请核查初始化输出，不要重放原库。' }
& $py .\第四阶段提交\verify.py
if ($LASTEXITCODE -ne 0) { throw '复验未通过，请检查上面的输出。' }
```

[原应用初始化脚本](../第7-9周业务产出/scripts/init_demo.py)仅供对照。[数据库连接与批处理](db.py)按 GB18030 读取第 1–4 周 01–05，按 UTF-8 读取 06–07 和后续 SQL。01 会重建表，请勿在已有业务库直接执行。准备程序只在内存中将 01–07 的 USE 目标和第三阶段库存脚本的库名保护限定到刚建的副本，原文件保持不变。

新增文件依次执行 [日历](第15周/calendar.sql)、[现货单与入库](第15周/history.sql)、[预售到货](第15周/presale.sql)、[每日销量](第15周/feature_dataset.sql) 和 [查询列授权](第14周/reader.sql)。先建统一数据再复验两轮，避免两次查询的输入发生变化。不要从工作台打开此库，实时过期处理会改变冻结样例。

## 再次导出或逐轮运行

在 PowerShell 中从仓库根目录执行。每次新建带时间的本地目录。每轮结果包含每题的预期值、实际列与行、执行情况和判断。

```powershell
$run = "output/第四阶段/$(Get-Date -Format yyyyMMdd-HHmmss)"
& $py 第四阶段提交/第14周/replay.py 1 --out "$run/r1.json"
& $py 第四阶段提交/第14周/replay.py 2 --out "$run/r2.json"
& $py 第四阶段提交/第15周/export.py --out "$run/data"
```

[复验程序](verify.py)会比对两轮的实际差异与预期差异，另行执行 Q01 修正，检查演示 SQL 与原文的一致性，再临时重导全部 CSV。通过复验表示原始错误和修正均可重现。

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

[调用脚本](第14周/generate.py)在临时工作目录中通过标准输入发送模板、脱敏模式和题号与题干。不会提供 check 列、结果、数据库连接或表内客户数据。按 Q01–Q13 和 Q14–Q15 两批调用，四份 `raw.json` 保留模型解释，同行 `run.json` 记录调用时间、模型、版本和摘要。生成有随机性，新回答可能不同。新建输出目录若已存在则停止。

新回答不会自动执行。先按[核对表](第14周/逐题核对.md)检查表名、列名、连接键、日期、状态、聚合和返回顺序。只复验只读查询。对新一轮，可在副本里用 SSMS 执行 `EXECUTE AS USER='Stage4Reader';`，再单独执行已检查的查询，最后运行 `REVERT;` 或断开该连接。比较结果时以[独立计算](第14周/reference.py)为准。[已归档重放入口](第14周/replay.py)使用固定摘要，不接受未检查的模型输出。

第 16、17 周的预测与补货改造未在本次执行。交接时保留当前数据版本、训练和测试边界、日历与可售库存字段。

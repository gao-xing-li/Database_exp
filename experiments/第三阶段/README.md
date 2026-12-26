# 第 10–13 周数据库编程与事务处理

12 月预购补充见[网页演示步骤、第一阶段业务对照和实测截图](结果/预购演示与验收.md)。各周的原始实验结果见[按周实测记录](结果/README.md)。

本目录保存销售结账、库存与补货、销售报表及并发实验的说明和记录。销售侧安装方法、样例金额、双会话执行顺序和验收入口见 [A 侧交接](A侧交接.md)。

## 独立复验

从完整项目根目录运行。[换机说明](结果/预购演示与验收.md#换一台-windows-电脑运行)中的 Python 环境和 Web 依赖安装完成后，可用 Windows 集成身份和 ODBC Driver 18 在本机 SQL Server 复验。须有建库、部署对象和查看锁等待所需的权限。示例使用本机 1433 端口，按实例实际监听端口修改。

```powershell
$env:DB_SERVER = '127.0.0.1'
$env:DB_PORT = '1433'
$env:PYTHONUTF8 = '1'
python -u tests/stage3/replay.py
```

[独立复验程序](../../tests/stage3/replay.py)每次新建并保留带随机后缀的数据库，不读取原 A 验收库配置，不创建服务器登录。程序用库内用户验证 Web 角色和业务，再执行第三阶段 SQL 及并发检查。最后应输出 `PASS Web 与第三阶段隔离验收` 和本轮库名。程序不打开浏览器，现场操作见下一节。

## 启动统一工作台

1. **首次准备**时，按[换机运行说明](结果/预购演示与验收.md#换一台-windows-电脑运行)安装依赖、设置 SQL Server 连接和演示密码，然后从仓库根目录运行 `python scripts/stage3/prepare_stage3.py --acceptance`。这会创建 `AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance`，并生成与它配套的 `scripts/stage3/acceptance.local.json`。已有该库和配置可直接从第 2 步开始。
2. **日常展示**时，从仓库根目录运行 `python scripts/stage3/run_store_demo.py`。用原门店账号登录，现货、库存、预购和补货共用上述 A 验收库。若启动窗口提示进入隔离展示，本轮交易只保留到窗口关闭。

查看[原始验收样例](结果/课程验收对照.md#现场展示顺序)、[预购增量](结果/预购演示与验收.md)或[重放双会话实验](A侧交接.md#第-13-周逐步复现)。

## 助教验收入口

**四周共用一套 v2.0 程序与测试库，每周可以按表核对代码、用例和结果。** 请从完整仓库准备环境。初始化会调用前几周的建库脚本和 `web` 里的应用初始化代码。第 13 周沿用第 12 周的结账与补货事务，重放前按顺序重置专用测试基线。

| 周次 | 实现代码 | 验收用例与结果 |
|---|---|---|
| 第 10 周 | [存储过程](../../database/objects/procedure.sql)、[函数](../../database/objects/function.sql) | [库存与函数断言](../../tests/stage3/10_11_inventory_checks.sql)、[销售断言](../../tests/stage3/sales_checks.sql)、[第 10 周结果](结果/第10周结果记录.md) |
| 第 11 周 | [触发器](../../database/objects/trigger.sql)、[窗口查询](../../database/queries/window_query.sql) | [库存与触发器断言](../../tests/stage3/10_11_inventory_checks.sql)、[窗口查询验算](../../tests/stage3/sales_reporting_checks.py)、[第 11 周结果](结果/第11周结果记录.md) |
| 第 12 周 | [分类递归](../../database/queries/recursive_query.sql)、[结账事务](../../database/sales/order_transaction.sql)、[补货事务](../../database/restock/restock_transaction.sql) | [结账断言](../../tests/stage3/sales_checks.sql)、[补货用例](../../tests/stage3/12_restock_checks.sql)、[分类用例](../../tests/stage3/12_category_checks.sql)、[第 12 周结果](结果/第12周结果记录.md) |
| 第 13 周 | [九组 A/B 脚本与执行顺序](A侧交接.md#第-13-周逐步复现)、[独立清理](../../tests/concurrency/cleanup.sql) | [库存初始化](../../tests/stage3/baseline.sql)、[订单初始化](../../tests/stage3/sales_baseline.sql)、[验收驱动](../../tests/stage3/run_sales_acceptance.py)、[第 13 周结果](结果/第13周结果记录.md) |

[最终报告（SYSU LaTeX）](../../reports/第三阶段/第三阶段实验报告-修订版.pdf)记录小组分工、按周实测、预购扩展与整改经过。[课程验收对照](结果/课程验收对照.md)逐项列出课件要求与对应证据，[AI 使用记录](ai_log.md)记录辅助过程和验证结论。

2026-12-03 在新建的本机 A 验收副本上直接重放了最终九对 A/B 文件，九轮及随后的销售、库存、补货和分类回归全部通过。当天还从 Chrome 店员页面建单、确认结账，刷新后实收 171.95 元，日报及两条销售流水均对上。[本轮环境、订单及原始证据](结果/README.md#2026-12-03-本机联合复验)

| 要找的内容 | 入口 |
|---|---|
| 库存调整、警戒值、补货量 | [procedure.sql](../../database/objects/procedure.sql) · [function.sql](../../database/objects/function.sql) |
| 库存流水表与触发器 | [inventory_schema.sql](../../database/inventory/inventory_schema.sql) · [trigger.sql](../../database/objects/trigger.sql) |
| 补货验收、分类递归 | [restock_transaction.sql](../../database/restock/restock_transaction.sql) · [recursive_query.sql](../../database/queries/recursive_query.sql) |
| 第 13 周并发脚本、基线和清理 | [九组 A/B 脚本及执行顺序](A侧交接.md#第-13-周逐步复现) · [库存初始化](../../tests/stage3/baseline.sql) · [订单初始化](../../tests/stage3/sales_baseline.sql) · [清理脚本](../../tests/concurrency/cleanup.sql) |
| 共用来源字段与补货暂停接口 | [设计与交接](设计与交接.md) · [hold_restock.sql](../../tests/stage3/hold_restock.sql) |
| 验证状态与报告 | [带图的每周结果](结果/README.md) · [SYSU LaTeX 总报告](../../reports/第三阶段/第三阶段实验报告-修订版.pdf) · [报告源码](../../reports/第三阶段/main.tex) · [AI 使用记录](ai_log.md) |

## 可选：用普通 Stage3 库独立复现库存与补货实验

要在另一套数据上单独做库存与补货实验时，按本节准备普通 Stage3 库。统一工作台展示只需上面的 A 验收库。

在仓库根目录使用已安装 Web 依赖的 Python 3.12 或 3.13 环境和 SQL Server。Windows 本机需要已能以 Windows 身份连接 SQL Server，并装有 [应用的 Windows 依赖](../../web/requirements-windows.txt)。下面以端口 1433 为例。端口、安装和 SQL 登录方式见[第二阶段运行说明](../../web/README.md)。

```powershell
$env:DB_ADMIN_TRUSTED = '1'
$env:DB_PORT = '1433'
$stage3 = (Resolve-Path '.\scripts\stage3').Path
$env:COURSE_CONFIG = Join-Path $stage3 'config.local.json'
$demoPassword = Read-Host '设置第三阶段演示密码，至少12位' -AsSecureString
$env:COURSE_DEMO_PASSWORD = [System.Net.NetworkCredential]::new('', $demoPassword).Password
try {
    python '.\scripts\stage3\prepare_stage3.py'
    if ($LASTEXITCODE) { throw '初始化未通过，请核查数据库和配置' }
} finally {
    Remove-Item Env:COURSE_DEMO_PASSWORD
}
```

按上述命令初始化会创建 `AnimeGoodsStoreDB_Week6App_Stage3`，并将连接配置写入 `scripts/stage3/config.local.json`。脚本依次安装原 01–07、第六周迁移、Web 认证结构、第三阶段库存与销售对象，并创建 Web 账号。该库使用 `course_stage3_` SQL 登录前缀。配置启用 `inventory_v2` 和 `sales_v2`，应用据此选择库存与结账入口。

使用 A 验收库演示时，双击[门店工作台入口](../../scripts/stage3/run_store_demo.cmd)即可按需升级并打开网页。手动启动其他第三阶段样例库时，可用[增量升级脚本](../../web/scripts/upgrade_presale.py)并指定对应配置。

已有完整销售 v2 库及成交快照的，可在专用库单独执行[经营视图增量](../../database/sales/sales_views.sql)后使用原配置。该增量让已完成现货按实际成交价计入旧订单详情、商品销售和会员消费。仅装过 B 对象的环境请使用上面的完整联合库初始化流程，在独立实例或空闲的专用目标上准备，保留旧 B 数据。初始化遇到同名库、配置或登录会停止。

在刚才设置了 `COURSE_CONFIG` 的同一个 PowerShell 窗口中启动这个库的网页：

```powershell
python '.\web\run.py'
```

浏览器打开 [经营工作台](http://127.0.0.1:5000/)，用 `inventory` 或 `manager` 和刚设置的演示密码登录。从库存页选商品并填写增减量、原因和警戒值。点击「确认调整」后核对页面库存、建议补货量和数据库流水。实际量低于预留量时，仓管库存页标出缺少件数，并提示提交补货申请。只需改警戒值时填新值并点击「仅更新警戒值」。补货验收通过 SQL 入口演示。

## SQL 入口与验收

在 SSMS 中选择同一第三阶段库，并在不同会话间检查所选库名。先运行 [tests/stage3/baseline.sql](../../tests/stage3/baseline.sql)，每次改变 P/Q 或补货单状态的用例组之前重置一次。A 的草稿订单由销售侧脚本单独重置。

```sql
EXEC dbo.AdjustInventory
    @product_id = 90001301, @delta = -2, @reason = N'盘点少了两件', @employee_id = 2;
SELECT dbo.RestockQuantity(90001301, DEFAULT) AS suggested_quantity;

-- 重置基线后演示验收与分类子树。
EXEC dbo.ReceiveRestock @purchase_id = 90013101, @employee_id = 2;
EXEC dbo.ListCategorySubtree @category_id = 90001201;
```

| 用例组 | 执行脚本 | 通过判定 |
|---|---|---|
| 第 10–11 周库存 | [10_11_inventory_checks.sql](../../tests/stage3/10_11_inventory_checks.sql) | 正常与异常参数、补货量、单行和批量前后值、来源、回滚断言全部通过 |
| 第 12 周补货 | [12_restock_checks.sql](../../tests/stage3/12_restock_checks.sql) | 提交、重复拒绝、第二项库存超限回滚、修正后重试分别核对库存、验收和流水 |
| 第 12 周分类 | [12_category_checks.sql](../../tests/stage3/12_category_checks.sql) | 根、中间、叶和不存在编号分别返回 5、2、1、0 行，层级及路径符合样例 |
| Web 调用回归 | [test_web_inventory.py](../../tests/stage3/test_web_inventory.py) | 核对 Flask 路由传给 SQL 的员工和参数、角色权限、错误映射与 v1.0 兼容 |

SQL 断言脚本末尾输出 `PASS` 才算通过。本次结果可另存到 `output/`，与[历史记录](结果/README.md)对照。在专用副本内，用 [hold_restock.sql](../../tests/stage3/hold_restock.sql) 的 B1 完成入库写入并保留事务，再按 B2 在原会话提交或回滚。第 13 周的订单会话、锁与隔离级别实验由 A 的脚本接续。

```powershell
python -m pytest -q 'tests/stage3/test_web_inventory.py' 'web/tests/test_password_reset.py'
```

## 网页验收

日常 Web 源码在 `web`。新建 A 验收库会安装销售和库存程序对象，网页通过 `sales_v2` 使用数据库结账入口。查看已成交订单、库存流水与日报时，从[现场展示顺序](结果/课程验收对照.md#现场展示顺序)进入。

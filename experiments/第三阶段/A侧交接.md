# A 侧交接与验收

销售线使用 [销售结构](../../database/sales/sales_schema.sql)、[函数](../../database/objects/function.sql)、[销售统计过程](../../database/objects/procedure.sql)、[订单触发器](../../database/objects/trigger.sql)、[结账事务](../../database/sales/order_transaction.sql) 和 [窗口查询](../../database/queries/window_query.sql)。实测状态见[结果记录](结果/README.md)。

## 登记、结账和统计

草稿保存登记时的标价。订单绑定有效会员时按九五折试算，散客按原价。先将每件折后单价四舍五入到分，再乘数量。会员订单的 P 两件、Q 一件若分别登记为 12.50 元和 20 元，实付为 11.88 × 2 + 19.00 = 42.76 元，折扣合计 2.24 元。改变会员身份会改变草稿试算结果；以后改商品目录价不影响草稿的登记价。

店员或店长在原订单详情点“确认结账”。应用打开自动提交连接，仅传订单编号和登录员工编号。数据库过程锁订单、明细，再按商品编号从小到大锁商品及库存，保存每行实付比例和成交单价。订单转为完成时，触发器汇总本次状态变更涉及的商品需求，在扣减之前检查可售量。扣减完成后提交，库存触发器会按订单号和员工号留下流水。独立调用自行提交，有外层事务时由调用会话提交。普通店员和店长取消草稿走专门过程，数据库角色仅获得修改表头会员列的直接更新权限。

现货历史成交行在升级时按原保存单价回填，旧订单不会按今天的折扣重算。订单列表、详情和结账确认使用同一数据库价格视图。销售页可按日期查询，包含首尾两天。经营日报统计所有已完成订单，包括现货成交和预购提货。商品订单数按商品分别计算，总订单数按订单去重。无成交区间返回零合计和空商品列表。排名按实付额并列，累计和移动平均按完成时间、订单编号排序；最近三笔含当前单，前两笔按已有笔数计算。

## 独立副本与运行

从零复验时先看[新建隔离库的集成复验](README.md#独立复验)。以下步骤仅用于单独准备或重放固定名称的 A 验收库，保留既有成交记录时请跳过重放。

工作台的[经营日报](../../database/objects/procedure.sql)按成交日统计。第 15 周[普通补货数据集](../../analytics/dataset/feature_dataset.sql)另外限定 `SPOT`，排除预购提货。例如同一天预购提货 3 件、现货成交 2 件，日报为 5 件，预测输入为 2 件。面向原数据库角色的三个[经营视图](../../database/sales/sales_views.sql)保留各自的历史订单范围，已完成现货统一采用成交快照。跨报表对账比较同一笔单的贡献。本机独立复验记录见[12 月 3 日结果](结果/README.md#2026-12-03-本机联合复验)。

按[换机说明](结果/预购演示与验收.md#换一台-windows-电脑运行)在仓库根目录激活 Web 环境，用有本机建库和创建 SQL 登录权限的 Windows 身份运行。安装入口固定使用独立库 `AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance`，账号前缀为 `course_stage3a_`。若专用库及其配置已存在，可以直接重用；安装器遇到重名会停止。B 侧原有库及普通演示库各自保留。首次安装命令如下。

```powershell
$env:DB_ADMIN_TRUSTED = '1'
$env:DB_PORT = '1433'
$demoSecret = Read-Host '本次验收使用的演示密码（至少 12 位）' -AsSecureString
$env:COURSE_DEMO_PASSWORD = [Net.NetworkCredential]::new('', $demoSecret).Password
try {
    python 'scripts/stage3/prepare_stage3.py' --acceptance
    if ($LASTEXITCODE) { throw '请核对初始化结果' }
} finally {
    Remove-Item Env:COURSE_DEMO_PASSWORD
}
```

驱动会重置 P、Q、样例订单和流水。需要重跑时，请连接为重放准备的独立 SQL Server 实例，并保持验收库名称。严格只读核对请用[联合验收只读 SQL](结果/联合验收只读.sql)或已存截图。[网页展示](结果/课程验收对照.md#现场展示顺序)不会主动重置 P/Q，但打开业务页可能触发预购到期处理并释放预留。驱动使用两个业务连接和一个用于重置基线与观察锁的管理员连接，输出会话、锁、读数及每组断言的 PASS。

```powershell
$env:PYTHONUTF8 = '1'
python -u 'tests/stage3/run_sales_acceptance.py'
if ($LASTEXITCODE) { throw '验收失败，请检查上面的输出' }
$env:COURSE_CONFIG = (Resolve-Path 'scripts/stage3/acceptance.local.json').Path
python 'web/run.py'
```

浏览器验收时，用店员新建会员现货草稿，添加两种库存充足的商品，记录登记价、草稿试算额和结账实付，刷新并检查订单销售统计。用其订单号核对两条 SALE 流水，再试一次对已完成单结账。专用基线的四笔订单可在脚本结束后重置。销售统计用例另在外层事务内建立四笔早期成交单，结束时回滚，避免旧样例影响手算。

## 第 13 周逐步复现

1. 在独立重放实例上打开三个 SSMS 查询窗口，分别用作会话 A、会话 B 和观察窗口，都选择验收库。A、B 从 READ COMMITTED 开始，已有窗口可先执行[清理脚本](../../tests/concurrency/cleanup.sql)恢复会话设置。在 A、B 中各执行一次下面的查询，确认会话号不同，并记录 SQL Server 版本、隔离级别和 RCSI。

   ~~~sql
   SELECT @@SPID AS session_id, DB_NAME() AS database_name,
          SERVERPROPERTY('ProductVersion') AS sql_version,
          s.transaction_isolation_level, d.is_read_committed_snapshot_on
   FROM sys.dm_exec_sessions AS s
   JOIN sys.databases AS d ON d.database_id = DB_ID()
   WHERE s.session_id = @@SPID;
   ~~~

2. 每轮先在观察窗口依次执行[库存与补货初始化](../../tests/stage3/baseline.sql)、[销售订单初始化](../../tests/stage3/sales_baseline.sql)，把 P、Q 恢复到 10、8，并准备待入库单与待结账单。确认初始化成功后进入本轮场景。
3. 把下表的 A、B 文件分别打开在两个执行窗口。一次只选中一个标记和它下方的 SQL，选到下个标记之前。看到「等待」时，保持该查询窗口执行，在观察窗口确认阻塞，再切到另一个会话执行后续步骤。每个文件顶部会拦截整份执行。自动驱动也从这些文件读取相同片段。
4. 本轮结果核对完毕后，在原 A、B 窗口各整份执行一次[清理脚本](../../tests/concurrency/cleanup.sql)。如果查询仍在等待，先取消该查询，再执行清理。等两个窗口的 `open_transactions` 都为 0，再回观察窗口初始化下一轮。

| 场景 | A/B 脚本 | 执行与暂停顺序 | 验收预期 |
|---|---|---|---|
| 订单提交后补货 | [A](../../tests/concurrency/write_commit_A.sql) · [B](../../tests/concurrency/write_commit_B.sql) | A1 → B1 等待 → A2 提交 | P=13，订单完成，补货已入库 |
| 订单回滚后补货 | [A](../../tests/concurrency/write_rollback_A.sql) · [B](../../tests/concurrency/write_rollback_B.sql) | A1 → B1 等待 → A2 回滚 | P=15，订单恢复草稿，只留补货流水 |
| 脏读 | [A](../../tests/concurrency/dirty_A.sql) · [B](../../tests/concurrency/dirty_B.sql) | A1 → B1 读取 → A2 回滚 → 原样重跑 B1 作为 B2 | B 在 READ UNCOMMITTED 下先读 15，再读 10 |
| 已提交读 | [A](../../tests/concurrency/committed_A.sql) · [B](../../tests/concurrency/committed_B.sql) | A1 → B1 → A2 回滚 | B 在 READ COMMITTED 下读 10。RCSI 关时等待回滚，开时直接读到旧的已提交版本 |
| 不可重复读 | [A](../../tests/concurrency/nonrepeatable_A.sql) · [B](../../tests/concurrency/nonrepeatable_B.sql) | A1 读取 → B1 入库提交 → A2 再读 → A3 提交 | A 在 READ COMMITTED 下先读 10，再读 15 |
| 可重复读 | [A](../../tests/concurrency/repeatable_A.sql) · [B](../../tests/concurrency/repeatable_B.sql) | A1 读取 → B1 等待 → A2 再读 → A3 提交 | A 在 REPEATABLE READ 下两次均读 10，随后 B 入库 |
| 反向锁序 | [A](../../tests/concurrency/deadlock_A.sql) · [B](../../tests/concurrency/deadlock_B.sql) | A1 锁 P → B1 锁 Q → A2 等待 Q → B2 请求 P | A 收到 1205 并回滚，B 提交后 P=15、Q=13 |
| 统一锁序 | [A](../../tests/concurrency/ordered_A.sql) · [B](../../tests/concurrency/ordered_B.sql) | A1 → B1 等待 → A2 提交 | 两个业务都先锁 P 后锁 Q，最终 P=13、Q=10，各两条流水 |
| 同货争购 | [A](../../tests/concurrency/oversell_A.sql) · [B](../../tests/concurrency/oversell_B.sql) | A1 → B1 等待 → A2 提交 | 初始 P=10，两单各买 6 件。B 报 53206 并保留草稿，P 最终为 4 |

在观察窗口把 `@a`、`@b` 改成第 1 步查到的会话号，即可记录谁在等待、等待哪个资源，以及锁是授予还是排队。

~~~sql
DECLARE @a int = 0, @b int = 0;

SELECT session_id, blocking_session_id, wait_type, wait_resource
FROM sys.dm_exec_requests
WHERE session_id IN (@a, @b) AND blocking_session_id IN (@a, @b);

SELECT request_session_id, resource_type, request_mode, request_status, resource_description
FROM sys.dm_tran_locks
WHERE request_session_id IN (@a, @b)
  AND resource_database_id = DB_ID()
  AND resource_type IN ('KEY', 'RID', 'PAGE', 'OBJECT');
~~~

反向锁序对照用库存表的两条逐行更新模拟销售和补货。A 持有 P 再请求 Q，B 持有 Q 再请求 P。正式业务回归使用真实结账和补货过程，二者均先请求 P，后到者会在尚未取得 Q 时等待。死锁证据需要实际的 1205 和会话／锁记录，当前运行状态见结果目录。

[销售断言](../../tests/stage3/sales_checks.sql)另覆盖空单、非法日期与员工、批量完成时总需求超库存、预留边界、重复调用、实付快照和中途回滚。回滚用例仅在 A 副本的显式事务内创建临时测试触发器，确认 P 已扣库并写入流水后才在 Q 的更新上报错。回滚还会移除该测试触发器。[报表验算](../../tests/stage3/sales_reporting_checks.py)对比四笔手算累计、移动平均、并列排名、无销售日期和按商品汇总。

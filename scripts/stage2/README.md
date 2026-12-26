# 第1—4周建库代码：各阶段共用的v0.1起点

基础 SQL 统一保存在 [database/base/](../../database/base/)，供第 5 周 ER 展示、第 6 周迁移和第 7–9 周 Web 初始化使用。本目录提供生成 SQL 执行副本的工具。

## 基础文件与顺序

| 文件 | 用途 | 原编码 |
| --- | --- | --- |
| [00_create_database.sql](../../database/base/00_create_database.sql) | 创建或复用原名数据库；原始入口留档 | GB18030 |
| [01_create_tables.sql](../../database/base/01_create_tables.sql) | 重建15张业务表、主外键与原约束，会清空这些表的数据 | GB18030 |
| [02_insert_sample_data.sql](../../database/base/02_insert_sample_data.sql) | 装入固定商品、库存、会员、员工、销售与采购样例 | GB18030 |
| [03_crud.sql](../../database/base/03_crud.sql) | 基础增删改查演示，演示新增记录最终删除 | GB18030 |
| [04_query.sql](../../database/base/04_query.sql) | 九组业务查询 | GB18030 |
| [05_view.sql](../../database/base/05_view.sql) | 四个视图及查询展示 | GB18030 |
| [06_constraint.sql](../../database/base/06_constraint.sql) | 补充约束与16项正反例 | UTF-8 |
| [07_role.sql](../../database/base/07_role.sql) | 三类数据库角色、测试用户与6项权限正反例 | UTF-8 |

打开原SQL时按编码读取，中文注释与字符串都应正确显示。原文件包含 `USE AnimeGoodsStoreDB`，直接执行会切换数据库；仅改变SSMS下拉框不足以改变执行目标。

## 为第5、6周生成执行副本

在项目根目录打开 PowerShell，使用 Python 3.12 或 3.13 运行下列命令之一。不需要安装第三方包，也无需启动Flask。

```powershell
# 仅验收第5周
python scripts/stage2/prepare_acceptance.py week5

# 仅验收第6周，与第5周相互独立
python scripts/stage2/prepare_acceptance.py week6
```

[prepare_acceptance.py](prepare_acceptance.py)只生成本地SQL文件，不连接或修改数据库。输出位于项目根目录下的 `output/验收准备.local/week5/` 或 `output/验收准备.local/week6/`，统一为带BOM的UTF-8，原始SQL保持原样。已存在的输出目录会拒绝覆盖，可保留已有执行副本直接使用。此目录由Git忽略。

在SSMS连接自己的SQL Server实例，按所选阶段 README 逐个执行生成文件。生成的00文件只允许新建专用库，库已存在就报51200并停止；遇到任何非预期错误，都应停止，核对后再继续，不能跳过错误执行下一个文件。重复验收已有库时直接执行对应查询或回归，不重新执行建库与01脚本。

- 第5周生成00—08：新建 `AnimeGoodsStoreDB_Week5Review`，基础01—07，最后执行三个只读查询。只依赖基础SQL与第5周查询文件。
- 第6周生成00—07、10—15、20—21：独立建立Baseline，再取得数据完全相同的Target，最后迁移和回归。只依赖基础SQL与第6周两个正式脚本，不读取第5周文件。
- 第7—9周使用[web/scripts/init_demo.py](../../web/scripts/init_demo.py)，直接读取基础 01–07和第6周正式迁移，不需要生成上述执行副本，也不使用前两周的验收数据库。

## 不使用生成工具时

第5周可用SSMS新建 `AnimeGoodsStoreDB_Week5Review`，将01—07的执行文本中 `AnimeGoodsStoreDB` 替换为该专用库名，按顺序执行；最后同样替换第5周只读查询的USE目标。只编辑执行副本，原文件不覆盖。

第6周先按同样方法新建并装载 `AnimeGoodsStoreDB_Week6Baseline`。目标库必须取得相同原始时间值和全部数据，不能再独立运行02样例脚本；新建Target、建表后按外键顺序从Baseline复制15表全部列，再执行05—07。完整文件顺序、复制顺序和回归判定见[第6周说明](../../experiments/第二阶段/第六周/README.md)。

## 从这里返回

[总说明](../../experiments/第二阶段/README.md) · [第5周验收](../../experiments/第二阶段/第五周/README.md) · [第6周验收](../../experiments/第二阶段/第六周/README.md) · [第7—9周验收](../../web/README.md)

### 同一窗口连续验收

请用没有未提交事务的新查询窗口。第 6 周文件 12 在复制期间开启 XACT_ABORT，成功或异常退出时恢复先前设置。文件 15 会故意触发权限错误，因此若会话初始设置为 ON，请先执行 `SET XACT_ABORT OFF`。遇到 3930 等非预期错误应停止执行，并确认正在使用本版本新生成的执行副本。

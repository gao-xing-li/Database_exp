# 第 16 周 · 从每日现货销量到补货建议

在项目根目录打开 PowerShell。先按[建库与复验说明](../README.md#运行环境与新建独立副本)准备基线库，按[预测与普通补货](../README.md#预测与普通补货)另建开发库。基线库保留第 14、15 周样例，只在开发库安装与写入。Python 环境需要 pyodbc、scikit-learn 和 SQL Server ODBC Driver 18。

## 运行和复查

下面是单独运行第 16 周的方法。若已按第四阶段入口完成演示，可直接查看已写回的批次，无需重复安装。将示例后缀替换为实际值，写入库全名从开发库的 `READY` 行独立核对。

```powershell
$py = '.\.venv-stage4\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$env:STAGE4_BASE_ID = 'W16REF01'
$env:STAGE4_ID = 'W16DEV01'
$env:STAGE4_WRITE_DB = 'AnimeGoodsStoreDB_Week6_Stage4_W16DEV01'
& $py scripts/stage4/dev_db.py install 16   # 仅第一次安装时执行
if ($LASTEXITCODE -ne 0) { throw '请检查建库与安装结果' }
& $py analytics/prediction/train_predict.py
```

[训练入口](../../../analytics/prediction/train_predict.py)为每次运行申请一个新的 `run_id`。在 SSMS 中选中开发库，执行[查看预测.sql](../../../tests/prediction/查看预测.sql)，可以按该编号核对输入范围、108 条测试记录、误差和 6 条预测。结果表保存写回当时的库存快照，补货入库后仍可复算当时的建议。

成功后在仓库的 `output/第四阶段/<库后缀>-run<编号>-<时间>/` 生成运行、评估、预测三个 CSV 和两种方法的 `metrics.csv`。重导用 `& $py analytics/prediction/train_predict.py --export 2`，将 2 替换成实际编号。该操作不新增批次，失败运行只导出状态和原因。

## 如何得到建议

[预测模块](../../../analytics/prediction/)中的四个文件按以下顺序协作。

```text
SQL Server  Stage4DailySales + Stage4Calendar
                   ↓ 逐键核对冻结数据
features.py   每款商品按日期构造日历特征、昨日销量、前七日均值
                   ↓
forecast.py   前段拟合 → 逐日回测 → 全量重拟合 → 预测 12 月 24 日
                   ↓
train_predict.py   复核输入，读取 Stage4Stock 并检查在售状态
                   ↓
prediction_schema.sql   核对回测、预测和库存后原子发布
```

每款商品有 90 天。前 7 天只提供历史，训练段可拟合 65 天。冻结模型参数，逐日评估后 18 天，真实销量从次日才能进入窗口。以同一批商品日的前七天均值作对照。评估使用截零后的小数，整体 MAE、RMSE 直接汇总 108 条误差。正式模型另用每款 83 天重新拟合，目标日没有销量标签。

预测原值四舍五入到 8 位小数，再截零并向上取整为件数。安全库存采用警戒线，建议量为 `max(0, 件数 + 警戒线 + 预留 − 实存)`。第 17 周再核对最新库存与在途，详见[技术设计](../第16-17周技术设计.md#第-16-周预测与写回)。

## 测试

- 离线运行 `& $py -B -m unittest discover -s tests/prediction -p 'test_*.py' -v`。冻结 CSV 模拟数据库输入，覆盖时间窗口、标签扰动、错误数据、精度和库存边界。
- [数据库测试](../../../tests/prediction/integration.py)使用单独的测试库。按[自动化测试](../README.md#自动化测试)新建测试库，核对 `STAGE4_ID` 和 `STAGE4_WRITE_DB` 后部署第 16 周对象，运行 `tests/prediction/integration.py`。测试追加两次正常运行，并分别在发布时制造缺一条结果、商品下架。两次失败均应留下原因，评估和预测行数为零，下架改动应回滚。请勿在基线库或演示库执行。

## 实测与局限

[第 3 批运行元数据](结果/prediction_run.csv) · [108 个实际值与预测值](结果/prediction_evaluation.csv) · [按商品及整体计算的误差](结果/metrics.csv) · [次日六款建议](结果/prediction_result.csv) · [失败回滚记录](结果/集成测试摘录.txt)

2026-12-25 在开发库 `D25DEV01` 运行。第 1 批因事务边界错误失败，无残留回测或预测行。修复后第 2、3 批都成功，逐键对账结果与建议相同。第 3 批的四份 CSV 在补货完成后重新导出，逐字节一致。独立测试库 `D25TST01` 另测缺失一款和发布时商品下架，两次均保留失败原因和零条明细。

| 方法 | 同一组 108 个商品日的 MAE | RMSE |
| --- | ---: | ---: |
| 线性回归 | 1.31978 | 1.70893 |
| 近七日均值 | 1.20503 | 1.67690 |

整体两项指标均以近七日均值更低。线性回归只有 P006 的 MAE 略低。样例由规则合成，测试段没有节假日，P006 最后七天刻意无成交。这个窗口不足以说明哪种方法长期更好。按课程要求继续以回归结果演示写回和补货。12 月 24 日是预测日，没有当天真实销量可评分。

![运行批次、测试误差和六款建议](../实机复现/截图/05-prediction.png)

# 单门店周边商品经营系统

门店用 Web 工作台处理现货、预购、库存与采购。第四阶段在独立 SQL Server 副本上重放自然语言查询，再用 90 天现货销量预测次日需求，验证从补货建议到实际入库的全过程。两边复用建库脚本和整单入库过程，**预测实验不接入工作台**。

[第四阶段报告 PDF](reports/第四阶段/第四阶段实验报告.pdf) · [课堂演示](experiments/第四阶段/实机复现/README.md) · [小组分工](docs/小组分工.md) · [AI 使用记录](experiments/第四阶段/ai_log.md) · [任务书与设计](docs/README.md)

## 从这里开始

| 阶段 | 实验与复现 | 报告 |
| --- | --- | --- |
| 1–4 周 | [业务场景、表设计、约束和角色](experiments/第一阶段/README.md) · [建库原稿](database/base/) | [第一阶段](reports/第一阶段/main.pdf) |
| 5–9 周 | [ER 模型、规范化及迁移](experiments/第二阶段/README.md) · [Web 操作手册](web/02_操作手册.md) | [第二阶段](reports/第二阶段/第5-9周_阶段报告.pdf) |
| 10–13 周 | [存储过程、触发器、事务和双会话实验](experiments/第三阶段/README.md) · [预购验收](experiments/第三阶段/结果/预购演示与验收.md) | [第三阶段修订版](reports/第三阶段/第三阶段实验报告-修订版.pdf) |
| 14–17 周 | [建库、两轮 SQL、销量预测与补货](experiments/第四阶段/README.md) · [逐题核对](experiments/第四阶段/第14周/逐题核对.md) · [数据说明](experiments/第四阶段/第15周/数据说明.md) | [第四阶段](reports/第四阶段/第四阶段实验报告.pdf) · [LaTeX 源码与编译说明](reports/第四阶段/README.md) |

## 运行与验证

在包含本文件的根目录打开 PowerShell。各阶段可独立复验，先选目标再准备环境。原始 01 脚本会重建业务表，请使用专用实验库。

### 复现第四阶段

按[操作说明](experiments/第四阶段/README.md)准备 Python 3.13、ODBC Driver 18、本机 SQL Server 和 `analytics/requirements.txt`。先建只读复验用的基线副本，再另建可写副本。全程不需要 Web 账号，重放已有查询也无需模型账号。

```text
问题、模式与提示 → 两轮归档 SQL → 只读执行 → 独立核对
基础库 → 日历与销量视图 → 训练集和测试集 → 逐日回测 → 次日预测
                                             ↓
库存、预留和在途 → 补货建议 → 申请和审批 → 整单验收 → 库存流水与反馈
```

预期两轮原始成绩为 13/15 和 14/15，Q01 单独修正后为 15/15。销量数据共 540 行，最后 108 行用于回测。[第 16 周](experiments/第四阶段/第16周/README.md)核对误差和建议量，[第 17 周](experiments/第四阶段/第17周/README.md)核对 P004 少送拒收、补齐后实存 4 到 8，以及故障回滚和双会话防重。

### 复验早期数据库和 Web

第 5、6 周按[独立建库说明](scripts/stage2/README.md)生成执行副本。两条命令只生成文件。输出在 `output/验收准备.local/`。

```powershell
python scripts/stage2/prepare_acceptance.py week5
python scripts/stage2/prepare_acceptance.py week6
```

[第三阶段自动复验](tests/stage3/replay.py)使用 Windows 集成身份、ODBC Driver 18 和本机 SQL Server TCP 端口。账号需有建库、建库内用户、模拟用户及查看锁等待的权限。每次新建并保留随机后缀库，用 Flask 测试客户端和实际数据库检查五个账号、现货、预购、补货、报表与九组并发实验。不读取本机私有配置，不创建服务器登录。

```powershell
py -3.13 -m venv .venv
$web = '.\.venv\Scripts\python.exe'
& $web -m pip install -r web/requirements.txt -r web/requirements-windows.txt
$env:DB_SERVER = '127.0.0.1'
$env:DB_PORT = '1433'
& $web -X utf8 tests/stage3/replay.py
```

**在浏览器展示门店**，首次使用按[换机安装与账号配置](experiments/第三阶段/结果/预购演示与验收.md#换一台-windows-电脑运行)准备独立 A 样例库。已有配套配置时运行 `& $web scripts/stage3/run_store_demo.py`。旧的 `--replay` 入口会重置 A 库测试数据，日常展示不要附加该参数。页面到 SQL 的调用关系见[架构与接口](web/01_架构与接口.md)。

## 目录约定

| 位置 | 用途 |
| --- | --- |
| `database/` | 基础库、迁移、权限和业务对象。原始 00–05 使用 GB18030，06 起使用 UTF-8。 |
| `web/` · `analytics/` | Flask 工作台与测试，独立的查询、数据集及预测模块。 |
| `scripts/` · `tests/` | 安装、演示与验证入口，数据库断言和跨模块测试。 |
| `docs/` · `experiments/` · `reports/` | 任务和设计、各阶段原始证据、报告与编辑源文件。旧截图中的路径反映当时环境。 |
| `output/` | 本机生成的结果与验收记录。私有配置、口令和环境留在本机。 |

## 仓库维护与交付

维护时按模块改一份源文件。旧提交目录和历史版本可从 `7119f7a` 追溯。先提交要交付的内容，再在仓库根目录运行 `python scripts/package/build.py`。程序从同一个 Git 提交生成第四阶段作业和完整项目，输出至 `output/交付/`。两份课程包保留成员署名与实机原图，请仅用于课程提交。

对外分享源码时，取 `output/公开源码/` 下单独生成的 `单门店经营系统源码.zip`。它只带运行所需的代码、合成样例、已核对查询与独立说明，排除个人材料、截图、历史文档和本机配置。直接下载仓库快照仍会包含课程材料。文件范围、对应关系和验收记录见[仓库整理与交付](docs/设计与决策/仓库整理与交付.md)。个人课程总结由每位同学分别撰写。

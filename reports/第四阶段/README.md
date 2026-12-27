# 第 14–17 周阶段实验报告

[正式报告 PDF](第四阶段实验报告.pdf) · [LaTeX 源码](main.tex) · [第四阶段复现步骤](../../experiments/第四阶段/README.md)

## 编译

两份课程包均自带模板、校徽及正文引用的两张实测截图。请完整解压，保留 `reports/` 与 `experiments/` 的相对位置。使用支持中文及 TikZ 的 XeLaTeX，从解压后的项目根目录在 PowerShell 运行以下命令。首轮生成目录和引用，第二轮完成排版。命令另存编译结果，保留交付的 PDF。

```powershell
$target = (New-Item -ItemType Directory -Force -Path 'output/report-stage4').FullName
Push-Location -LiteralPath 'reports/第四阶段'
try {
    foreach ($pass in 1..2) {
        & xelatex -no-shell-escape -interaction=nonstopmode -halt-on-error -file-line-error "-output-directory=$target" main.tex
        if ($LASTEXITCODE) { throw "第 $pass 次编译失败，请检查 $target/main.log" }
    }
} finally { Pop-Location }
```

输出为 `output/report-stage4/main.pdf`。本机使用 Windows、MiKTeX、宋体、黑体、Times New Roman 和 Consolas。更换字体后可能需要调整分页。模板采用 NorthSecond 的 [SYSU 课程报告模板](https://github.com/NorthSecond/SYSU_Latex_Template)，原[类文件](SYSUReport.cls)、[校徽](figures/sysu.jpg)与[许可](LICENSE)随源码保留。

## 正文数据与图表

- 第 2 章使用[两轮逐题记录](../../experiments/第四阶段/第14周/逐题核对.md)及 [Q14 复验截图](../../experiments/第四阶段/实机复现/截图/01-refund.png)。补充反例独立于两轮原始成绩。
- 第 3 章的销量来自[历史明细和日销量](../../experiments/第四阶段/第15周/data/)，按商品日计算并保留零销量日。
- 第 4 章的 P006 曲线取自[第 3 批回测](../../experiments/第四阶段/第16周/结果/prediction_evaluation.csv)，按日期绘出实际销量、截零后的回归值和七日均值。图中两条曲线用五位小数，代码在 `main.tex` 的 TikZ 环境。分组 MAE 按 `actual_qty` 是否为零分组，分别取 `error_lr` 和 `error_mean7` 的绝对值均值。按全精度记录计算后再舍入。
- 第 5 章的[实测截图](../../experiments/第四阶段/实机复现/截图/06-restock.png)用 LaTeX 裁出反馈与流水区域。原始[演示库记录](../../experiments/第四阶段/第17周/结果/demo.json)、[独立测试库记录](../../experiments/第四阶段/第17周/结果/集成测试摘录.txt)和[旧入口复验](../../experiments/第四阶段/第17周/结果/审计整改复验.txt)分别保留，单号只在对应库内核对。

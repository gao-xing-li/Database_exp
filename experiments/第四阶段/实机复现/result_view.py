"""展示演示 SQL 的真实结果，用于截图。默认复现第 14–15 周，只在新目录写入 HTML。"""
import argparse
from contextlib import closing
from datetime import datetime
from html import escape
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "analytics/common"))
from db import DB, connect

VIEWS = [
    ("01-refund", "Q14　取消预订与退订金", ["首轮", "第二轮"]),
    ("02-arrival", "Q15　预售到货分配", ["首轮", "第二轮"]),
    ("03-columns", "Q01　在售商品的标价", ["首轮", "第二轮", "另存修正"]),
    ("04-dataset", "第 15 周　现货销量与库存", ["按日期切分", "各商品销量及期末库存"]),
]
GROUPS = {
    "base": VIEWS,
    "demo": [
        ("05-prediction", "第 16 周　次日销量与补货建议",
         ["运行历史与本单采用的批次", "后 18 天逐日回测　｜　误差单位为件，越低越好", "预测日的备货建议　｜　按写回时的库存计算"]),
        ("06-restock", "第 17 周　从建议量到实际入库",
         ["六款商品的采购决定", "P004　整单验收记录", "按采购单核对库存流水"]),
    ],
    "test": [
        ("07-rollback", "第 17 周　回滚与双会话验收",
         ["测试副本　｜　按原批次追溯验收尝试", "按采购单独立统计流水和成功反馈", "成功反馈写入时触发错误 54811"]),
    ],
}

STYLE = """
body {margin:0;color:#182c3d;font:18px/1.45 'Microsoft YaHei',sans-serif}
main {padding:32px 44px 38px;width:1100px;border-top:6px solid #116b61}
header,footer {display:flex;justify-content:space-between;font:16px Consolas,monospace;color:#476077}
h1 {margin:18px 0 10px;font-size:30px} h2 {margin:24px 0 9px;font-size:19px;color:#116b61}
table {width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td {text-align:left;padding:7px 14px;border-bottom:1px solid #d9e3ea;white-space:nowrap}
th {background:#e6f0f0} tr:nth-child(even) {background:#f6f9fb}
.null {color:#914807;font:17px Consolas,monospace} footer {margin-top:29px}
"""


def table(cursor):
    head = "".join(f"<th>{escape(col[0])}</th>" for col in cursor.description)
    body = []
    for row in cursor:
        cells = "".join('<td class="null">NULL</td>' if v is None
                        else f"<td>{escape(str(v))}</td>" for v in row)
        body.append(f"<tr>{cells}</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def render(out, group="base"):
    out.mkdir(parents=True, exist_ok=False)
    with closing(connect()) as conn:
        name, version = conn.execute(
            "SELECT DB_NAME(), CAST(SERVERPROPERTY('ProductVersion') AS varchar)").fetchone()
        if name != DB:
            raise RuntimeError("专用库名称不符")
        for stem, title, labels in GROUPS[group]:
            query = (HERE / (stem + ".sql")).read_text(encoding="utf-8-sig")
            if group == "base":
                # 连接已选定当前副本，跳过原 SSMS 脚本首行的固定库名。
                first, query = query.split("\n", 1)
                if first != "USE [AnimeGoodsStoreDB_Week6_Stage4_1224R002];":
                    raise ValueError(f"请核查 {stem} 的数据库选择语句")
            now = datetime.now().astimezone().isoformat(timespec="seconds")
            parts = [f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>{title}</title>',
                     f"<style>{STYLE}</style><main><header>SQL Server {escape(version)}"
                     f"<span>{stem}.sql</span></header><h1>{title}</h1>"]
            with closing(conn.execute(query)) as cursor:
                for i, label in enumerate(labels):
                    if (i and not cursor.nextset()) or not cursor.description:
                        raise ValueError(f"{stem} 缺少结果集")
                    parts.append(f"<h2>{label}</h2>" + table(cursor))
                if cursor.nextset():
                    raise ValueError(f"{stem} 返回了额外的结果集")
            parts.append(f"<footer>{escape(name)}<span>{now}</span></footer></main></html>")
            (out / (stem + ".html")).write_text("\n".join(parts), encoding="utf-8")
            print(stem, len(labels), "个结果集")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--group", choices=GROUPS, default="base")
    args = parser.parse_args()
    render(args.out, args.group)

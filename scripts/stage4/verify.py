"""重放历史作业，不调用模型，不创建库，不改数据库或已保存结果。"""
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "analytics/common"))
from db import DB, REPO, EVIDENCE

Q = REPO / "analytics/nl2sql"
DATA = EVIDENCE / "第15周/data"
sys.path[:0] = [str(Q), str(REPO / "analytics/dataset")]
from replay import query, reader, reviewed, run
from export import export, require


def normalized(text):
    return re.sub(r"\s+", " ", text.strip().rstrip(";"))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def check_refund_columns(conn, reviewed_sql):
    """冻结数据中应退与实退相等。对已核验的第二轮查询，另用两行只读样例辨别二者。"""
    sample = """
    WITH cases AS (
        SELECT 1 AS presale_id, CONVERT(datetime2(7),'2026-12-01T10:00:00.0000002') AS end_time
    ), reservations AS (
        SELECT n AS reservation_id, 1 AS presale_id, 'CANCELLED' AS reservation_status,
               DATEADD(nanosecond, offset_ns, end_time) AS cancelled_at,
               20 AS deposit_paid, refunded AS deposit_refunded
        FROM cases CROSS JOIN (VALUES (1,-100,0),(2,0,20)) t(n,offset_ns,refunded)
    )
    """
    # 只替换两个数据源，保留原始表达式、列序、连接与筛选。不会回写原文或改变原成绩。
    sql = reviewed_sql.replace("dbo.PresaleReservation", "reservations").replace("dbo.PresaleActivity", "cases")
    _, actual = query(conn, sample + sql)
    require(actual == [(1, 20, 0), (2, 0, 20)], "Q14 应退、实退列或截止时刻处理有误")
    print("PASS Q14 截止前 100 纳秒漏退及恰好截止时多退，已分开核对两列")


def check_demo(run_expected):
    rounds = [reviewed(n) for n in (1, 2)]
    fix = (Q / "fix_Q01.sql").read_text(encoding="utf-8")
    require(hashlib.sha256(fix.encode()).hexdigest() ==
            "6bf843db5d9402c973a2c4d65ba17cb5166a9f83796dd01f58ece32d3c63e244", "修正版有变化")
    for name, qid in [("01-refund", "Q14"), ("02-arrival", "Q15"), ("03-columns", "Q01")]:
        sql = (EVIDENCE / "实机复现" / f"{name}.sql").read_text(encoding="utf-8-sig")
        statements = [s.strip() for s in re.sub(r"--[^\n]*", "", sql).split(";") if s.strip()]
        expected = [r[qid] for r in rounds]
        if qid == "Q01":
            expected.append(fix.split("\n", 1)[1])
        require(list(map(normalized, statements[2:])) == list(map(normalized, expected)),
                f"SSMS 展示文本与原始查询不一致 {qid}")
    with reader() as conn:
        print("SQL Server", conn.execute("SELECT CAST(SERVERPROPERTY('ProductVersion') AS varchar),DB_NAME()").fetchone())
        perms = conn.execute("""SELECT HAS_PERMS_BY_NAME('dbo.SalesOrder','OBJECT','UPDATE'),
                                  HAS_PERMS_BY_NAME('dbo.Member','OBJECT','SELECT','phone','COLUMN')""").fetchone()
        require(tuple(perms) == (0, 0), "只读权限不符")
        check_refund_columns(conn, rounds[1]["Q14"])
        cols, rows = query(conn, fix)
        print("Q01 fix", cols, rows)
        require(rows == run_expected and cols == ["product_id", "product_name", "price"], "Q01 修正结果异常")


def check_data():
    with tempfile.TemporaryDirectory() as folder:
        fresh = Path(folder) / "data"
        export(fresh)
        require(read_json(fresh / "quality.json") == read_json(DATA / "quality.json"), "质量结果有差异")
        for path in fresh.glob("*.csv"):
            require((DATA / path.name).read_bytes() == path.read_bytes(), f"{path.name} 与实测导出不符")

    def load(name):
        with (DATA / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    full, train, test = map(load, ("feature_dataset", "train", "test"))
    require(train + test == full and len(train) == 432 and len(test) == 108, "分割有误")
    require(train[-1]["sale_date"] < test[0]["sale_date"], "集合时间交叉")
    require(set(full[0]) == {"product_id", "sale_date", "weekday_no", "is_weekend", "is_holiday",
                                     "is_workday", "holiday_name", "sales_qty", "split", "dataset_version"},
            "特征列发生变化")
    print("CSV 全量、时间顺序、6 个文件逐字节校验通过")


if __name__ == "__main__":
    for n, errors in [(1, {"Q14", "Q15"}), (2, {"Q01"})]:
        result = run(n)
        require(result["executed"] == 15 and {k for k, row in result["results"].items()
                                             if not row["correct"]} == errors, f"第 {n} 轮得分变化")
        require(json.loads(json.dumps(result, default=str)) == read_json(EVIDENCE / "第14周" / f"r{n}/results.json"),
                f"第 {n} 轮实测结果与保留记录不符")
    check_demo(result["results"]["Q01"]["expected"])
    check_data()
    print("PASS", DB, "两轮 30 次执行已复核，另存修正后 15/15。")

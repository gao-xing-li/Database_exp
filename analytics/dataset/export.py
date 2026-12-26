"""在固定输入版本上导出 CSV，按小票独立核对每一个商品日和库存流水。"""
from collections import Counter
from contextlib import closing
import argparse
import csv
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "common"))
from db import DB, connect

START = date(2026, 9, 25)
DAYS = [START + timedelta(days=i) for i in range(91)]
VERSION = "spot-20261223-v1"


def require(test, reason):
    if not test:
        raise ValueError(reason)


def read(conn, sql):
    cur = conn.execute(sql)
    fields = [col[0] for col in cur.description]
    return [dict(zip(fields, [int(x) if isinstance(x, bool) else x for x in row])) for row in cur]


def write_csv(folder, name, rows):
    with (folder / f"{name}.csv").open("x", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def check_calendar(day):
    d = day["sale_date"]
    holiday = "中秋节" if d.month == 9 and 25 <= d.day <= 27 else "国庆节" if d.month == 10 and d.day <= 7 else "无"
    weekend = d.weekday() in (5, 6)
    work = (not weekend and holiday == "无") or d == date(2026, 10, 10)
    flags = (d.isoweekday(), weekend, holiday != "无", work, holiday)
    fields = ("weekday_no", "is_weekend", "is_holiday", "is_workday", "holiday_name")
    require(tuple(day[k] for k in fields) == flags, f"{d} 日历不符")


def collect(conn):
    calendar = read(conn, """SELECT sale_date,weekday_no,is_weekend,is_holiday,is_workday,holiday_name
                             FROM dbo.Stage4Calendar ORDER BY sale_date""")
    require([c["sale_date"] for c in calendar] == DAYS, "90 天历史或次日特征缺失")
    for day in calendar:
        check_calendar(day)
    stock = read(conn, """SELECT product_id,product_code,product_name,on_hand_qty,reserved_qty,
                                 available_qty,reorder_point FROM dbo.Stage4Stock ORDER BY product_id""")
    ids = [s["product_id"] for s in stock]
    require(ids == list(range(1, 7)), "商品或库存缺失")
    # 用 ISO 文本保留 datetime2(7) 的第七位，便于在 CSV 中复查末日边界。
    history = read(conn, """SELECT o.order_id,o.order_no,o.order_type,o.order_status,
                         CONVERT(varchar(27),o.order_time,126) AS order_time,
                         IIF(o.member_id IS NULL,0,1) AS is_member,i.product_id,i.quantity,
                         i.unit_price,i.paid_unit_price,i.paid_rate
                         FROM dbo.SalesOrder o JOIN dbo.SalesOrderItem i ON i.order_id=o.order_id
                         ORDER BY o.order_id,i.product_id""")
    daily = read(conn, """SELECT product_id,sale_date,weekday_no,is_weekend,is_holiday,is_workday,
                                  holiday_name,sales_qty,split,dataset_version
                           FROM dbo.Stage4DailySales ORDER BY sale_date,product_id""")
    # 不从 Stage4DailySales 或其 SQL 聚合中取期望值。
    expected, excluded, invoices, moves = Counter(), Counter(), set(), Counter()
    for item in history:
        qty, pid, oid = item["quantity"], item["product_id"], item["order_id"]
        require(qty > 0, f"{oid} 非正数量")
        if item["order_status"] != "COMPLETED":
            excluded[item["order_status"]] += qty
        elif item["order_type"] != "SPOT":
            excluded[item["order_type"]] += qty
        else:
            d = date.fromisoformat(item["order_time"][:10])
            if not DAYS[0] <= d < DAYS[-1]:
                excluded["outside"] += qty
                continue
            invoices.add(oid)
            expected[d, pid] += qty
            if oid >= 150000:
                moves["SALE", oid, pid] -= qty
    require(dict(excluded) == {"outside": 6, "PRESALE": 1, "CANCELLED": 8, "CREATED": 7},
            "边界样例、草稿、取消或预售对照已变化")
    require(any(h["order_time"] == "2026-12-23T23:59:59.9999999" for h in history), "缺少末日边界单")
    keys = [(r["sale_date"], r["product_id"]) for r in daily]
    domain = [(d, p) for d in DAYS[:-1] for p in ids]
    metrics = dict(mismatched_product_days=sum(r["sales_qty"] != expected[k] for k, r in zip(keys, daily)),
                   missing_product_days=len(set(domain) - set(keys)), duplicates=len(keys) - len(set(keys)),
                   label_nulls=sum(r["sales_qty"] is None for r in daily))
    require(keys == domain and not any(metrics.values()), f"商品日或销量不符 {metrics}")
    totals, days = Counter(), Counter()
    for r in daily:
        d, p, qty = r["sale_date"], r["product_id"], r["sales_qty"]
        c = calendar[(d - START).days]
        require(all(r[k] == v for k, v in c.items()), f"{d} 特征有误")
        require(None not in r.values() and qty >= 0, f"{d} 商品 {p} 销量有误")
        require(r["split"] == ("train" if d < DAYS[72] else "test") and r["dataset_version"] == VERSION,
                f"{d} 集合或版本不符")
        kind = "holiday" if c["is_holiday"] else "workday" if c["is_workday"] else "weekend"
        totals[kind] += qty
        if p == ids[0]:
            days[kind] += 1
    require(sum(expected.values()) == sum(r["sales_qty"] for r in daily), "源明细与标签总量不符")
    means = {k: round(totals[k] / days[k], 3) for k in ("workday", "weekend", "holiday")}
    require(means["workday"] < means["weekend"] < means["holiday"], "三类日期的客流差异未体现")
    # 原 02 样例已经包含早期单据，本次流水仅覆盖新单。以原库存为基准做三方核对。
    for po, kind, pid, qty in conn.execute("""
            SELECT o.purchase_id,o.purchase_type,i.product_id,i.received_qty
            FROM dbo.PurchaseOrder o JOIN dbo.PurchaseOrderItem i ON o.purchase_id=i.purchase_id
            WHERE o.purchase_id>=140000 AND o.purchase_status='RECEIVED'"""):
        moves["RESTOCK" if kind == "RESTOCK" else "PRESALE_RECEIVE", po, pid] += qty
    balance = dict(enumerate([8, 5, 2, 12, 6, 9], start=1))
    reserved = Counter()
    audit = conn.execute("""SELECT business_type,source_id,product_id,before_on_hand,after_on_hand,
                                   before_reserved,after_reserved FROM dbo.InventoryAudit ORDER BY audit_id""").fetchall()
    for kind, oid, pid, old, new, old_hold, new_hold in audit:
        require(balance[pid] == old and reserved[pid] == old_hold, f"流水断档 {oid}/{pid}")
        require(moves.pop((kind, oid, pid), None) == new-old, f"库存与单据不符 {oid}/{pid}")
        require(new >= new_hold >= 0, f"预留未满足 {oid}/{pid}")
        balance[pid], reserved[pid] = new, new_hold
    require(not moves, "单据缺少库存流水")
    for r in stock:
        p = r["product_id"]
        require((balance[p], reserved[p], max(0, balance[p]-reserved[p])) ==
                (r["on_hand_qty"], r["reserved_qty"], r["available_qty"]), f"{p} 期末库存不符")
    require(reserved[1] == 2 and sum(reserved.values()) == 2, "PS002 预留异常")
    groups = {"feature_dataset": daily, "train": daily[:72 * len(ids)], "test": daily[72 * len(ids):]}
    require(groups["train"][-1]["sale_date"] < groups["test"][0]["sale_date"], "训练集与测试集重叠")
    stats = {}
    for name, rows in groups.items():
        stats[name] = dict(start=rows[0]["sale_date"], end=rows[-1]["sale_date"], rows=len(rows),
                           units=sum(r["sales_qty"] for r in rows),
                           zero_rows=sum(r["sales_qty"] == 0 for r in rows))
    require(stats["feature_dataset"]["zero_rows"] > 0, "缺少零销量样例")
    checks = dict(dataset_version=VERSION, status="PASS", products=len(stock), partitions=stats,
                  included_spot_orders=len(invoices), excluded_units=excluded,
                  calendar_days=days, store_units=totals, store_units_per_day=means, audit_rows=len(audit),
                  **metrics,
                  next_date=DAYS[-1], max_daily_qty=max(r["sales_qty"] for r in daily))
    return dict(**groups, history=history, stock=stock, calendar=calendar), checks


def export(folder):
    with closing(connect()) as conn:
        datasets, checks = collect(conn)
    folder.mkdir(parents=True, exist_ok=False)
    for name, rows in datasets.items():
        write_csv(folder, name, rows)
    checks["sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.glob("*.csv"))}
    (folder / "quality.json").write_text(json.dumps(checks, indent=2, default=str, ensure_ascii=False),
                                         encoding="utf-8")
    print(DB, checks["status"], checks["partitions"], checks["store_units_per_day"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True, help="使用新目录，保留原始数据与质量记录")
    export(parser.parse_args().out)

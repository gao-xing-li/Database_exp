"""在受检副本上运行预测，或用 --export RUN_ID 重导已提交的结果。"""
import argparse
from contextlib import closing
import csv
from datetime import datetime
from decimal import Decimal
from importlib.metadata import version
import json
from pathlib import Path
import platform
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/stage4"))
from dev_db import DB, REPO, connect
from features import DAYS, PRODUCTS, VERSION, build_samples
from forecast import check_frozen, fit_and_forecast, metrics, suggestion


def query(conn, sql, *params):
    """每个语句最多一个数据集；必须读到末尾才能发现服务器延迟返回的异常。"""
    with closing(conn.cursor()) as cur:
        cur.execute(sql, *params)
        rows = []
        while True:
            if cur.description:
                fields = [c[0] for c in cur.description]
                rows.extend(dict(zip(fields, row)) for row in cur)
            if not cur.nextset():
                return rows


def read_history(conn):
    calendar = query(conn, """SELECT sale_date,weekday_no,is_weekend,is_holiday,is_workday,holiday_name
                               FROM dbo.Stage4Calendar WITH(HOLDLOCK) ORDER BY sale_date""")
    daily = query(conn, """SELECT product_id,sale_date,weekday_no,is_weekend,is_holiday,is_workday,
                                  holiday_name,sales_qty,split,dataset_version
                           FROM dbo.Stage4DailySales WITH(HOLDLOCK) ORDER BY product_id,sale_date""")
    return daily, calendar


def start_run(conn):
    # 单独自动提交，后续模型异常或发布回滚均可保留本次记录。
    return query(conn, """
        INSERT dbo.prediction_run(target_date,dataset_version,model_name,model_version,feature_version,
                                  history_start,history_end,train_end,status)
        OUTPUT inserted.run_id
        VALUES(?,?,'LinearRegression',?,'weekday-holiday-lag1-mean7-v1',?,?,?,'RUNNING')
    """, DAYS[90], VERSION, version("scikit-learn"), DAYS[0], DAYS[89], DAYS[71])[0]["run_id"]


def write_rows(conn, table, run_id, rows):
    # 列名只来自下方两个固定的内部字典。定点数用十进制定长文本绑定，避免浮点回转。
    fields = list(rows[0])
    sql = f"INSERT dbo.{table}(run_id,{','.join(fields)}) VALUES(?{',?' * len(fields)})"
    def bind(x):
        return format(x, 'f') if isinstance(x, Decimal) else x
    with closing(conn.cursor()) as cur:
        cur.executemany(sql, [(run_id, *(bind(row[k]) for k in fields)) for row in rows])


def publish(conn, run_id, digest, evaluated, forecast, train_rows, refit_rows):
    dependencies = {"python": platform.python_version(), **{
        name: version(name) for name in ("pyodbc", "scikit-learn", "numpy", "scipy")}}
    # 带参数的批次可能由驱动包装成过程调用，BEGIN/COMMIT 必须在同一外层会话。
    query(conn, "SET NOCOUNT ON; SET XACT_ABORT ON; BEGIN TRANSACTION")
    query(conn, """
        DECLARE @lock int;
        EXEC @lock=sys.sp_getapplock @Resource=N'Stage4Restock',@LockMode='Exclusive',
             @LockOwner='Transaction',@DbPrincipal='public',@LockTimeout=10000;
        IF @lock < 0 THROW 54620,N'无法获取预测发布锁。',1;
        IF NOT EXISTS (SELECT 1 FROM dbo.prediction_run WITH(UPDLOCK,HOLDLOCK)
                       WHERE run_id=? AND status='RUNNING')
            THROW 54621,N'本运行不可发布。',1;
    """, run_id)
    if check_frozen(*read_history(conn)) != digest:
        raise ValueError("训练后销量或日历已发生变化")

    # 按主键次序锁住原表。只读取实时视图，不用第 15 周导出的库存快照代替。
    result = []
    for pid in PRODUCTS:
        rows = query(conn, """
            SELECT s.on_hand_qty,s.reserved_qty,s.available_qty,s.reorder_point
              FROM dbo.Product p WITH(UPDLOCK,HOLDLOCK)
              JOIN dbo.Inventory i WITH(UPDLOCK,HOLDLOCK) ON p.product_id=i.product_id
              JOIN dbo.Stage4Stock s ON s.product_id=i.product_id
             WHERE p.product_id=? AND p.product_status='ON_SALE'
        """, pid)
        if len(rows) != 1:
            raise ValueError(f"商品 {pid} 非在售或库存档案异常")
        result.append(dict(product_id=pid, **suggestion(forecast[pid], rows[0])))

    write_rows(conn, "prediction_evaluation", run_id, evaluated)
    write_rows(conn, "prediction_result", run_id, result)
    query(conn, "EXEC dbo.Stage4PublishPrediction ?,?,?,?,?",
          run_id, train_rows, refit_rows, digest, json.dumps(dependencies))
    query(conn, "COMMIT TRANSACTION")


def fail_or_recover(run_id, step, error):
    # 只记录校验消息和已知 SQL 异常。避免把驱动的连接信息写入运行表。
    detail = str(error) if isinstance(error, ValueError) else type(error).__name__
    if type(error).__module__ == "pyodbc" and error.args:
        detail += " SQLSTATE " + str(error.args[0])[:5]
        reasons = {"54610": "缺少发布事务锁", "54611": "回测不完整或实际值错误",
                   "54612": "商品结果不完整或库存快照不符", "54613": "运行状态或版本异常",
                   "54620": "获取发布锁失败", "54621": "运行已关闭",
                   "1205": "死锁", "2627": "键重复", "547": "约束冲突", "266": "事务计数异常"}
        for code in re.findall(r"\((\d+)\)", str(error)):
            if code in reasons:
                detail += f"，SQL {code} {reasons[code]}"
                break
    message = f"{step}失败，{detail}"[:1000]
    with closing(connect()) as conn:
        state = query(conn, "SELECT status FROM dbo.prediction_run WHERE run_id=?", run_id)
        if state and state[0]["status"] == "RUNNING":
            query(conn, """UPDATE dbo.prediction_run SET status='FAILED', finished_at=SYSDATETIME(),
                                error_message=? WHERE run_id=? AND status='RUNNING'""", message, run_id)
            state = query(conn, "SELECT status FROM dbo.prediction_run WHERE run_id=?", run_id)
        return state[0]["status"] if state else "UNKNOWN"


def run():
    with closing(connect()) as conn:
        run_id = start_run(conn)
        print(f"DB={DB} run_id={run_id} RUNNING", flush=True)
        step = "输入校验"
        try:
            daily, calendar = read_history(conn)
            samples = build_samples(daily, calendar)
            digest = check_frozen(daily, calendar)
            print(f"已逐键核对 {len(daily)} 个商品日与 {len(calendar)} 个日历日，版本 {VERSION}")
            step = "评估与重拟合"
            trained = fit_and_forecast(samples)
            step = "预测发布"
            publish(conn, run_id, digest, *trained)
        except Exception as exc:
            try:
                query(conn, "IF XACT_STATE() <> 0 ROLLBACK TRANSACTION")
            except Exception:
                conn.close()  # 断线或回执丢失，必须从新的受检连接查终态。
            try:
                state = fail_or_recover(run_id, step, exc)
            except Exception as check:
                raise RuntimeError(f"run_id={run_id} 状态未知，请先核对运行表") from check
            if state != "SUCCESS":
                raise RuntimeError(f"run_id={run_id} {state} {step}失败") from exc
            print(f"已复查 run_id={run_id} 提交成功，不重复发布。")
        return run_id


def save_csv(folder, name, rows):
    with (folder / name).open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: format(v, "f") if isinstance(v, Decimal) else v for k, v in row.items()})


def export(run_id):
    with closing(connect()) as conn:
        record = query(conn, "SELECT * FROM dbo.prediction_run WHERE run_id=?", run_id)
        if not record:
            raise ValueError(f"找不到 run_id={run_id}")
        evaluated = query(conn, """SELECT *,nonnegative-actual_qty AS error_lr,
                                          baseline_mean7-actual_qty AS error_mean7
                                   FROM dbo.prediction_evaluation WHERE run_id=? ORDER BY product_id,sale_date""", run_id)
        result = query(conn, "SELECT * FROM dbo.prediction_result WHERE run_id=? ORDER BY product_id", run_id)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder = REPO / "output" / "第四阶段" / f"{DB[-8:]}-run{run_id}-{stamp}"
    folder.mkdir(parents=True, exist_ok=False)
    save_csv(folder, "prediction_run.csv", record)
    status = record[0]["status"]
    print(f"DB={DB} run_id={run_id} {status} {folder}")
    if status == "SUCCESS":
        if [r["product_id"] for r in result] != list(PRODUCTS):
            raise ValueError("正式预测未准确覆盖六款商品")
        scores = metrics(evaluated)
        save_csv(folder, "prediction_evaluation.csv", evaluated)
        save_csv(folder, "prediction_result.csv", result)
        save_csv(folder, "metrics.csv", scores)
        for row in scores:
            print("{product_id} {method}: n={n} MAE={mae:.5f} RMSE={rmse:.5f}".format(**row))
        for row in result:
            print("P{product_id:03} 原值 {raw} 预计 {units} 件 建议补 {suggested_qty} 件".format(**row))
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=int, metavar="RUN_ID", help="只读重导已有运行")
    args = parser.parse_args()
    rid = run() if args.export is None else args.export
    try:
        export(rid)
    except Exception:
        print(f"导出失败，请核对后用 --export {rid} 重导。", file=sys.stderr)
        raise

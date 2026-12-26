"""在一次性副本上运行。真实提交两批，再分别测试缺结果和下架商品导致的失败。"""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "analytics/prediction"))
import train_predict as tp


def check(condition, detail):
    if not condition:
        raise AssertionError(detail)


def inspect_run(conn, run_id, status):
    row, = tp.query(conn, """
        SELECT status,finished_at,error_message,train_rows,refit_rows,
          (SELECT COUNT(*) FROM dbo.prediction_evaluation e WHERE e.run_id=r.run_id) AS evaluated,
          (SELECT COUNT(*) FROM dbo.prediction_result p WHERE p.run_id=r.run_id) AS predicted
        FROM dbo.prediction_run r WHERE run_id=?""", run_id)
    check(row["status"] == status and row["finished_at"], row)
    if status == "SUCCESS":
        check((row["train_rows"], row["refit_rows"], row["evaluated"], row["predicted"]) ==
              (390, 498, 108, 6) and row["error_message"] is None, row)
    else:
        check(row["error_message"] and row["evaluated"] == row["predicted"] == 0, row)
    print(run_id, row)


def expect_failure(conn, name, injection, reason):
    # 控制输入或插入的行数。连接、训练、写入、事务与运行状态更新均走原入口。
    before = tp.query(conn, "SELECT MAX(run_id) AS last_id FROM dbo.prediction_run")[0]["last_id"]
    with patch.object(tp, name, injection):
        try:
            tp.run()
        except RuntimeError as error:
            check(reason in str(error.__cause__), f"意外的失败原因：{error.__cause__}")
        else:
            raise AssertionError("故障用例意外成功")
    failed, = tp.query(conn, "SELECT run_id FROM dbo.prediction_run WHERE run_id>?", before)
    inspect_run(conn, failed["run_id"], "FAILED")
    tp.export(failed["run_id"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-id", required=True)
    args = parser.parse_args()
    check(args.test_id == os.environ.get("STAGE4_ID"), "请核对一次性副本后缀")
    original_write = tp.write_rows
    original_read = tp.read_history

    def omit_last(conn, table, run_id, rows):
        original_write(conn, table, run_id, rows[:-1] if table == "prediction_result" else rows)

    def stop_before_publish(conn):
        if tp.query(conn, "SELECT @@TRANCOUNT AS n")[0]["n"] == 1:
            # 在发布事务内下架，原始视图仍有 6 行。发布失败会整笔撤销这次改动。
            tp.query(conn, "UPDATE dbo.Product SET product_status='STOPPED' WHERE product_id=5")
            check(len(tp.query(conn, "SELECT product_id FROM dbo.Stage4Stock")) == 6, "库存对照丢失")
        return original_read(conn)

    with closing(tp.connect()) as conn:
        a, b = tp.run(), tp.run()
        check(b > a, "重复运行覆盖了旧批")
        expect_failure(conn, "write_rows", omit_last, "54612")
        expect_failure(conn, "read_history", stop_before_publish, "商品 5 非在售")
        check(tp.query(conn, "SELECT product_status FROM dbo.Product WHERE product_id=5") ==
              [{"product_status": "ON_SALE"}], "下架测试未回滚")
        for run_id in (a, b):
            inspect_run(conn, run_id, "SUCCESS")
            tp.export(run_id)
    print(f"PASS {tp.DB} 重跑、回测、缺结果及商品下架回滚")


if __name__ == "__main__":
    main()

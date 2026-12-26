"""在 A 专用副本以本机 Windows 身份重放。SQL 文件也可在 SSMS 逐段执行。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import os
import re
import time

import pyodbc

HERE = Path(__file__).resolve().parent
SCENARIO_DIR = HERE.parent / "concurrency"
WINDOW_QUERY = HERE.parents[1] / "database/queries/window_query.sql"
DATABASE = "AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance"


def read_sql(path, database):
    # SSMS 原脚本中的目标检查保留。隔离重放仅将 A 库字面量指向本轮新库。
    source = path.read_text(encoding="utf-8-sig")
    return source.replace(f"N'{DATABASE}'", f"N'{database}'")


def connect(database=DATABASE):
    if database != DATABASE and not re.fullmatch(r"AnimeGoodsStoreDB_Week6App_Stage3_Replay_[a-f0-9]{12}", database):
        raise ValueError("仅允许 A 验收库和第三阶段隔离复验库")
    server = os.environ.get("DB_SERVER", "127.0.0.1")
    if server not in {"127.0.0.1", "localhost"}:
        raise ValueError("A 侧验收仅支持本机 SQL Server。")
    port = int(os.environ.get("DB_PORT", "1433"))
    db = pyodbc.connect(
        f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER=tcp:{server},{port};DATABASE={database};"
        "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes;", autocommit=True, timeout=5)
    db.timeout = 30
    if db.execute("SELECT DB_NAME()").fetchval() != database:
        db.close()
        raise RuntimeError("连接的数据库与 A 验收副本不符")
    execute(db, "SET NOCOUNT ON; SET LOCK_TIMEOUT 20000; SET ARITHABORT ON; SET XACT_ABORT ON;")
    return db


def execute(db, sql, *, log=False):
    rows = []
    with closing(db.cursor()) as cur:
        cur.execute(sql)
        while True:
            if cur.description:
                names = [column[0] for column in cur.description]
                rows = [tuple(row) for row in cur.fetchall()]
                if log:
                    print(names, rows, flush=True)
            if not cur.nextset():
                return rows


def script(db, name):
    source = read_sql(HERE / name, db.getinfo(pyodbc.SQL_DATABASE_NAME))
    for batch in re.split(r"^\s*GO\s*$", source, flags=re.M | re.I):
        if batch.strip():
            execute(db, batch, log=True)


def reset(db):
    script(db, "baseline.sql")
    script(db, "sales_baseline.sql")


def steps(path, database):
    sections = re.split(r"^-- \[(\w+)\]\s*$", read_sql(path, database), flags=re.M)
    return dict(zip(sections[1::2], sections[2::2]))


def wait_for_lock(db, waiter, blocker):
    for _ in range(150):
        row = db.execute("SELECT wait_type,wait_resource FROM sys.dm_exec_requests "
                         "WHERE session_id=? AND blocking_session_id=?", waiter, blocker).fetchone()
        if row and str(row[0]).startswith("LCK_"):
            locks = db.execute("SELECT request_session_id,resource_type,request_mode,request_status,"
                               "resource_description FROM sys.dm_tran_locks WHERE request_session_id IN (?,?) "
                               "AND resource_database_id=DB_ID() AND resource_type IN ('KEY','RID','PAGE','OBJECT')",
                               waiter, blocker).fetchall()
            print("等待者 / 阻塞者", waiter, blocker, tuple(row), [tuple(lock) for lock in locks], flush=True)
            return
        time.sleep(.05)
    raise AssertionError(f"未观察到 {waiter} 等待 {blocker}")


def expect_error(action, number):
    try:
        action()
    except pyodbc.Error as exc:
        if not re.search(rf"\b{number}\b", str(exc)):
            raise
        print("观察到错误", number, str(exc), flush=True)
        return
    raise AssertionError(f"应收到错误 {number}")


def check_state(db, stock, orders=(), receipts=(), *, direct_changes=()):
    actual = execute(db, "SELECT on_hand_qty FROM dbo.Inventory WHERE product_id IN (90001301,90001302) ORDER BY product_id")
    assert tuple(row[0] for row in actual) == stock, actual
    expected_audit = []
    for oid, status in orders:
        assert db.execute("SELECT order_status FROM dbo.SalesOrder WHERE order_id=?", oid).fetchval() == status
        lines = db.execute("SELECT product_id,quantity,paid_unit_price FROM dbo.SalesOrderItem WHERE order_id=?", oid).fetchall()
        assert lines and all((row.paid_unit_price is not None) == (status == "COMPLETED") for row in lines)
        if status == "COMPLETED":
            expected_audit.extend(("SALE", oid, 1, row.product_id, -row.quantity) for row in lines)
    for rid, status in receipts:
        assert db.execute("SELECT purchase_status FROM dbo.PurchaseOrder WHERE purchase_id=?", rid).fetchval() == status
        lines = db.execute("SELECT product_id,received_qty,ordered_qty FROM dbo.PurchaseOrderItem WHERE purchase_id=?", rid).fetchall()
        assert lines and all(row.received_qty == (row.ordered_qty if status == "RECEIVED" else 0) for row in lines)
        if status == "RECEIVED":
            expected_audit.extend(("RESTOCK", rid, 2, row.product_id, row.ordered_qty) for row in lines)
    expected_audit.extend(("DIRECT", None, None, pid, delta) for pid, delta in direct_changes)
    audit = execute(db, "SELECT business_type,source_id,employee_id,product_id,on_hand_delta "
                        "FROM dbo.InventoryAudit WHERE product_id IN (90001301,90001302) ORDER BY audit_id")
    assert Counter(audit) == Counter(expected_audit), (audit, expected_audit)
    print("状态核对", stock, orders, receipts, "流水（来源类型、单号、员工、商品、增减量）", audit, flush=True)


def run_pair(control, scenario, rcsi):
    database = control.getinfo(pyodbc.SQL_DATABASE_NAME)
    a_steps = steps(SCENARIO_DIR / f"{scenario}_A.sql", database)
    b_steps = steps(SCENARIO_DIR / f"{scenario}_B.sql", database)
    reset(control)
    with closing(connect(database)) as a, closing(connect(database)) as b, ThreadPoolExecutor(2) as pool:
        aid, bid = (db.execute("SELECT @@SPID").fetchval() for db in (a,b))
        assert aid != bid
        print("场景 / A / B", scenario, aid, bid, flush=True)
        for db in (a,b):
            print("初始隔离级别", db.execute("SELECT transaction_isolation_level FROM sys.dm_exec_sessions "
                                           "WHERE session_id=@@SPID").fetchval())
        def step(db, name):
            print("A" if db is a else "B", name, flush=True)
            return execute(db, (a_steps if db is a else b_steps)[name], log=True)
        def blocked_b(name):
            future = pool.submit(step,b,name)
            wait_for_lock(control,bid,aid)
            return future

        if scenario in ("write_commit","write_rollback","ordered","oversell"):
            paired = scenario == "ordered"
            racing = scenario == "oversell"
            step(a,"pair_hold" if paired else "race_hold" if racing else "order_hold")
            other = blocked_b("receipt_pair" if paired else "race" if racing else "receipt")
            rollback = scenario == "write_rollback"
            step(a,"rollback" if rollback else "commit")
            if racing:
                expect_error(other.result,53206)
                check_state(control,(4,8),[(90013203,"COMPLETED"),(90013204,"CREATED")])
            else:
                other.result()
                result = (13,10) if paired else (15 if rollback else 13,8)
                check_state(control,result,[(90013202 if paired else 90013201,"CREATED" if rollback else "COMPLETED")],
                            [(90013102 if paired else 90013101,"RECEIVED")])
        elif scenario in ("dirty","committed"):
            step(a,"receipt_hold")
            if scenario == "dirty":
                assert step(b,"dirty") == [(15,)]
                step(a,"rollback")
                assert step(b,"dirty") == [(10,)]
            elif rcsi:
                assert step(b,"committed") == [(10,)]
                step(a,"rollback")
            else:
                other = blocked_b("committed")
                step(a,"rollback")
                assert other.result() == [(10,)]
            check_state(control,(10,8),receipts=[(90013101,"ORDERED")])
        elif scenario in ("nonrepeatable","repeatable"):
            repeatable = scenario == "repeatable"
            assert step(a,"read_repeatable" if repeatable else "read_committed") == [(10,)]
            if repeatable:
                other = blocked_b("receipt")
                assert step(a,"read_again") == [(10,)]
                step(a,"commit")
                other.result()
            else:
                step(b,"receipt")
                assert step(a,"read_again") == [(15,)]
                step(a,"commit")
            check_state(control,(15,8),receipts=[(90013101,"RECEIVED")])
        elif scenario == "deadlock":
            step(a,"dead_first")
            step(b,"dead_first")
            other = pool.submit(step,a,"dead_second")
            wait_for_lock(control,aid,bid)
            step(b,"dead_second")
            expect_error(other.result,1205)
            check_state(control,(15,13),direct_changes=[(90001301,5),(90001302,5)])
        cleanup = read_sql(SCENARIO_DIR / "cleanup.sql", database)
        for db in (a,b):
            assert db.execute("SELECT @@TRANCOUNT").fetchval() == 0
            execute(db, cleanup)
        print("PASS",scenario,flush=True)


def run(database):
    with closing(connect(database)) as control:
        version, rcsi = control.execute("SELECT CONVERT(varchar(40),SERVERPROPERTY('ProductVersion')),is_read_committed_snapshot_on "
                                        "FROM sys.databases WHERE database_id=DB_ID()").fetchone()
        print(database,version,"RCSI",rcsi,flush=True)
        for scenario in ("write_commit","write_rollback","dirty","committed","nonrepeatable","repeatable","deadlock","ordered","oversell"):
            run_pair(control,scenario,rcsi)
        for test in ("sales_checks.sql","12_restock_checks.sql","10_11_inventory_checks.sql","12_category_checks.sql"):
            reset(control)
            script(control,test)
            if test == "sales_checks.sql":
                script(control,WINDOW_QUERY)
        from sales_reporting_checks import verify_reports
        reset(control)
        verify_reports(control)
        print("PASS 全部场景、报表数值和两侧业务回归",flush=True)


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    if not __debug__:
        raise SystemExit("复验依赖 Python 断言，请勿使用 -O。")
    run(DATABASE)

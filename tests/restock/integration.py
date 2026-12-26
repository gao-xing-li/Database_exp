"""一次性副本的第 17 周集成测试。不复用开发演示库。

在项目根目录建库、verify、安装 16 和 17 后运行
python tests/restock/integration.py --test-id <与 STAGE4_ID 相同的测试后缀>
依赖 dev_db.connect 的三项选库检查。写入夹具、真实预测和采购，保留现场供对账。
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Barrier

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/stage4"))
from dev_db import connect

PROPOSE = "EXEC dbo.Stage4Propose '20261224','spot-20261223-v1',2"
APPROVE = "EXEC dbo.Stage4Approve ?,?,?,?,?,?,?"
CLOSE = "EXEC dbo.Stage4ClosePurchasing '20261224',3"
RECEIVE = "EXEC dbo.Stage4Receive ?,?,?,?"


def check(ok, detail):
    if not ok:
        raise AssertionError(detail)


def rows(c, sql, *params):
    """读尽过程返回的中间结果，仅交付最后一个有列的结果集。"""
    with closing(c.cursor()) as cur:
        cur.execute(sql, *params)
        result = []
        while True:
            if cur.description:
                result = [tuple(row) for row in cur.fetchall()]
            if not cur.nextset():
                return result


def one(c, sql, *params):
    result = rows(c, sql, *params)
    check(len(result) == 1, (sql, params, result))
    return result[0]


def call(c, cmd, *args, allowed=(0,)):
    # 不在 Python 中吞驱动异常。仅接受显式指定的 SQL error_number。
    code, message = one(c, f"""
        BEGIN TRY
            {cmd};
            SELECT 0 AS error_number, N'OK' AS message;
        END TRY
        BEGIN CATCH
            SELECT ERROR_NUMBER() AS error_number, ERROR_MESSAGE() AS message;
        END CATCH""", *args)
    # SESSION_CONTEXT 的读取本身可能开启语句事务，先单独取事务状态。
    state = one(c, """DECLARE @n int=@@TRANCOUNT, @x int=XACT_STATE();
        SELECT @n,@x,CONVERT(nvarchar(2000),SESSION_CONTEXT(N'inventory_audit'))""")
    check(state == (0, 0, None), (cmd, code, message, state))
    check(code in allowed, (cmd, args, code, message, allowed))
    return code


def race(label, first, second, allowed):
    """两个独立连接同时发起调用。每个线程仅使用自己的连接。"""
    gate = Barrier(2, timeout=20)

    def worker(task):
        with closing(connect()) as session:
            spid, = one(session, 'SELECT @@SPID')
            gate.wait()
            return spid, call(session, *task, allowed=allowed)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, [first, second]))
    check(results[0][0] != results[1][0], results)
    print(f"{label} (SPID, 错误号) {results}")
    return tuple(code for _, code in results)


def selected(c):
    return one(c, "SELECT MIN(run_id),MAX(run_id),COUNT(*) FROM dbo.Stage4LatestPrediction")


def train(c):
    last, = one(c, 'SELECT ISNULL(MAX(run_id),0) FROM dbo.prediction_run')
    subprocess.run([sys.executable, "-B", str(ROOT / "analytics/prediction/train_predict.py")],
                   cwd=ROOT, check=True)
    run, top, n = selected(c)
    check(run == top and n == 6 and run > last, ("未选中新批次", run, top, n, last))
    return run


def check_selection(c, source):
    """事务内临时克隆，打坏各自一项。结束后撤回全部克隆及测试改动。"""
    rows(c, "BEGIN TRANSACTION")
    try:
        copy_sql = """
            DECLARE @src bigint=?, @clone bigint;
            INSERT dbo.prediction_run(target_date,dataset_version,model_name,model_version,feature_version,
                history_start,history_end,train_end,started_at,status,finished_at,train_rows,refit_rows,input_digest,dependencies)
            SELECT target_date,dataset_version,model_name,model_version,feature_version,
                history_start,history_end,train_end,started_at,status,finished_at,train_rows,refit_rows,input_digest,dependencies
            FROM dbo.prediction_run WHERE run_id=@src;
            SET @clone=SCOPE_IDENTITY();
            INSERT dbo.prediction_result(run_id,product_id,raw,nonnegative,units,on_hand_qty,
                    reserved_qty,reorder_point,suggested_qty,snapshot_at)
            SELECT @clone,product_id,raw,nonnegative,units,on_hand_qty,reserved_qty,reorder_point,suggested_qty,snapshot_at
            FROM dbo.prediction_result WHERE run_id=@src;
            INSERT dbo.prediction_evaluation(run_id,product_id,sale_date,actual_qty,raw,nonnegative,baseline_mean7,lag1)
            SELECT @clone,product_id,sale_date,actual_qty,raw,nonnegative,baseline_mean7,lag1
            FROM dbo.prediction_evaluation WHERE run_id=@src;
            SELECT @clone;"""
        cases = {
            "失败": "UPDATE dbo.prediction_run SET status='FAILED',error_message=N'测试' WHERE run_id=?",
            "执行中": "UPDATE dbo.prediction_run SET status='RUNNING',finished_at=NULL WHERE run_id=?",
            "日期错": "UPDATE dbo.prediction_run SET target_date='20261223',history_end='20261222' WHERE run_id=?",
            "版本错": "UPDATE dbo.prediction_run SET dataset_version='other' WHERE run_id=?",
            "缺一款": "DELETE dbo.prediction_result WHERE run_id=? AND product_id=1",
            "缺一日": "DELETE dbo.prediction_evaluation WHERE run_id=? AND product_id=2 AND sale_date='20261209'",
        }
        for label, break_sql in cases.items():
            clone, = one(c, copy_sql, source)
            check(selected(c) == (clone, clone, 6), "结束时间相同应选新编号")
            rows(c, break_sql, clone)
            check(selected(c) == (source, source, 6), label)
        rows(c, "UPDATE dbo.prediction_run SET dataset_version='invalid'")
        check(selected(c) == (None, None, 0), "无可用批次时仍有预测")
    finally:
        rows(c, "IF XACT_STATE()<>0 ROLLBACK")
    check(selected(c) == (source, source, 6), "未恢复正常批次")
    print("PASS 选批、同刻决胜、排除", "、".join(cases), "和全无效")


def fixtures(c):
    # 造出可重复的盘亏、审批前到货和 ETA 边界。保留 PO002 及历史库存证据。
    rows(c, """
        EXEC dbo.AdjustInventory 1,-6,N'测试夹具：实存 1，预留 2',2;
        EXEC dbo.AdjustInventory 3,-3,N'测试夹具：补货缺口大于有效在途',2,10;
        EXEC dbo.AdjustInventory 6,-12,N'测试夹具：原建议为零，盘亏后需补货',2;
        INSERT dbo.PresaleActivity(presale_id,presale_code,product_id,start_time,end_time,
                                    presale_unit_price,deposit_per_unit,created_by,presale_status)
        VALUES(770,'TEST-770',3,'20261201','20261210',100,20,3,'PURCHASING');
        INSERT dbo.PurchaseOrder(purchase_id,purchase_no,supplier_id,purchase_type,presale_id,
                                 created_by,order_time,expected_arrival,purchase_status)
        SELECT id,CONCAT('TEST-',id),2,IIF(id=77007,'PRESALE','RESTOCK'),IIF(id=77007,770,NULL),
               3,'2026-12-20T06:00:00',DATEADD(minute,offset_min,CONVERT(datetime2,'20261224')),status
        FROM (VALUES (77001,420,'ORDERED'),(77002,540,'ORDERED'),(77003,419,'ORDERED'),
                     (77004,NULL,'ORDERED'),(77005,541,'ORDERED'),(77006,480,'CANCELLED'),
                     (77007,480,'ORDERED'),(77008,410,'ORDERED')) x(id,offset_min,status);
        INSERT dbo.PurchaseOrderItem(purchase_id,product_id,ordered_qty,unit_cost)
        VALUES(77001,3,1,10),(77002,3,2,10),(77003,3,5,10),(77004,3,7,10),
              (77005,3,11,10),(77006,3,13,10),(77007,3,17,10),(77008,6,100,10);
    """)


def request(c, run, product):
    rid, net = one(c, """SELECT d.request_id,d.request_net FROM dbo.restock_decision d
        JOIN dbo.WebRestockRequest r ON d.request_id=r.request_id
        WHERE d.run_id=? AND d.product_id=? AND d.state='PENDING'
          AND r.proposed_qty=d.request_net AND r.decided_by IS NULL""", run, product)
    return rid, net


def decline_pending(c):
    for rid, in rows(c, "SELECT request_id FROM dbo.restock_decision WHERE state='PENDING'"):
        call(c, APPROVE, rid, 3, 0, None, None, "测试夹具，本次不采购", None)
        check(one(c, """SELECT state,approved_qty,purchase_id FROM dbo.restock_decision WHERE request_id=?""",
                  rid) == ('DECLINED', 0, None), "批零不应创建订单")


def note(*ids, conclusion="NOT_IN_TIME"):
    return json.dumps([dict(purchase_id=i, conclusion=conclusion, evidence="测试夹具，供应商确认")
                       for i in ids], ensure_ascii=False)


def legacy_approval(c, run, product, rid, net):
    """原过程仍接受普通申请，但不能单独决定预测单，包括批零。"""
    count = one(c, "SELECT COUNT(*) FROM dbo.PurchaseOrder")
    for qty in (net, 0):
        call(c, "EXEC dbo.WebOrderRestock ?,?,2,15,3", rid, qty, allowed=(54723,))
        check(request(c, run, product) == (rid, net), "旧过程消耗了预测申请")
        check(one(c, "SELECT COUNT(*) FROM dbo.PurchaseOrder") == count, "旧过程留下孤立订单")
    print("PASS 原审批入口拒绝预测申请的正量与批零，申请仍可正常处理")


def legacy_receipt(c, po):
    before = snapshot(c, po)
    feedback = one(c, "SELECT COUNT(*) FROM dbo.restock_feedback WHERE purchase_id=?", po)
    for entry in ("ReceiveRestock", "WebReceiveStoreOrder"):
        call(c, f"EXEC dbo.{entry} ?,2", po, allowed=(54724,))
        check(snapshot(c, po) == before, ("原入口改变了预测单", entry))
        check(one(c, "SELECT COUNT(*) FROM dbo.restock_feedback WHERE purchase_id=?", po) == feedback,
              "旧过程不应伪造一次预测验收")
    print("PASS 旧收货和网页收货均拒绝预测单，单头、明细、库存、审计与反馈未变", po)


def exercise_transit(c, run):
    call(c, "EXEC dbo.Stage4Propose '20261223','spot-20261223-v1',2", allowed=(54702,))
    call(c, "EXEC dbo.Stage4Propose '20261224','spot-20261223-v1',3", allowed=(53313,))
    rows(c, "UPDATE dbo.Employee SET employee_status='INACTIVE' WHERE employee_id=2")
    try:
        call(c, PROPOSE, allowed=(53313,))
    finally:
        rows(c, "UPDATE dbo.Employee SET employee_status='ACTIVE' WHERE employee_id=2")
    rows(c, "UPDATE dbo.Product SET product_status='STOPPED' WHERE product_id=5")
    race("并发申请", (PROPOSE,), (PROPOSE,), (0,))
    check(one(c, "SELECT COUNT(*) FROM dbo.restock_decision WHERE run_id=?", run) == (6,), "应恰有六款")
    check(one(c, "SELECT COUNT(*) FROM dbo.WebRestockRequest") == (4,), "应仅为 1、3、4、6 各申请一次")
    check(rows(c, """SELECT product_id,state,request_id FROM dbo.restock_decision
          WHERE run_id=? AND product_id IN (2,5) ORDER BY product_id""", run)
          == [(2, "SKIPPED", None), (5, "SKIPPED", None)], "库存足和下架都应跳过")
    call(c, CLOSE, allowed=(54715,))
    r1, n1 = request(c, run, 1)
    u1, = one(c, 'SELECT units FROM dbo.prediction_result WHERE product_id=1 AND run_id=?', run)
    check(n1 == u1 + 5 + 2 - 1, "预留缺口错误或误抵扣 PO002")
    call(c, APPROVE, r1, 3, n1, 2, 15, "仅测试", None, allowed=(54714,))
    blank = " \t\r\n\u3000\u00a0"
    invalid_note = json.dumps([dict(purchase_id=2, conclusion="NOT_IN_TIME", evidence=blank)])
    call(c, APPROVE, r1, 3, n1, 2, 15, "已核实", invalid_note, allowed=(54714,))
    call(c, APPROVE, r1, 3, 200, 2, 15, blank, note(2), allowed=(54713,))
    call(c, APPROVE, r1, 3, 0, None, None, blank, None, allowed=(54713,))
    check(request(c, run, 1) == (r1, n1), "空白说明改变了审批状态")
    print("PASS 调量、批零、逐单核实依据均拒绝纯空白")
    rows(c, "UPDATE dbo.Product SET product_status='STOPPED' WHERE product_id=1")
    call(c, APPROVE, r1, 3, n1, 2, 15, "仅测试", note(2), allowed=(54709,))
    call(c, APPROVE, r1, 3, 0, None, None, "已下架，停止采购", None)
    rows(c, "UPDATE dbo.Product SET product_status='ON_SALE' WHERE product_id IN (1,5)")

    r6, n6 = request(c, run, 6)
    check(n6 > 0 and one(c, "SELECT suggested_qty FROM dbo.prediction_result WHERE run_id=? AND product_id=6",
                        run) == (0,), "盘亏应以现场库存重新计算")
    call(c, "EXEC dbo.WebReceiveStoreOrder 77008,2")
    call(c, APPROVE, r6, 3, n6, 2, 15, "逾期单已补齐", None, allowed=(54711,))
    call(c, APPROVE, r6, 3, 0, None, None, "逾期单已补齐", None)
    check(one(c, "SELECT approval_net,purchase_id FROM dbo.restock_decision WHERE request_id=?", r6)
          == (0, None), "未抵扣的逾期单到货后应批零")

    r3, n3 = request(c, run, 3)
    legacy_approval(c, run, 3, r3, n3)
    manifest, = one(c, "SELECT request_transit FROM dbo.restock_decision WHERE request_id=?", r3)
    check({m["purchase_id"]: m["category"] for m in json.loads(manifest)} == {
        77001: "TIMELY", 77002: "TIMELY", 77003: "OVERDUE", 77004: "UNKNOWN", 77005: "LATE"},
        ("跨边界和取消、预售订单分类", manifest))
    check(one(c, "SELECT request_timely,request_on_hand FROM dbo.restock_decision WHERE request_id=?", r3)
          == (3, 0), "07:00 和 09:00 两笔共 3 件，仅这两笔有效")
    for invalid in (None, note(77003), note(77003,77003), note(77003,77004,conclusion="IN_TIME")):
        call(c, APPROVE, r3, 3, n3, 2, 15, "测试夹具", invalid, allowed=(54714,))
    # 已抵扣的普通采购到货，用真实旧事务核实库存与在途抵扣只发生一次。
    for old in (77001, 77002):
        call(c, "EXEC dbo.ReceiveRestock ?,2", old)
    call(c, APPROVE, r3, 3, n3, 2, 15, "按净需求采购", note(77003,77004))
    t, h, net, po = one(c, """SELECT approval_timely,approval_on_hand,approval_net,purchase_id
        FROM dbo.restock_decision WHERE request_id=?""", r3)
    check((t,h,net) == (0,3,n3) and po is not None, ("在途转实存后净需求应相同", t,h,net,n3))
    print(f"PASS 盘亏、下架、逾期、未知、晚到与有效在途 3→0，实存 0→3，净需求 {net} 不变")
    return po, net


def exercise_approval(c, a):
    old, old_net = request(c, a, 4)
    # 首次跳过后发生盘亏。重放原批应保留当时的决定，新批须按新库存产生申请。
    call(c, "EXEC dbo.AdjustInventory 2,-28,N'测试夹具：首次跳过后盘亏',2")
    replayed = rows(c, PROPOSE)
    skipped = next(row for row in replayed if row[1] == 2)
    check(skipped[4] == 0 and skipped[6] == "SKIPPED" and "首次决定时" in skipped[-1], skipped)
    b = train(c)
    call(c, APPROVE, old, 3, old_net, 2, 15, "已过期", None, allowed=(54708,))
    call(c, PROPOSE)
    check(request(c, b, 2)[1] == 5, "新批未识别 P002 跳过后的盘亏")
    print("PASS 同批返回首次决定，新批按盘亏后库存重算 P002 缺口 5 件")
    check(one(c, "SELECT COUNT(*) FROM dbo.restock_decision WHERE run_id=? AND product_id=4", b)
          == (0,), "旧申请须先关闭")
    check(one(c, "SELECT state,purchase_id FROM dbo.restock_decision WHERE run_id=? AND product_id=3", b)
          == ("SKIPPED", None), "已订商品不应跨批再订")
    call(c, APPROVE, old, 3, 0, None, None, "B 已发布，关闭 A 的旧申请", None)
    call(c, PROPOSE)
    r, q = request(c, b, 4)
    reason = "按件调量，多备一件"
    for actor, qty, supplier, price, text, error in [
        (2, q, 2, 15, reason, 53313), (3, -1, 2, 15, reason, 54707),
        (3, Decimal("1.25"), 2, 15, reason, 54707),
        (3, Decimal("2.000000001"), 2, 15, reason, 54707),
        (3, q, 2, Decimal("15.00001"), reason, 54712),
        (3, 2147483647, 2, 15, reason, 54725),
        (3, q, -1, 15, reason, 54712), (3, q, 2, 0, reason, 54712),
        (3, q+1, 2, 15, " ", 54713), (3, 0, None, None, None, 54713),
    ]:
        call(c, APPROVE, r, actor, qty, supplier, price, text, None, allowed=(error,))
    check(request(c, b, 4) == (r, q), "无效审批损坏原申请")
    print("PASS 数量与单价超精度、库存容量溢出均在下单前拒绝")
    order = (APPROVE, r, 3, q+1, 2, 15, "\t" + reason + "\u3000", None)
    result = race("并发审批", order, order, (0,54706))
    check(sorted(result) == [0,54706], "须恰有一次生成订单")
    call(c, *order, allowed=(54706,))
    po, approved = one(c, """SELECT purchase_id,approved_qty FROM dbo.restock_decision
        WHERE product_id=4 AND run_id=? AND state='ORDERED' AND reason=?""", b, reason)
    check(approved == q+1, "调量未保存")
    decline_pending(c)
    call(c, RECEIVE, po, 4, approved, 2, allowed=(54716,))
    legacy_receipt(c, po)
    call(c, "EXEC dbo.Stage4ClosePurchasing '20261224',2", allowed=(53313,))

    # 新批中 P001 仍缺货。要么申请先提交，结束采购被拒，要么先结束采购，申请被拒。
    current = train(c)
    pair = race("申请与结束采购", (PROPOSE,), (CLOSE,), (0,54703,54715))
    check(pair in ((0,54715),(54703,0)), ("竞态结果不符", pair))
    if pair[0] == 0:
        request(c, current, 1)
        check(one(c, "SELECT closed_at FROM dbo.restock_day") == (None,), "存在未决时关闭了采购")
        decline_pending(c)
        call(c, CLOSE)
    stamp = one(c, "SELECT CONVERT(varchar(33),closed_at,126),closed_by FROM dbo.restock_day")
    call(c, CLOSE)
    check(stamp[0] and stamp[1] == 3 and
          one(c, "SELECT CONVERT(varchar(33),closed_at,126),closed_by FROM dbo.restock_day") == stamp,
          "重复结束应保持原时间")
    check(one(c, "SELECT COUNT(*) FROM dbo.restock_decision WHERE state='PENDING'") == (0,)
          and one(c, "SELECT COUNT(*) FROM dbo.restock_decision WHERE purchase_id IS NOT NULL") == (2,),
          "结束采购后须无未决且仅两笔采购")
    print(f"PASS 跨批 {a} → {b} → {current}，仅 P003、P004 下单，采购结束 {stamp}")
    return b, po, approved


def snapshot(c, po):
    return one(c, """
        SELECT o.purchase_status,o.received_by,o.received_time,i.ordered_qty,i.received_qty,
               s.on_hand_qty,s.reserved_qty,
               (SELECT COUNT(*) FROM dbo.InventoryAudit WHERE business_type='RESTOCK' AND source_id=o.purchase_id),
               (SELECT COUNT(*) FROM dbo.restock_feedback WHERE status='SUCCESS' AND purchase_id=o.purchase_id)
        FROM dbo.PurchaseOrder o JOIN dbo.PurchaseOrderItem i ON i.purchase_id=o.purchase_id
        JOIN dbo.Inventory s ON s.product_id=i.product_id WHERE o.purchase_id=?""", po)


def reject(c, po, product, counted, error):
    before = snapshot(c, po)
    marker, = one(c, "SELECT ISNULL(MAX(feedback_id),0) FROM dbo.restock_feedback")
    call(c, RECEIVE, po, product, counted, 2, allowed=(error,))
    after = snapshot(c, po)
    check(before == after, ("拒收改变原单", before, after))
    rec = one(c, """SELECT attempted_product_id,product_id,status,error_number,received_qty,audit_id
                     FROM dbo.restock_feedback WHERE feedback_id>? AND purchase_id=?""", marker, po)
    check(rec == (product, 4, "FAILED", error, 0, None), ("拒收反馈未关联真实商品",rec))
    return before


def inject_failure(c, po, approved):
    # AFTER 触发器先验证交易确已执行到最后一步，再抛唯一指定错误。仅对这笔成功反馈生效。
    rows(c, f"""
        CREATE TRIGGER dbo.Stage4TestRejectSuccess ON dbo.restock_feedback AFTER INSERT AS
        BEGIN
            SET NOCOUNT ON;
            IF EXISTS (SELECT 1 FROM inserted WHERE purchase_id={int(po)} AND status='SUCCESS')
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM inserted f JOIN dbo.InventoryAudit a ON a.audit_id=f.audit_id
                    JOIN dbo.PurchaseOrder o ON o.purchase_id=f.purchase_id
                    JOIN dbo.Inventory i ON i.product_id=f.product_id
                    WHERE f.purchase_id={int(po)} AND o.purchase_status='RECEIVED'
                      AND i.on_hand_qty=a.after_on_hand AND a.on_hand_delta=f.received_qty)
                    THROW 54810, N'反馈前缺少已入库单据、库存或流水。',1;
                THROW 54811, N'测试夹具：单据、库存与流水已写，故意阻止成功反馈提交。',1;
            END;
        END""")
    try:
        prior = reject(c, po, 4, approved, 54811)
    finally:
        rows(c, "DROP TRIGGER dbo.Stage4TestRejectSuccess")
    check(prior[0] == 'ORDERED' and prior[4] == prior[7] == prior[8] == 0, prior)
    print(f"PASS 注入 54811，purchase_id={po}，回滚前基线与回滚后均为 {prior}，已另记失败反馈")


def verify_success(c, run, po, product, approved, prior):
    current = snapshot(c, po)
    check(current[0] == 'RECEIVED' and current[1] == 2 and current[2] is not None and
          current[3:] == (approved, approved, prior[5]+approved, prior[6], 1, 1), (prior,current))
    trace = one(c, """SELECT run_id,product_id,approved_qty,received_qty,before_on_hand,after_on_hand,
                      before_reserved,after_reserved,feedback_status FROM dbo.Stage4RestockTrace
                      WHERE purchase_id=?""", po)
    check(trace == (run,product,approved,approved,prior[5],current[5],prior[6],prior[6],"SUCCESS"),trace)
    print("PASS 唯一收货及原批追溯", po, trace)


def exercise_receipts(c, a, p3, q3, b, p4, q4):
    legacy_receipt(c, p4)
    reject(c, p4, 4, q4-1, 54720)
    almost = Decimal(q4) - Decimal("0.000000001")
    reject(c, p4, 4, almost, 54720)
    check(one(c, """SELECT TOP (1) counted_qty FROM dbo.restock_feedback
        WHERE purchase_id=? ORDER BY feedback_id DESC""", p4) == (almost,), "拒收实点量被舍入")
    train(c)
    call(c, PROPOSE, allowed=(54703,))
    call(c, RECEIVE, 2, 1, 10, 2, allowed=(54717,))
    check(one(c, """SELECT purchase_id,run_id FROM dbo.restock_feedback
                     WHERE attempted_purchase_id=2 AND status='FAILED' AND error_number=54717""")
          == (None,None), "历史单不得关联新预测")
    reject(c, p4, 3, q4, 54718)
    reject(c, p4, 4, Decimal('1.5'), 54720)
    inject_failure(c, p4, q4)
    prior = snapshot(c, p4)
    call(c, RECEIVE, p4, 4, q4, 2)
    reject(c, p4, 4, q4, 54719)
    verify_success(c, b, p4, 4, q4, prior)
    prior = snapshot(c, p3)
    command = (RECEIVE,p3,3,q3,2)
    codes = race("并发验收", command, command, (0,54719))
    check(sorted(codes) == [0,54719], "应成功一次、拒绝一次")
    verify_success(c, a, p3, 3, q3, prior)
    check(rows(c, """SELECT i.product_id,i.received_qty FROM dbo.PurchaseOrder o
        JOIN dbo.PurchaseOrderItem i ON o.purchase_id=i.purchase_id WHERE o.purchase_no='PO002'
        AND o.purchase_status='ORDERED' ORDER BY i.product_id""") == [(1,0),(2,0)], "历史多品单 PO002 被误收")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-id", required=True, help="仅用于本轮夹具的一次性库后缀")
    args = parser.parse_args()
    check(args.test_id == os.environ.get("STAGE4_ID"), "测试后缀不一致")
    with closing(connect()) as c:
        check(c.autocommit, "测试必须使用自动提交连接")
        db, = one(c, "SELECT DB_NAME()")
        print("测试夹具，独立副本", db, flush=True)
        check(one(c, "SELECT closed_at FROM dbo.restock_day") == (None,) and
              one(c, "SELECT COUNT(*) FROM dbo.restock_decision") == (0,) and
              one(c, "SELECT COUNT(*) FROM dbo.WebRestockRequest") == (0,) and
              one(c, "SELECT COUNT(*) FROM dbo.restock_feedback") == (0,),
              "仅允许使用尚未申请、下单和收货的第17周测试副本")
        if selected(c)[2] == 0:
            call(c, PROPOSE, allowed=(54704,))
            check(one(c, "SELECT COUNT(*) FROM dbo.restock_decision") == (0,), "无批次仍产生申请")
        a = train(c)
        check_selection(c, a)
        fixtures(c)
        p3, q3 = exercise_transit(c, a)
        b, p4, q4 = exercise_approval(c, a)
        exercise_receipts(c, a, p3, q3, b, p4, q4)
        # 普通请求不挂预测，仍允许按原流程下单并收货。
        rid, = one(c, "EXEC dbo.WebRequestRestock 5,1,2")
        call(c, "EXEC dbo.WebOrderRestock ?,1,2,15,3", rid)
        po, = one(c, "SELECT purchase_id FROM dbo.WebRestockRequest WHERE request_id=?", rid)
        before = snapshot(c, po)
        call(c, "EXEC dbo.WebReceiveStoreOrder ?,2", po)
        after = snapshot(c, po)
        check(after[0] == "RECEIVED" and after[5] == before[5]+1 and after[-2:] == (1, 0),
              "普通单应沿用原流程，只新增一条入库流水")
        print("PASS 普通申请、旧下单、网页收货仍可用")
        print("PASS 第17周单据、在途、审批、回滚、双会话和追溯", db, flush=True)


if __name__ == '__main__':
    main()

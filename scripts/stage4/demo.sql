-- 在全新的第四阶段开发副本先完成预测、安装第 17 周增量，再运行 python dev_db.py demo。
-- 每个入口独立提交。本例只处理这批申请和新建的 P004 单据，已有演示结果不重置。
SET NOCOUNT ON;
DECLARE @day date = '20261224', @version varchar(32) = 'spot-20261223-v1',
        @warehouse int = 2, @manager int = 3, @product int = 4, @run bigint;
IF NOT EXISTS (SELECT 1 FROM dbo.restock_day WHERE target_date=@day
               AND dataset_version=@version AND closed_at IS NULL)
    OR EXISTS (SELECT 1 FROM dbo.restock_decision)
    OR EXISTS (SELECT 1 FROM dbo.WebRestockRequest WHERE decided_by IS NULL)
    THROW 54800, N'请使用尚未开展采购的开发副本，已留证的采购和库存不重置。', 1;
SELECT @run = MIN(run_id) FROM dbo.Stage4LatestPrediction
WHERE target_date=@day AND dataset_version=@version
HAVING COUNT(*)=6 AND MIN(run_id)=MAX(run_id);
IF @run IS NULL
    THROW 54801, N'尚无覆盖 6 款的有效预测，请先运行 train_predict.py。', 1;

-- 1. 原建议来自发布时快照。旧单 PO002 的两款商品虽有在途，预计到货日已过。
SELECT DB_NAME() AS experiment_db, @day AS business_day, @version AS version,
       @run AS selected_run, @warehouse AS warehouse_actor, @manager AS manager_actor;
SELECT p.product_code,r.raw,r.units,r.on_hand_qty,r.reserved_qty,r.reorder_point,r.suggested_qty
FROM dbo.prediction_result r JOIN dbo.Product p ON p.product_id=r.product_id
WHERE r.run_id=@run ORDER BY r.product_id;
SELECT o.purchase_no,o.expected_arrival,i.product_id,i.ordered_qty
FROM dbo.PurchaseOrder o JOIN dbo.PurchaseOrderItem i ON i.purchase_id=o.purchase_id
WHERE o.purchase_no='PO002' AND o.purchase_status='ORDERED' ORDER BY i.product_id;

-- 2. 仓管根据现场需求申请。店长选 P004 多备一件，其余正量申请逐笔批零。
EXEC dbo.Stage4Propose @day, @version, @warehouse;
DECLARE @request int, @net int, @approved int, @po int, @other int, @reason nvarchar(200);
SELECT @request=request_id,@net=request_net FROM dbo.restock_decision
WHERE run_id=@run AND product_id=@product AND state='PENDING';
IF @request IS NULL OR @net<1 OR (SELECT COUNT(*) FROM dbo.restock_decision WHERE run_id=@run)<>6
    THROW 54802, N'与样例不符，请核实选批结果和 P004 库存。', 1;
SET @approved=@net+1;
EXEC dbo.Stage4Approve @request,@manager,@approved,2,15.00,N'派蒙徽章近期动销，店长多备 1 件。';
SELECT @po=purchase_id FROM dbo.restock_decision WHERE run_id=@run
    AND product_id=@product AND approved_qty=@approved AND state='ORDERED';
IF @po IS NULL THROW 54803, N'找不到本次批准的 P004 采购单。', 1;
WHILE EXISTS (SELECT 1 FROM dbo.restock_decision WHERE run_id=@run AND state='PENDING')
BEGIN
    SELECT TOP(1) @other=request_id,
        @reason=CASE WHEN product_id IN (1,2) THEN N'旧单 PO002 已逾期，先联系供应商核实。'
                     ELSE N'店长将本次采购预算集中于派蒙徽章，其余商品暂缓。' END
    FROM dbo.restock_decision WHERE run_id=@run AND state='PENDING' ORDER BY product_id;
    EXEC dbo.Stage4Approve @other,@manager,0,NULL,NULL,@reason;
END;
EXEC dbo.Stage4ClosePurchasing @day,@manager;
SELECT product_id,request_id,request_net,approval_net,approved_qty,reason,purchase_id,state
FROM dbo.restock_decision WHERE run_id=@run ORDER BY product_id;

-- 3. 点收少 1 件，整单拒收。只接受约定的数量错误，逐项对账后才可独立重试。
DECLARE @short int=@approved-1, @before int, @held int;
SELECT @before=on_hand_qty,@held=reserved_qty FROM dbo.Inventory WHERE product_id=@product;
BEGIN TRY
    EXEC dbo.Stage4Receive @po,@product,@short,@warehouse;
    THROW 54804, N'少送时意外验收成功。', 1;
END TRY
BEGIN CATCH
    IF ERROR_NUMBER()<>54720 THROW;
END CATCH;
DECLARE @remaining int=@@TRANCOUNT, @tx_state int=XACT_STATE();
IF @remaining<>0 OR @tx_state<>0 OR SESSION_CONTEXT(N'inventory_audit') IS NOT NULL
   OR NOT EXISTS (SELECT 1 FROM dbo.Inventory WHERE product_id=@product AND on_hand_qty=@before AND reserved_qty=@held)
   OR NOT EXISTS (SELECT 1 FROM dbo.PurchaseOrder WHERE purchase_id=@po AND purchase_status='ORDERED'
                  AND received_time IS NULL AND received_by IS NULL)
   OR NOT EXISTS (SELECT 1 FROM dbo.PurchaseOrderItem WHERE purchase_id=@po AND product_id=@product
                  AND ordered_qty=@approved AND received_qty=0)
   OR EXISTS (SELECT 1 FROM dbo.InventoryAudit WHERE business_type='RESTOCK' AND source_id=@po)
   OR (SELECT COUNT(*) FROM dbo.restock_feedback WHERE purchase_id=@po AND status='FAILED'
       AND error_number=54720 AND counted_qty=@short AND received_qty=0 AND audit_id IS NULL)<>1
    THROW 54805, N'拒收后的单据、库存、事务或失败记录不符，停止演示。', 1;
SELECT @po AS rejected_purchase,@approved AS ordered_qty,@short AS counted_qty,
       @before AS unchanged_on_hand,54720 AS expected_error,@@TRANCOUNT AS open_transactions;

-- 4. 同一单补齐后整单验收，按采购号回查原建议、两次尝试和唯一的库存流水。
EXEC dbo.Stage4Receive @po,@product,@approved,@warehouse;
IF NOT EXISTS (SELECT 1 FROM dbo.Inventory WHERE product_id=@product AND on_hand_qty=@before+@approved AND reserved_qty=@held)
   OR (SELECT COUNT(*) FROM dbo.InventoryAudit WHERE business_type='RESTOCK' AND source_id=@po)<>1
   OR (SELECT COUNT(*) FROM dbo.restock_feedback WHERE purchase_id=@po)<>2
   OR NOT EXISTS (SELECT 1 FROM dbo.restock_feedback f JOIN dbo.InventoryAudit a ON a.audit_id=f.audit_id
                  JOIN dbo.PurchaseOrder o ON o.purchase_id=f.purchase_id
                  JOIN dbo.PurchaseOrderItem i ON i.purchase_id=o.purchase_id AND i.product_id=f.product_id
                  WHERE f.run_id=@run AND f.purchase_id=@po AND f.product_id=@product AND f.status='SUCCESS'
                    AND o.purchase_status='RECEIVED' AND f.received_qty=@approved AND i.received_qty=@approved
                    AND a.source_id=@po AND a.before_on_hand=@before AND a.after_on_hand=@before+@approved)
    THROW 54806, N'足额入库后的单据、实存、审计或成功反馈不一致。', 1;
SELECT * FROM dbo.Stage4RestockTrace WHERE run_id=@run AND product_id=@product;
SELECT feedback_id,run_id,purchase_id,product_id,counted_qty,received_qty,status,error_number,
       error_message,audit_id,attempted_at FROM dbo.restock_feedback WHERE purchase_id=@po ORDER BY feedback_id;
SELECT N'PASS' AS demo_result,@run AS run_id,@po AS purchase_id,@before AS before_on_hand,
       @approved AS received_qty,@before+@approved AS after_on_hand;

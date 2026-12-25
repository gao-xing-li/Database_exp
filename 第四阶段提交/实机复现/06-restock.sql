-- 在演示开发库查原批、决策、尝试和审计。失败尝试不参与成功流水汇总。
SET NOCOUNT ON;
DECLARE @po int, @run bigint;
SELECT @run=run_id,@po=purchase_id FROM dbo.restock_decision WHERE product_id=4 AND purchase_id IS NOT NULL;
IF @po IS NULL THROW 54830,N'请在完成 P004 演示的开发库查询。',1;
SELECT run_id AS [批次],product_code AS [商品],suggested_qty AS [建议],request_net AS [现场需求],
       approved_qty AS [批准],state AS [采购决定],purchase_no AS [单号]
FROM dbo.Stage4RestockTrace WHERE run_id=@run ORDER BY product_id;
SELECT feedback_id AS [反馈],purchase_id AS [采购 ID],CONVERT(int,counted_qty) AS [实点],
       received_qty AS [本次入库],status AS [结果],error_number AS [错误号],audit_id AS [流水]
FROM dbo.restock_feedback WHERE purchase_id=@po ORDER BY feedback_id;
SELECT a.audit_id AS [流水],a.business_type AS [业务],a.source_id AS [采购 ID],t.purchase_status AS [单据状态],
       a.before_on_hand AS [原实存],a.on_hand_delta AS [变动],a.after_on_hand AS [新实存],a.after_reserved AS [预留]
FROM dbo.InventoryAudit a JOIN dbo.Stage4RestockTrace t ON t.purchase_id=a.source_id AND t.product_id=a.product_id
WHERE a.business_type='RESTOCK' AND a.source_id=@po;

-- 只在第 17 周独立集成测试完成后查询。反馈按编号展示，身份列回滚后允许跳号。
SET NOCOUNT ON;
IF NOT EXISTS (SELECT 1 FROM dbo.restock_feedback WHERE error_number=54811)
    THROW 54831,N'当前库没有故障注入记录。',1;
SELECT f.feedback_id AS [反馈],f.run_id AS [原批],f.purchase_id AS [采购 ID],p.product_code AS [商品],
       f.status AS [结果],f.error_number AS [错误号],f.received_qty AS [入库],f.audit_id AS [流水]
FROM dbo.restock_feedback f JOIN dbo.Product p ON p.product_id=f.product_id
WHERE f.purchase_id IS NOT NULL ORDER BY f.feedback_id;
SELECT t.product_code AS [商品],t.purchase_id AS [采购 ID],t.approved_qty AS [批准],
       t.received_qty AS [实收],t.before_on_hand AS [原实存],t.after_on_hand AS [新实存],
       (SELECT COUNT(*) FROM dbo.InventoryAudit a WHERE a.business_type='RESTOCK' AND a.source_id=t.purchase_id) AS [流水条数],
       (SELECT COUNT(*) FROM dbo.restock_feedback f WHERE f.purchase_id=t.purchase_id AND f.status='SUCCESS') AS [成功次数]
FROM dbo.Stage4RestockTrace t WHERE t.purchase_id IS NOT NULL ORDER BY t.product_id;
SELECT COUNT(*) AS [故障注入次数],MAX(error_number) AS [错误号],SUM(received_qty) AS [失败时实收],
       COUNT(audit_id) AS [失败关联流水],IIF(OBJECT_ID('dbo.Stage4TestRejectSuccess','TR') IS NULL,N'已移除',N'仍存在') AS [测试触发器]
FROM dbo.restock_feedback WHERE error_number=54811;

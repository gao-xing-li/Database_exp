USE [AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance];
GO
SET NOCOUNT ON;
SELECT o.order_no, o.order_status, o.order_time, i.product_id,
       i.quantity, i.unit_price, i.paid_unit_price, i.quantity*i.paid_unit_price AS paid
FROM dbo.SalesOrder o JOIN dbo.SalesOrderItem i ON i.order_id=o.order_id
WHERE o.order_id IN (90013202,10000) ORDER BY o.order_time,i.product_id;
SELECT audit_id, business_type, source_id, employee_id, product_id,
       before_on_hand, after_on_hand, on_hand_delta
FROM dbo.InventoryAudit WHERE business_type='SALE' AND source_id IN (90013202,10000)
ORDER BY audit_id;
SELECT product_id,on_hand_qty FROM dbo.Inventory
WHERE product_id IN (90001301,90001302) ORDER BY product_id;
EXEC dbo.SalesStatistics '20261201','20261201';

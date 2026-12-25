-- 在历史副本中延续 PS002。截止时订3件，备1件，后取消1件，到货4件，余2件可售。
-- 用固定业务时间回放，以免实时过程把重放日期当作到货日。
SET XACT_ABORT ON;
IF LEFT(DB_NAME(),LEN(N'AnimeGoodsStoreDB_Week6_Stage4_'))<>N'AnimeGoodsStoreDB_Week6_Stage4_'
   OR NOT EXISTS (SELECT 1 FROM dbo.PresaleActivity WHERE presale_id=2 AND presale_status='OPEN')
   OR NOT EXISTS (SELECT 1 FROM dbo.SalesOrder WHERE order_id=150893 AND order_status='COMPLETED')
    THROW 54160,N'仅限已合成历史且尚未回放 PS002 的新副本。',1;
BEGIN TRANSACTION;
-- 截止前一秒和恰好截止的两张整单取消，两者都不再计入决策需求。
INSERT dbo.PresaleReservation(reservation_id,reservation_no,presale_id,member_id,quantity,
    reserved_at,deposit_paid,deposit_refunded,reservation_status,cancelled_at)
-- 与旧 R003、R004 同作期初历史，不能在有可售现货时走现行 WebReserve 新订。
SELECT id,CONCAT('W4-',id),presale_id,member_id,1,'2026-09-24T17:00:00',deposit_per_unit,
       IIF(offset_sec<0,deposit_per_unit,0),'CANCELLED',DATEADD(second,offset_sec,end_time)
FROM dbo.PresaleActivity CROSS JOIN (VALUES(5,4,-1),(6,5,0)) cases(id,member_id,offset_sec)
WHERE presale_id=2;
DECLARE @demand int=(SELECT SUM(quantity) FROM dbo.PresaleReservation
    WHERE presale_id=2 AND reservation_status='ACTIVE');
UPDATE dbo.PresaleActivity SET decision_demand_qty=@demand,extra_stock_qty=1,
    planned_purchase_qty=@demand+1,pickup_deadline='20261231',presale_status='PURCHASING'
    WHERE presale_id=2;
INSERT dbo.PurchaseOrder(purchase_id,purchase_no,supplier_id,purchase_type,presale_id,
                          created_by,order_time,expected_arrival,purchase_status)
VALUES(140002,'PRE-PS002',1,'PRESALE',2,3,'2026-10-06T09:00:00','2026-12-23T18:00:00','ORDERED');
INSERT dbo.PurchaseOrderItem(purchase_id,product_id,ordered_qty,unit_cost,received_qty)
VALUES(140002,1,@demand+1,40,0);
UPDATE dbo.PresaleReservation SET reservation_status='CANCELLED',cancelled_at='2026-10-07T14:10:00'
    WHERE reservation_id=3 AND presale_id=2;
DECLARE @held int=(SELECT SUM(quantity) FROM dbo.PresaleReservation
    WHERE presale_id=2 AND reservation_status='ACTIVE'),@actual int=@demand+1;
IF ISNULL(@held,0)<>2 OR ISNULL(@actual,0)<>4 THROW 54161,N'预订样例已变化。',1;
EXEC dbo.WebPresaleStock 1,@actual,@held,'PRESALE_RECEIVE',140002,2;
UPDATE dbo.Inventory SET updated_at='2026-12-23T23:59:59.9999999' WHERE product_id=1;
UPDATE dbo.PurchaseOrderItem SET received_qty=@actual WHERE purchase_id=140002;
UPDATE dbo.PurchaseOrder SET purchase_status='RECEIVED',received_by=2,received_time='2026-12-23T23:59:59.9999999'
    WHERE purchase_id=140002;
UPDATE dbo.PresaleActivity SET presale_status='ARRIVED' WHERE presale_id=2;
COMMIT;
GO

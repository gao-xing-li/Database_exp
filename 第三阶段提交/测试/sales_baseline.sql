-- 先运行 baseline.sql，仅重置 A 验收副本中的四笔指定订单。
SET XACT_ABORT ON;
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance' OR @@TRANCOUNT<>0
    THROW 53900,N'请选择独立 A 验收库并结束事务。',1;
BEGIN TRANSACTION;
DECLARE @orders TABLE(id int PRIMARY KEY, code varchar(20), member_id int NULL);
INSERT @orders VALUES (90013201,'W13-S-P',NULL),(90013202,'W13-S-PQ',1),
                      (90013203,'W13-S-RACE1',NULL),(90013204,'W13-S-RACE2',NULL);
IF EXISTS (SELECT 1 FROM dbo.SalesOrder o JOIN @orders a ON a.id=o.order_id WHERE o.order_no<>a.code)
    THROW 53900,N'样例订单编号已被占用。',1;
DELETE i FROM dbo.SalesOrderItem i JOIN @orders a ON a.id=i.order_id;
DELETE o FROM dbo.SalesOrder o JOIN @orders a ON a.id=o.order_id;
INSERT dbo.SalesOrder(order_id,order_no,order_type,member_id,cashier_id)
SELECT id,code,'SPOT',member_id,1 FROM @orders;
INSERT dbo.SalesOrderItem(order_id,product_id,quantity,unit_price) VALUES
 (90013201,90001301,2,12.50),(90013202,90001301,2,12.50),(90013202,90001302,1,20.00),
 (90013203,90001301,6,12.50),(90013204,90001301,6,12.50);
COMMIT;

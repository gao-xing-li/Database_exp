-- 每次先运行两份 baseline；下列断言仅在 A 副本执行。
SET NOCOUNT ON;
IF DB_NAME()<>N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance' OR @@TRANCOUNT<>0 THROW 53900,N'请选择独立 A 验收库的新会话。',1;
IF NOT EXISTS (SELECT 1 FROM dbo.SaleQuote(1,12.50) WHERE paid_rate=.95 AND paid_unit_price=11.88 AND unit_discount=.62)
 OR NOT EXISTS (SELECT 1 FROM dbo.SaleQuote(0,12.50) WHERE paid_unit_price=12.50)
 OR EXISTS (SELECT 1 FROM dbo.SaleQuote(2,1)) OR EXISTS (SELECT 1 FROM dbo.SaleQuote(NULL,1))
 OR EXISTS (SELECT 1 FROM dbo.SaleQuote(1,-1)) THROW 53920,N'折扣断言失败。',1;
BEGIN TRY
 EXEC dbo.SalesStatistics '20261130','20261101'; THROW 53920,N'倒置日期未拒绝。',1;
END TRY BEGIN CATCH IF ERROR_NUMBER()<>53210 THROW; END CATCH;
BEGIN TRY
 EXEC dbo.SalesStatistics NULL,'20261101'; THROW 53920,N'空日期未拒绝。',1;
END TRY BEGIN CATCH IF ERROR_NUMBER()<>53210 THROW; END CATCH;
EXEC dbo.SalesStatistics '18000101','18000101';
BEGIN TRY
 EXEC dbo.CompleteSpotOrder -1,1; THROW 53920,N'未知订单未拒绝。',1;
END TRY BEGIN CATCH IF ERROR_NUMBER()<>53201 THROW; END CATCH;
BEGIN TRY
 EXEC dbo.CompleteSpotOrder 90013201,2; THROW 53920,N'库存员工可以结账。',1;
END TRY BEGIN CATCH IF ERROR_NUMBER()<>53203 THROW; END CATCH;
BEGIN TRANSACTION;
DELETE dbo.SalesOrderItem WHERE order_id=90013201;
BEGIN TRY
 EXEC dbo.CompleteSpotOrder 90013201,1; THROW 53920,N'空单未拒绝。',1;
END TRY BEGIN CATCH
 DECLARE @empty_err int=ERROR_NUMBER();
 IF XACT_STATE()<>0 ROLLBACK;
 IF @empty_err<>53205 THROW;
END CATCH;
-- 同一条 UPDATE 内两单分别要 6 件，共需 12 件，P 只有 10 件。
BEGIN TRANSACTION;
UPDATE dbo.SalesOrderItem SET paid_rate=1,paid_unit_price=unit_price WHERE order_id IN (90013203,90013204);
BEGIN TRY
 UPDATE dbo.SalesOrder SET order_status='COMPLETED',order_time=SYSDATETIME() WHERE order_id IN (90013203,90013204);
 THROW 53920,N'多行库存检查未拒绝。',1;
END TRY BEGIN CATCH
 DECLARE @bulk_err int=ERROR_NUMBER();
 IF XACT_STATE()<>0 ROLLBACK;
 IF @bulk_err<>53206 THROW;
END CATCH;
-- 在 Q 真正扣减后制造异常；断言 P 的扣库和流水已在同一未提交事务中出现。
BEGIN TRANSACTION;
EXEC(N'CREATE TRIGGER dbo.AAcceptanceFailSecondItem ON dbo.Inventory AFTER UPDATE AS
BEGIN
 IF EXISTS(SELECT 1 FROM inserted WHERE product_id=90001302)
 AND EXISTS(SELECT 1 FROM dbo.Inventory WHERE product_id=90001301 AND on_hand_qty=8)
 AND EXISTS(SELECT 1 FROM dbo.InventoryAudit WHERE business_type=''SALE'' AND source_id=90013202 AND product_id=90001301)
 THROW 53921,N''已观察到 P 扣减，测试第二项出错。'',1;
END');
BEGIN TRY
 EXEC dbo.CompleteSpotOrder 90013202,1; THROW 53920,N'预定的中途失败未发生。',1;
END TRY BEGIN CATCH
 DECLARE @injected int=ERROR_NUMBER();
 IF XACT_STATE()<>0 ROLLBACK;
 IF @injected<>53921 THROW;
END CATCH;
IF EXISTS(SELECT 1 FROM dbo.InventoryAudit WHERE source_id=90013202 AND business_type='SALE')
 OR EXISTS(SELECT 1 FROM dbo.SalesOrderItem WHERE order_id=90013202 AND paid_unit_price IS NOT NULL)
 OR NOT EXISTS(SELECT 1 FROM dbo.SalesOrder WHERE order_id=90013202 AND order_status='CREATED' AND order_time IS NULL)
 OR NOT EXISTS(SELECT 1 FROM dbo.Inventory WHERE product_id=90001301 AND on_hand_qty=10)
 OR NOT EXISTS(SELECT 1 FROM dbo.Inventory WHERE product_id=90001302 AND on_hand_qty=8)
 OR SESSION_CONTEXT(N'inventory_audit') IS NOT NULL THROW 53920,N'失败回滚不完整。',1;
-- 旧经营视图包含历史成交和预售，只比较本单带来的增量。
DECLARE @before_member decimal(38,2), @before_p decimal(38,2), @before_q decimal(38,2);
SELECT @before_member=total_consumption FROM dbo.vw_MemberConsumptionSummary WHERE member_id=1;
SELECT @before_p=total_sales_amount FROM dbo.vw_ProductSalesSummary WHERE product_id=90001301;
SELECT @before_q=total_sales_amount FROM dbo.vw_ProductSalesSummary WHERE product_id=90001302;
EXECUTE AS USER='course_stage3a_clerk';
BEGIN TRY
 IF HAS_PERMS_BY_NAME('dbo.SalesOrder','OBJECT','UPDATE','order_status','COLUMN')<>0
    OR HAS_PERMS_BY_NAME('dbo.SalesOrder','OBJECT','UPDATE','member_id','COLUMN')<>1
    THROW 53920,N'店员订单权限与草稿编辑边界不符。',1;
 EXEC dbo.CompleteSpotOrder 90013202,1;
 REVERT;
END TRY BEGIN CATCH REVERT; THROW; END CATCH;
EXECUTE AS USER='course_stage3a_customer';
BEGIN TRY
 IF HAS_PERMS_BY_NAME('dbo.CompleteSpotOrder','OBJECT','EXECUTE')=1
    OR EXISTS(SELECT 1 FROM dbo.WebSaleLinePrice WHERE order_id=90013202)
    THROW 53920,N'顾客权限或成交视图隔离失败。',1;
 REVERT;
END TRY BEGIN CATCH REVERT; THROW; END CATCH;
BEGIN TRY
 EXEC dbo.CompleteSpotOrder 90013202,1; THROW 53920,N'允许重复结账。',1;
END TRY BEGIN CATCH IF ERROR_NUMBER()<>53202 THROW; END CATCH;
IF (SELECT SUM(quantity*paid_unit_price) FROM dbo.SalesOrderItem WHERE order_id=90013202)<>42.76
 OR (SELECT COUNT(*) FROM dbo.InventoryAudit WHERE source_id=90013202 AND business_type='SALE' AND employee_id=1)<>2
 OR NOT EXISTS(SELECT 1 FROM dbo.Inventory WHERE product_id=90001301 AND on_hand_qty=8)
 OR NOT EXISTS(SELECT 1 FROM dbo.Inventory WHERE product_id=90001302 AND on_hand_qty=7)
 THROW 53920,N'成交价、库存或流水不符。',1;
IF NOT EXISTS(SELECT 1 FROM dbo.vw_OrderDetail WHERE order_id=90013202 AND product_id=90001301
              AND unit_price=11.88 AND item_amount=23.76)
 OR NOT EXISTS(SELECT 1 FROM dbo.vw_OrderDetail WHERE order_id=90013202 AND product_id=90001302
               AND unit_price=19.00 AND item_amount=19.00)
 OR NOT EXISTS(SELECT 1 FROM dbo.vw_MemberConsumptionSummary WHERE member_id=1 AND total_consumption-@before_member=42.76)
 OR NOT EXISTS(SELECT 1 FROM dbo.vw_ProductSalesSummary WHERE product_id=90001301 AND total_sales_amount-@before_p=23.76)
 OR NOT EXISTS(SELECT 1 FROM dbo.vw_ProductSalesSummary WHERE product_id=90001302 AND total_sales_amount-@before_q=19.00)
 THROW 53920,N'经营视图的销售或消费金额与订单成交额不一致。',1;
SELECT 'PASS' AS legacy_view_check, order_id, product_id, unit_price, item_amount
FROM dbo.vw_OrderDetail WHERE order_id=90013202 ORDER BY product_id;
DECLARE @today date=CONVERT(date,SYSDATETIME());
IF NOT EXISTS(SELECT 1 FROM dbo.ProductSales(@today,@today) WHERE product_id=90001301 AND sale_qty=2 AND sale_amount=23.76 AND order_count=1)
 OR NOT EXISTS(SELECT 1 FROM dbo.ProductSales(@today,@today) WHERE product_id=90001302 AND sale_qty=1 AND sale_amount=19 AND order_count=1)
 THROW 53920,N'商品汇总与手算不符。',1;
EXEC dbo.SalesStatistics @today,@today;
UPDATE dbo.Inventory SET on_hand_qty=5,reserved_qty=3 WHERE product_id=90001301;
UPDATE dbo.SalesOrderItem SET quantity=3 WHERE order_id=90013201;
BEGIN TRY
 EXEC dbo.CompleteSpotOrder 90013201,1; THROW 53920,N'越过预留量结账。',1;
END TRY BEGIN CATCH IF ERROR_NUMBER()<>53206 THROW; END CATCH;
UPDATE dbo.SalesOrderItem SET quantity=2 WHERE order_id=90013201;
EXEC dbo.CompleteSpotOrder 90013201,1;
IF NOT EXISTS(SELECT 1 FROM dbo.Inventory WHERE product_id=90001301 AND on_hand_qty=3 AND reserved_qty=3)
 THROW 53920,N'预留边界错误。',1;
SELECT 'PASS' AS sales_checks,42.76 AS member_order_paid,@@TRANCOUNT AS open_transactions;

CREATE OR ALTER PROCEDURE dbo.CompleteSpotOrder @order_id int, @employee_id int
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    SET IMPLICIT_TRANSACTIONS OFF;
    DECLARE @own bit=IIF(@@TRANCOUNT=0,1,0), @status varchar(20), @kind varchar(20), @member int;
    DECLARE @pid int, @qty int;
    DECLARE @items TABLE(product_id int PRIMARY KEY, quantity int NOT NULL);
    IF @own=1 BEGIN TRANSACTION;
    ELSE SAVE TRANSACTION CompleteSpot;
    BEGIN TRY
        SELECT @status=order_status,@kind=order_type,@member=member_id
        FROM dbo.SalesOrder WITH (UPDLOCK,HOLDLOCK) WHERE order_id=@order_id;
        IF @status IS NULL THROW 53201,N'订单不存在。',1;
        IF @kind<>'SPOT' OR @status<>'CREATED' THROW 53202,N'仅现货草稿可以结账。',1;
        IF NOT EXISTS (SELECT 1 FROM dbo.Employee e JOIN dbo.BusinessRole r ON r.role_id=e.role_id
            WHERE e.employee_id=@employee_id AND e.employee_status='ACTIVE'
              AND r.role_name IN (N'销售/收银店员',N'店长/管理员'))
            THROW 53203,N'结账员工无效。',1;
        IF @member IS NOT NULL AND NOT EXISTS
            (SELECT 1 FROM dbo.Member WITH (HOLDLOCK) WHERE member_id=@member AND member_status='ACTIVE')
            THROW 53204,N'会员已停用。',1;
        INSERT @items SELECT product_id,quantity FROM dbo.SalesOrderItem WITH (UPDLOCK,HOLDLOCK) WHERE order_id=@order_id;
        IF @@ROWCOUNT=0 THROW 53205,N'订单缺少明细。',1;

        DECLARE products CURSOR LOCAL STATIC READ_ONLY FOR SELECT product_id,quantity FROM @items ORDER BY product_id;
        OPEN products;
        FETCH NEXT FROM products INTO @pid,@qty;
        WHILE @@FETCH_STATUS=0
        BEGIN
            EXEC dbo.LockInventoryRow @pid;
            FETCH NEXT FROM products INTO @pid,@qty;
        END;
        CLOSE products;

        UPDATE i SET paid_unit_price=q.paid_unit_price,paid_rate=q.paid_rate
        FROM dbo.SalesOrderItem i CROSS APPLY dbo.SaleQuote(IIF(@member IS NULL,0,1),i.unit_price) q
        WHERE i.order_id=@order_id;
        EXEC dbo.SetInventoryAuditContext 'SALE',@employee_id,@order_id;
        -- 订单触发器此刻检查扣减前的可售库存。任一步失败都会撤销成交快照。
        UPDATE dbo.SalesOrder SET order_status='COMPLETED',order_time=SYSDATETIME() WHERE order_id=@order_id;
        OPEN products;
        FETCH NEXT FROM products INTO @pid,@qty;
        WHILE @@FETCH_STATUS=0
        BEGIN
            UPDATE dbo.Inventory SET on_hand_qty=on_hand_qty-@qty,updated_at=SYSDATETIME()
            WHERE product_id=@pid AND on_hand_qty-reserved_qty>=@qty;
            IF @@ROWCOUNT<>1 THROW 53206,N'可售库存不足。',1;
            FETCH NEXT FROM products INTO @pid,@qty;
        END;
        CLOSE products;
        DEALLOCATE products;
        EXEC dbo.SetInventoryAuditContext;
        IF @own=1 COMMIT;
        SELECT @order_id AS order_id;
    END TRY
    BEGIN CATCH
        IF @own=1 AND XACT_STATE()<>0 ROLLBACK;
        ELSE IF @own=0 AND XACT_STATE()=1 ROLLBACK TRANSACTION CompleteSpot;
        EXEC dbo.SetInventoryAuditContext;
        THROW;
    END CATCH
END;
GO
CREATE OR ALTER PROCEDURE dbo.CancelSpotDraft @order_id int
AS
BEGIN
    SET NOCOUNT ON;
    UPDATE dbo.SalesOrder SET order_status='CANCELLED'
    WHERE order_id=@order_id AND order_type='SPOT' AND order_status='CREATED';
    IF @@ROWCOUNT<>1 THROW 53202,N'仅现货草稿可以取消。',1;
END;
GO
GRANT EXECUTE ON dbo.CompleteSpotOrder TO web_manager,web_clerk;
GRANT EXECUTE ON dbo.CancelSpotDraft TO web_manager,web_clerk;
REVOKE UPDATE ON dbo.SalesOrder FROM web_manager,web_clerk;
GRANT UPDATE (member_id) ON dbo.SalesOrder TO web_manager,web_clerk;
REVOKE UPDATE (on_hand_qty,updated_at) ON dbo.Inventory FROM web_clerk;
GO

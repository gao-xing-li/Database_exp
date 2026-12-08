/* 第六周迁移和 Web 身份结构之上的增量，可在已有样例库重复安装。 */
IF OBJECT_ID(N'dbo.WebUser',N'U') IS NULL OR OBJECT_ID(N'dbo.WebOrderSeq',N'SO') IS NULL
    THROW 53300,N'请先安装 Web 角色和订单序列。',1;
-- 实际量和预留量各自保持非负。盘亏可以使实际量暂时低于预留量。
IF EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id=OBJECT_ID(N'dbo.Inventory')
           AND name=N'CK_Inventory_ReservedNotExceedOnHand')
    ALTER TABLE dbo.Inventory DROP CONSTRAINT CK_Inventory_ReservedNotExceedOnHand;
IF COL_LENGTH('dbo.PresaleReservation','request_key') IS NULL
    ALTER TABLE dbo.PresaleReservation ADD request_key uniqueidentifier NULL;
GO
IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('dbo.PresaleReservation') AND name='UX_Reservation_Request')
    CREATE UNIQUE INDEX UX_Reservation_Request ON dbo.PresaleReservation(member_id,request_key) WHERE request_key IS NOT NULL;
GO
CREATE OR ALTER VIEW dbo.vw_InventoryStatus AS
SELECT p.product_id,p.product_code,p.product_name,i.on_hand_qty,i.reserved_qty,
       CASE WHEN i.on_hand_qty<i.reserved_qty THEN 0 ELSE i.on_hand_qty-i.reserved_qty END AS available_qty,
       i.reorder_point,
       CASE WHEN i.on_hand_qty<i.reserved_qty THEN 'RESERVATION_SHORTAGE'
            WHEN i.on_hand_qty=i.reserved_qty THEN 'OUT_OF_STOCK'
            WHEN i.on_hand_qty-i.reserved_qty<=i.reorder_point THEN 'LOW_STOCK'
            ELSE 'NORMAL' END AS stock_status,
       i.updated_at
FROM dbo.Product p JOIN dbo.Inventory i ON i.product_id=p.product_id;
GO
CREATE OR ALTER PROCEDURE dbo.WebCheckPresaleEmployee @employee int,@role nvarchar(50)
AS
BEGIN
    SET NOCOUNT ON;
    IF NOT EXISTS(SELECT 1 FROM dbo.Employee e JOIN dbo.BusinessRole r ON r.role_id=e.role_id
        WHERE e.employee_id=@employee AND e.employee_status='ACTIVE' AND (r.role_name=@role
            OR (@role=N'销售/收银店员' AND r.role_name=N'店长/管理员')))
        THROW 53313,N'员工角色无效或已停用。',1;
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebCheckPresaleProduct @product int
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @status varchar(20),@available int;
    SELECT @status=product_status FROM dbo.Product WITH(HOLDLOCK) WHERE product_id=@product;
    IF @status IS NULL OR @status NOT IN ('PENDING','ON_SALE')
        THROW 53302,N'请选择可开展活动的商品。',1;
    SELECT @available=on_hand_qty-reserved_qty FROM dbo.Inventory WITH(HOLDLOCK) WHERE product_id=@product;
    IF @available<0
        THROW 53316,N'商品正在等待补货。',1;
    IF @status='ON_SALE' AND @available>0
        THROW 53315,N'该商品已有可售现货，请直接到店购买。',1;
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebCreatePresale
    @code varchar(20), @product int, @start datetime2, @end datetime2, @deadline datetime2,
    @price decimal(10,2), @deposit decimal(10,2), @employee int
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    BEGIN TRANSACTION;
    EXEC dbo.WebCheckPresaleEmployee @employee,N'店长/管理员';
    IF @end<=SYSDATETIME() OR @start>=@end OR @deadline<=@end OR @price<=0 OR @deposit NOT BETWEEN 0 AND @price
        THROW 53301,N'核对活动时间、预售价和每件订金。',1;
    EXEC dbo.WebCheckPresaleProduct @product;
    DECLARE @id int;
    SELECT @id=ISNULL(MAX(presale_id),0)+1 FROM dbo.PresaleActivity WITH(UPDLOCK,HOLDLOCK);
    INSERT dbo.PresaleActivity(presale_id,presale_code,product_id,start_time,end_time,pickup_deadline,
        presale_unit_price,deposit_per_unit,created_by,presale_status)
    VALUES(@id,@code,@product,@start,@end,@deadline,@price,@deposit,@employee,IIF(@start>SYSDATETIME(),'PLANNED','OPEN'));
    COMMIT;
    SELECT @id AS presale_id;
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebReserve @activity int,@qty int,@request uniqueidentifier
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @member int=TRY_CONVERT(int,SESSION_CONTEXT(N'member_id')), @id int, @product int, @unit decimal(10,2),
        @status varchar(20), @start datetime2, @end datetime2, @paid decimal(10,2);
    BEGIN TRANSACTION;
    SELECT @product=product_id,@status=presale_status,@start=start_time,@end=end_time,@unit=deposit_per_unit
    FROM dbo.PresaleActivity WITH(UPDLOCK,HOLDLOCK) WHERE presale_id=@activity;
    IF NOT EXISTS(SELECT 1 FROM dbo.Member WHERE member_id=@member AND member_status='ACTIVE')
        THROW 53303,N'请使用有效会员身份预订。',1;
    SELECT @id=reservation_id FROM dbo.PresaleReservation WITH(UPDLOCK,HOLDLOCK)
    WHERE member_id=@member AND request_key=@request;
    IF @id IS NULL
    BEGIN
        IF @status IS NULL OR @status NOT IN ('PLANNED','OPEN') OR SYSDATETIME()<@start OR SYSDATETIME()>=@end
            THROW 53304,N'当前不在预订时间内。',1;
        EXEC dbo.WebCheckPresaleProduct @product;
        SET @paid=TRY_CONVERT(decimal(10,2),@unit*@qty);
        IF @qty IS NULL OR @qty<=0 OR @paid IS NULL OR @request IS NULL
            THROW 53305,N'请核对数量与订金金额。',1;
        SELECT @id=ISNULL(MAX(reservation_id),0)+1 FROM dbo.PresaleReservation WITH(UPDLOCK,HOLDLOCK);
        INSERT dbo.PresaleReservation(reservation_id,reservation_no,presale_id,member_id,quantity,deposit_paid,request_key)
        VALUES(@id,CONCAT('WR',@id),@activity,@member,@qty,@paid,@request);
    END
    ELSE IF NOT EXISTS(SELECT 1 FROM dbo.PresaleReservation WHERE reservation_id=@id AND presale_id=@activity AND quantity=@qty)
        THROW 53305,N'重复请求的预订信息不一致。',1;
    COMMIT;
    SELECT reservation_id,deposit_paid FROM dbo.PresaleReservation WHERE reservation_id=@id;
END;
GO
/* 三类库存变动共用一个入口。第三阶段触发器据此关联采购单、预订单或销售单。 */
CREATE OR ALTER PROCEDURE dbo.WebPresaleStock
    @product int,@on_hand int,@reserved int,@kind varchar(16),@source int,@employee int
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @context nvarchar(2000)=(SELECT @kind AS business_type,@source AS source_id,@employee AS employee_id
        FOR JSON PATH,WITHOUT_ARRAY_WRAPPER);
    EXEC sys.sp_set_session_context @key=N'inventory_audit',@value=@context;
    IF NOT EXISTS(SELECT 1 FROM dbo.Inventory WITH(UPDLOCK,HOLDLOCK) WHERE product_id=@product)
        INSERT dbo.Inventory(product_id) VALUES(@product);
    UPDATE dbo.Inventory SET on_hand_qty=CONVERT(bigint,on_hand_qty)+@on_hand,
        reserved_qty=CONVERT(bigint,reserved_qty)+@reserved,updated_at=SYSDATETIME()
    WHERE product_id=@product AND CONVERT(bigint,on_hand_qty)+@on_hand BETWEEN 0 AND 2147483647
      AND CONVERT(bigint,reserved_qty)+@reserved BETWEEN 0 AND 2147483647
      -- 取消或到期可释放预留，提货仍要有本单所需的实际库存。新增缺口时要求库存足够。
      AND (@on_hand>=@reserved OR CONVERT(bigint,on_hand_qty)+@on_hand>=CONVERT(bigint,reserved_qty)+@reserved);
    IF @@ROWCOUNT<>1 THROW 53306,N'库存不能覆盖本次预留或提货。',1;
    EXEC sys.sp_set_session_context @key=N'inventory_audit',@value=NULL;
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebPurchasePresale
    @activity int,@supplier int,@extra int,@cost decimal(10,2),@employee int,@from_stock int=0,@deadline datetime2=NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @product int,@demand int,@qty int,@purchase int,@end datetime2,@status varchar(20);
    BEGIN TRANSACTION;
    EXEC dbo.WebCheckPresaleEmployee @employee,N'店长/管理员';
    SELECT @product=product_id,@end=end_time,@status=presale_status
    FROM dbo.PresaleActivity WITH(UPDLOCK,HOLDLOCK) WHERE presale_id=@activity;
    IF @product IS NULL OR @end>SYSDATETIME() OR @status NOT IN ('OPEN','CLOSED','PLANNED')
        THROW 53307,N'仅已截止且尚未采购的活动可作采购决策。',1;
    IF @extra<0 OR @cost<=0 OR NOT EXISTS(SELECT 1 FROM dbo.Supplier WHERE supplier_id=@supplier AND supplier_status='ACTIVE')
        THROW 53308,N'请核对供应商、额外备货量和采购单价。',1;
    SELECT @demand=ISNULL(SUM(quantity),0) FROM dbo.PresaleReservation WHERE presale_id=@activity AND reservation_status='ACTIVE';
    IF @from_stock IS NULL OR @from_stock<>0
        THROW 53314,N'预订按有效需求统一采购。',1;
    SET @qty=@demand+@extra;
    IF @qty>0
    BEGIN
        SELECT @purchase=ISNULL(MAX(purchase_id),0)+1 FROM dbo.PurchaseOrder WITH(UPDLOCK,HOLDLOCK);
        INSERT dbo.PurchaseOrder(purchase_id,purchase_no,supplier_id,purchase_type,presale_id,created_by,purchase_status)
        VALUES(@purchase,CONCAT('WP',@purchase),@supplier,'PRESALE',@activity,@employee,'ORDERED');
        INSERT dbo.PurchaseOrderItem(purchase_id,product_id,ordered_qty,unit_cost) VALUES(@purchase,@product,@qty,@cost);
    END;
    UPDATE dbo.PresaleActivity SET decision_demand_qty=@demand,extra_stock_qty=@extra,planned_purchase_qty=@qty,
        presale_status=CASE WHEN @qty>0 THEN 'PURCHASING' ELSE 'FINISHED' END WHERE presale_id=@activity;
    COMMIT;
    SELECT @purchase AS purchase_id,@qty AS ordered_qty,@demand AS decision_demand_qty;
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebReceivePresale @activity int,@actual int,@deadline datetime2,@employee int
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @product int,@purchase int,@ordered int,@held int,@promised datetime2;
    BEGIN TRANSACTION;
    EXEC dbo.WebCheckPresaleEmployee @employee,N'库存管理员';
    SELECT @product=product_id,@promised=pickup_deadline FROM dbo.PresaleActivity WITH(UPDLOCK,HOLDLOCK)
    WHERE presale_id=@activity AND presale_status='PURCHASING';
    SELECT @purchase=o.purchase_id,@ordered=i.ordered_qty FROM dbo.PurchaseOrder o
    JOIN dbo.PurchaseOrderItem i ON i.purchase_id=o.purchase_id AND i.product_id=@product
    WHERE o.presale_id=@activity AND o.purchase_type='PRESALE' AND o.purchase_status='ORDERED' AND i.received_qty=0;
    IF @purchase IS NULL OR @actual<>@ordered OR @actual<=0 THROW 53309,N'请核对待验收采购单并整批实收。',1;
    IF @deadline IS NULL OR @deadline<=SYSDATETIME() OR @deadline<@promised THROW 53310,N'请填写到货后有效的最晚提货时间。',1;
    SELECT @held=ISNULL(SUM(quantity),0) FROM dbo.PresaleReservation WHERE presale_id=@activity AND reservation_status='ACTIVE';
    EXEC dbo.WebPresaleStock @product,@actual,@held,'PRESALE_RECEIVE',@purchase,@employee;
    UPDATE dbo.PurchaseOrderItem SET received_qty=@actual WHERE purchase_id=@purchase AND product_id=@product;
    UPDATE dbo.PurchaseOrder SET purchase_status='RECEIVED',received_by=@employee,received_time=SYSDATETIME() WHERE purchase_id=@purchase;
    UPDATE dbo.PresaleActivity SET pickup_deadline=@deadline,presale_status=IIF(@held>0,'ARRIVED','FINISHED') WHERE presale_id=@activity;
    COMMIT;
    SELECT @actual AS received_qty,@held AS reserved_qty,IIF(@actual>@held,@actual-@held,0) AS new_spot_qty,
           IIF(@held>@actual,@held-@actual,0) AS used_spot_qty;
END;
GO
/* 登记、取消、采购、到货、逾期和提货都先锁同一活动，再读取当前状态。 */
CREATE OR ALTER PROCEDURE dbo.WebResolveReservation
    @reservation int,@action varchar(10),@employee int=NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @activity int,@product int,@member int,@qty int,@deposit decimal(10,2),@refund decimal(10,2)=0,
        @price decimal(10,2),@end datetime2,@deadline datetime2,@status varchar(20),@order int,
        @return_result bit=IIF(@action='expire',0,1),@now datetime2,@delta int,@total decimal(22,2);
    BEGIN TRANSACTION;
    SELECT @activity=presale_id FROM dbo.PresaleReservation WHERE reservation_id=@reservation;
    SELECT @product=product_id,@price=presale_unit_price,@end=end_time,@deadline=pickup_deadline,@status=presale_status
    FROM dbo.PresaleActivity WITH(UPDLOCK,HOLDLOCK) WHERE presale_id=@activity;
    SELECT @member=member_id,@qty=quantity,@deposit=deposit_paid FROM dbo.PresaleReservation WITH(UPDLOCK,HOLDLOCK)
    WHERE reservation_id=@reservation AND reservation_status='ACTIVE';
    SET @now=SYSDATETIME();
    IF @action='expire' AND (@member IS NULL OR @status<>'ARRIVED' OR @deadline IS NULL OR @now<=@deadline)
    BEGIN
        COMMIT;
        RETURN;
    END;
    IF @member IS NULL THROW 53311,N'预订不存在或已处理。',1;
    SET @delta=-@qty;
    SET @total=@qty*@price;
    IF @action='pickup'
    BEGIN
        IF @status<>'ARRIVED' OR @deadline IS NULL OR @now>@deadline
            THROW 53312,N'仅能在到货后、提货期限内结清整笔预订。',1;
        EXEC dbo.WebCheckPresaleEmployee @employee,N'销售/收银店员';
        IF EXISTS(SELECT 1 FROM dbo.Inventory WITH(UPDLOCK,HOLDLOCK)
                  WHERE product_id=@product AND on_hand_qty<reserved_qty)
            THROW 53316,N'商品正在等待补货。',1;
        SET @order=NEXT VALUE FOR dbo.WebOrderSeq;
        INSERT dbo.SalesOrder(order_id,order_no,order_type,member_id,cashier_id,reservation_id,order_time,order_status)
        VALUES(@order,CONCAT('PICK',@order),'PRESALE',@member,@employee,@reservation,@now,'COMPLETED');
        INSERT dbo.SalesOrderItem(order_id,product_id,quantity,unit_price) VALUES(@order,@product,@qty,@price);
        EXEC dbo.WebPresaleStock @product,@delta,@delta,'PRESALE_PICKUP',@order,@employee;
        UPDATE dbo.PresaleReservation SET reservation_status='PICKED_UP' WHERE reservation_id=@reservation;
    END
    ELSE
    BEGIN
        IF @action='cancel' AND (@member<>TRY_CONVERT(int,SESSION_CONTEXT(N'member_id')) OR SESSION_CONTEXT(N'member_id') IS NULL)
            THROW 53311,N'预订不存在或已处理。',1;
        IF @action NOT IN ('expire','cancel') THROW 53311,N'预订操作无效。',1;
        IF @status='ARRIVED'
        BEGIN
            EXEC dbo.WebPresaleStock @product,0,@delta,'PRESALE_RELEASE',@reservation,NULL;
            IF @deadline<@now SET @action='expire';
        END;
        IF @action='cancel' AND @now<@end SET @refund=@deposit;
        UPDATE dbo.PresaleReservation SET reservation_status=IIF(@action='expire','EXPIRED','CANCELLED'),
            cancelled_at=IIF(@action='cancel',@now,NULL),deposit_refunded=@refund WHERE reservation_id=@reservation;
    END;
    IF @status='ARRIVED' AND NOT EXISTS(SELECT 1 FROM dbo.PresaleReservation WHERE presale_id=@activity AND reservation_status='ACTIVE')
        UPDATE dbo.PresaleActivity SET presale_status='FINISHED' WHERE presale_id=@activity;
    COMMIT;
    IF @return_result=1
        SELECT @order AS order_id,@deposit AS deposit_paid,@refund AS deposit_refunded,@total AS order_amount,
            IIF(@action='pickup',@total-@deposit,0) AS balance_collected;
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebCancelPresale @reservation int AS
BEGIN
    SET NOCOUNT ON;
    EXEC dbo.WebResolveReservation @reservation,'cancel';
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebPickupPresale @reservation int,@employee int AS
BEGIN
    SET NOCOUNT ON;
    EXEC dbo.WebResolveReservation @reservation,'pickup',@employee;
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebExpirePresales AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @now datetime2=SYSDATETIME(),@id int;
    UPDATE dbo.PresaleActivity SET presale_status='CLOSED' WHERE presale_status IN ('PLANNED','OPEN') AND end_time<=@now;
    UPDATE dbo.PresaleActivity SET presale_status='OPEN' WHERE presale_status='PLANNED' AND start_time<=@now AND end_time>@now;
    DECLARE overdue CURSOR LOCAL FAST_FORWARD FOR
        SELECT r.reservation_id FROM dbo.PresaleReservation r JOIN dbo.PresaleActivity a ON a.presale_id=r.presale_id
        WHERE r.reservation_status='ACTIVE' AND a.presale_status='ARRIVED' AND a.pickup_deadline<SYSDATETIME()
        ORDER BY a.presale_id,r.reservation_id;
    OPEN overdue;
    FETCH NEXT FROM overdue INTO @id;
    WHILE @@FETCH_STATUS=0
    BEGIN
        EXEC dbo.WebResolveReservation @id,'expire';
        FETCH NEXT FROM overdue INTO @id;
    END;
    CLOSE overdue;
    DEALLOCATE overdue;
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebPresaleDesk AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @customer bit=IIF(IS_MEMBER('web_customer')=1,1,0),@now datetime2=SYSDATETIME();
    SELECT a.presale_id,a.presale_code,p.product_code,p.product_name,a.presale_unit_price,a.deposit_per_unit,a.start_time,a.end_time,a.pickup_deadline,
        CASE WHEN a.presale_status='ARRIVED' AND i.on_hand_qty<i.reserved_qty THEN 'AWAITING_RESTOCK'
             WHEN a.presale_status IN ('OPEN','PLANNED') AND @now>=a.end_time THEN 'CLOSED'
             WHEN a.presale_status='OPEN' AND @now<a.start_time THEN 'PLANNED' ELSE a.presale_status END AS status,
        CAST(CASE WHEN i.on_hand_qty<i.reserved_qty THEN 0
             WHEN p.product_status='PENDING' OR (p.product_status='ON_SALE'
             AND COALESCE(i.on_hand_qty-i.reserved_qty,0)=0) THEN 1 ELSE 0 END AS bit) AS can_reserve,
        CASE WHEN @customer=0 THEN d.qty END AS demand_qty,CASE WHEN @customer=0 THEN a.decision_demand_qty END AS decision_qty,
        CASE WHEN @customer=0 THEN a.planned_purchase_qty END AS ordered_qty,
        CASE WHEN @customer=0 THEN line.received_qty END AS received_qty,
        CASE WHEN @customer=0 THEN i.on_hand_qty END AS on_hand_qty,
        CASE WHEN @customer=0 THEN i.reserved_qty END AS stock_reserved_qty,
        CASE WHEN @customer=0 AND i.on_hand_qty<i.reserved_qty THEN 0
             WHEN @customer=0 THEN i.on_hand_qty-i.reserved_qty END AS available_qty
    FROM dbo.PresaleActivity a JOIN dbo.Product p ON p.product_id=a.product_id LEFT JOIN dbo.Inventory i ON i.product_id=p.product_id
    LEFT JOIN dbo.PurchaseOrder po ON po.presale_id=a.presale_id AND po.purchase_status='RECEIVED'
    LEFT JOIN dbo.PurchaseOrderItem line ON line.purchase_id=po.purchase_id AND line.product_id=a.product_id
    OUTER APPLY(SELECT COALESCE(SUM(CONVERT(bigint,r.quantity)),0) qty FROM dbo.PresaleReservation r
        WHERE r.presale_id=a.presale_id AND r.reservation_status='ACTIVE') d ORDER BY a.presale_id DESC;
    SELECT r.reservation_id,r.reservation_no,r.presale_id,r.member_id,r.quantity,r.reservation_status,r.deposit_paid,
        r.deposit_refunded,a.presale_unit_price*r.quantity-r.deposit_paid AS balance,o.order_id,o.order_no,p.product_name
    FROM dbo.PresaleReservation r JOIN dbo.PresaleActivity a ON a.presale_id=r.presale_id
    JOIN dbo.Product p ON p.product_id=a.product_id LEFT JOIN dbo.SalesOrder o ON o.reservation_id=r.reservation_id
    WHERE (@customer=0 AND IS_MEMBER('web_inventory')<>1) OR (@customer=1 AND r.member_id=TRY_CONVERT(int,SESSION_CONTEXT(N'member_id')))
    ORDER BY r.reservation_id DESC;
    SELECT supplier_id,supplier_name FROM dbo.Supplier WHERE IS_MEMBER('web_manager')=1 AND supplier_status='ACTIVE' ORDER BY supplier_id;
END;
GO
GRANT EXECUTE ON dbo.WebCreatePresale TO web_manager;
GRANT EXECUTE ON dbo.WebPurchasePresale TO web_manager;
GRANT EXECUTE ON dbo.WebReceivePresale TO web_inventory;
GRANT EXECUTE ON dbo.WebReserve TO web_customer;
GRANT EXECUTE ON dbo.WebCancelPresale TO web_customer;
GRANT EXECUTE ON dbo.WebPickupPresale TO web_clerk,web_manager;
GRANT EXECUTE ON dbo.WebPresaleDesk TO web_customer,web_manager,web_clerk,web_inventory;
GRANT EXECUTE ON dbo.WebExpirePresales TO web_customer,web_manager,web_clerk,web_inventory;
GO

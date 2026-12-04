/* 第11周 B：库存审计；A 的订单触发器在合并时加入本文件。 */
CREATE OR ALTER TRIGGER dbo.TR_Inventory_Audit
ON dbo.Inventory
AFTER INSERT, UPDATE, DELETE
AS
BEGIN
    IF ROWCOUNT_BIG() = 0 RETURN;
    SET NOCOUNT ON;

    DECLARE @payload nvarchar(2000) = CONVERT(nvarchar(2000), SESSION_CONTEXT(N'inventory_audit'));
    DECLARE @business_type varchar(16) = 'DIRECT', @employee_id int, @source_id bigint, @reason nvarchar(200);
    IF @payload IS NOT NULL
    BEGIN
        IF ISJSON(@payload) <> 1
            THROW 53107, N'库存流水上下文格式无效。', 1;
        SELECT @business_type = JSON_VALUE(@payload, '$.business_type'),
               @employee_id = TRY_CONVERT(int, JSON_VALUE(@payload, '$.employee_id')),
               @source_id = TRY_CONVERT(bigint, JSON_VALUE(@payload, '$.source_id')),
               @reason = JSON_VALUE(@payload, '$.reason');
        IF @business_type IS NULL OR @business_type NOT IN ('SALE', 'RESTOCK', 'ADJUSTMENT','PRESALE_RECEIVE','PRESALE_PICKUP','PRESALE_RELEASE','PRESALE_ALLOC')
            THROW 53107, N'库存流水业务类型无效。', 1;
    END;

    INSERT dbo.InventoryAudit (
        product_id, operation_type, business_type, source_id, employee_id, reason,
        before_on_hand, after_on_hand, before_reserved, after_reserved, sql_login
    )
    SELECT COALESCE(i.product_id, d.product_id),
           CASE WHEN d.product_id IS NULL THEN 'I' WHEN i.product_id IS NULL THEN 'D' ELSE 'U' END,
           @business_type, @source_id, @employee_id, @reason,
           COALESCE(d.on_hand_qty, 0), COALESCE(i.on_hand_qty, 0),
           COALESCE(d.reserved_qty, 0), COALESCE(i.reserved_qty, 0), ORIGINAL_LOGIN()
    FROM inserted AS i
    FULL OUTER JOIN deleted AS d ON d.product_id = i.product_id
    WHERE COALESCE(d.on_hand_qty, 0) <> COALESCE(i.on_hand_qty, 0)
       OR COALESCE(d.reserved_qty, 0) <> COALESCE(i.reserved_qty, 0);
END;
GO

-- 结账后锁定订单归属；散客的 member_id 为 NULL。
CREATE OR ALTER TRIGGER dbo.ProtectCompletedOrderMember ON dbo.SalesOrder AFTER UPDATE AS
BEGIN
    SET NOCOUNT ON;
    IF UPDATE(member_id) AND EXISTS (
        SELECT 1 FROM deleted d JOIN inserted i ON i.order_id=d.order_id
        WHERE d.order_status='COMPLETED'
          AND (i.member_id<>d.member_id OR (i.member_id IS NULL AND d.member_id IS NOT NULL)
               OR (i.member_id IS NOT NULL AND d.member_id IS NULL))
    )
        THROW 53211,N'订单已成交，无法更改顾客身份。',1;
END;
GO

-- 订单状态变更时，对本条语句中的全部现货订单进行集合检查。
CREATE OR ALTER TRIGGER dbo.CheckSpotCompletion ON dbo.SalesOrder AFTER INSERT,UPDATE AS
BEGIN
    SET NOCOUNT ON;
    IF NOT UPDATE(order_status) RETURN;
    IF EXISTS (SELECT 1 FROM inserted i JOIN deleted d ON i.order_id=d.order_id
               WHERE d.order_type='SPOT' AND d.order_status='COMPLETED')
        THROW 53202,N'已完成订单不能再次完成或更改状态。',1;
    DECLARE @orders TABLE(order_id int PRIMARY KEY, member_id int);
    INSERT @orders SELECT order_id,member_id FROM inserted WHERE order_type='SPOT' AND order_status='COMPLETED';
    IF NOT EXISTS(SELECT 1 FROM @orders) RETURN;
    IF EXISTS(SELECT 1 FROM @orders o LEFT JOIN deleted d ON d.order_id=o.order_id
              WHERE d.order_id IS NULL OR d.order_status<>'CREATED')
        THROW 53202,N'现货须从草稿完成。',1;
    IF EXISTS(SELECT 1 FROM @orders o WHERE NOT EXISTS(SELECT 1 FROM dbo.SalesOrderItem i WHERE i.order_id=o.order_id))
        THROW 53205,N'订单缺少明细。',1;
    IF EXISTS(SELECT 1 FROM @orders o JOIN dbo.SalesOrderItem i ON i.order_id=o.order_id
        LEFT JOIN dbo.Product p ON p.product_id=i.product_id
        OUTER APPLY dbo.SaleQuote(IIF(o.member_id IS NULL,0,1),i.unit_price) q
        WHERE p.product_id IS NULL OR p.product_status<>'ON_SALE' OR i.quantity<=0 OR q.paid_unit_price IS NULL
        OR i.paid_unit_price IS NULL OR i.paid_rate IS NULL OR i.paid_unit_price<>q.paid_unit_price OR i.paid_rate<>q.paid_rate)
        THROW 53207,N'商品、数量或成交金额不符合结账条件。',1;
    IF EXISTS(SELECT 1 FROM (SELECT i.product_id,SUM(CONVERT(bigint,i.quantity)) AS needed
            FROM @orders o JOIN dbo.SalesOrderItem i ON i.order_id=o.order_id GROUP BY i.product_id) d
        LEFT JOIN dbo.Inventory s ON s.product_id=d.product_id
        WHERE s.product_id IS NULL OR s.on_hand_qty-s.reserved_qty<d.needed)
        THROW 53206,N'可售库存不足。',1;
END;
GO

-- Web 角色可以维护草稿明细；成交后连直接 DML 也不能改写历史价格。
CREATE OR ALTER TRIGGER dbo.ProtectClosedSaleLines ON dbo.SalesOrderItem AFTER INSERT,UPDATE,DELETE AS
BEGIN
    SET NOCOUNT ON;
    IF IS_MEMBER('web_clerk')=1 OR IS_MEMBER('web_manager')=1
    BEGIN
        IF EXISTS (SELECT 1 FROM (SELECT order_id FROM inserted UNION SELECT order_id FROM deleted) x
            JOIN dbo.SalesOrder o ON o.order_id=x.order_id
            WHERE o.order_type='SPOT' AND o.order_status<>'CREATED')
            THROW 53202,N'只允许编辑现货草稿明细。',1;
    END;
END;
GO

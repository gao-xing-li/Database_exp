/* 第15周，UTF-8。先装原样例、第三阶段对象和 Stage4Calendar，随后在新专用库运行一次。
   原样例的库存快照已经包含旧单，不重复扣减。下方只动新增现货与普通补货。
   业务日期取日历，审计 changed_at 保留实际装载时间，按 business_type + source_id 追溯。
   原结账和收货过程使用 SYSDATETIME()，本回放单独指定历史时间，不改原过程或触发器。 */
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @prefix sysname = N'AnimeGoodsStoreDB_Week6_Stage4_';
IF LEFT(DB_NAME(), LEN(@prefix)) <> @prefix OR LEN(DB_NAME()) <> LEN(@prefix) + 8
   OR RIGHT(DB_NAME(), 8) COLLATE Latin1_General_100_BIN2 LIKE N'%[^0-9A-Za-z]%'
    THROW 54150, N'只允许在第四阶段新建的专用库中生成历史。', 1;
IF EXISTS (SELECT 1 FROM dbo.SalesOrder WHERE order_id BETWEEN 150000 AND 159999)
   OR EXISTS (SELECT 1 FROM dbo.PurchaseOrder WHERE purchase_id BETWEEN 150000 AND 150089)
    THROW 54151, N'合成单据编号已占用，请保留本库并使用新副本。', 1;
IF (SELECT COUNT(*) FROM dbo.Stage4Calendar WHERE sale_date BETWEEN '20260925' AND '20261223') <> 90
   OR (SELECT COUNT(*) FROM dbo.Product p JOIN dbo.Inventory i ON i.product_id=p.product_id
       WHERE p.product_id BETWEEN 1 AND 6 AND p.product_status='ON_SALE') <> 6
    THROW 54152, N'需要连续 90 天的日历，以及 P001 至 P006 六种在售商品和库存。', 1;

-- 日偏移 d 与当日小票序号 n 共同决定客流、篮子和客群。固定种子 12，重放不依赖系统随机数。
-- 每天 2–4 单，休息周末 4–6 单，节假日 7–9 单。徽章类的抽取权重加倍。
DECLARE @baskets TABLE (
    order_id int PRIMARY KEY, sold_at datetime2(7), member_id int,
    main_id int, qty int, extra_id int
);
WITH days AS (
    SELECT sale_date, DATEDIFF(day, '20260925', sale_date) AS d,
           CASE WHEN is_holiday=1 THEN 7 WHEN is_workday=1 THEN 2 ELSE 4 END AS base_orders,
           CASE WHEN sale_date>='20261217' THEN 5 ELSE 6 END AS sku_count
    FROM dbo.Stage4Calendar WHERE sale_date BETWEEN '20260925' AND '20261223'
), tickets AS (
    SELECT days.*, n, (12 + 43*d + 109*n + 13*d*n) % 997 AS seed
    FROM days CROSS JOIN (VALUES (1),(2),(3),(4),(5),(6),(7),(8),(9)) slots(n)
    WHERE n <= base_orders + (17*d % 31) % 3
), products AS (
    SELECT *, CASE WHEN seed%8=5 AND sku_count=5 THEN 4
                   WHEN seed%8=6 THEN 2 WHEN seed%8=7 THEN 4 ELSE seed%8+1 END AS sku
    FROM tickets
)
INSERT @baskets
SELECT 150000 + 10*d + n,
       CASE WHEN sale_date='20261223' AND n=3 THEN CAST('2026-12-23T23:59:59.9999999' AS datetime2(7))
            ELSE DATEADD(minute, 540 + 75*n + seed%45, CAST(sale_date AS datetime2(7))) END,
       CASE WHEN seed%3<>0 THEN 1+seed/11%4 END,
       sku, 1+seed/23%3,
       -- 最晚一单加购一件 P001，用于验证日末边界、跨商品计单和预售入库后的警戒线。
       CASE WHEN sale_date='20261223' AND n=3 THEN 1
            WHEN seed%5<2 THEN 1+(sku+seed/7%4)%sku_count END
FROM products;
-- 末七天 P006 仍在售但无成交。末两张反例单均有明细，无成交时间，不能进入销量。
INSERT @baskets VALUES (159990,NULL,NULL,6,7,NULL), (159991,NULL,4,4,8,NULL);

BEGIN TRY
    BEGIN TRANSACTION;
    INSERT dbo.SalesOrder(order_id,order_no,order_type,member_id,cashier_id,order_status)
    SELECT order_id,CONCAT('S4-',order_id),'SPOT',member_id,1,'CREATED' FROM @baskets;

    INSERT dbo.SalesOrderItem(order_id,product_id,quantity,unit_price,paid_unit_price,paid_rate)
    SELECT b.order_id,p.product_id,l.qty,p.sale_price,
           CASE WHEN b.sold_at IS NOT NULL THEN q.paid_unit_price END,
           CASE WHEN b.sold_at IS NOT NULL THEN q.paid_rate END
    FROM @baskets b
    CROSS APPLY (VALUES (b.main_id,b.qty),(b.extra_id,1)) l(product_id,qty)
    JOIN dbo.Product p ON p.product_id=l.product_id
    CROSS APPLY dbo.SaleQuote(IIF(b.member_id IS NULL,0,1),p.sale_price) q;
    EXEC dbo.CancelSpotDraft 159991;

    DECLARE @day datetime2(7)='20260925', @receipt int, @order int, @time datetime2(7);
    WHILE @day < '20261224'
    BEGIN
        -- 本地供应商按箱供货，开店前用上日结余判断，每种达到或低于警戒值的商品补一箱 25 件。
        IF EXISTS (SELECT 1 FROM dbo.Inventory
                   WHERE product_id BETWEEN 1 AND 6 AND on_hand_qty-reserved_qty <= reorder_point)
        BEGIN
            SET @receipt=150000+DATEDIFF(day,'20260925',@day);
            INSERT dbo.PurchaseOrder(purchase_id,purchase_no,supplier_id,purchase_type,created_by,
                                     order_time,expected_arrival,purchase_status)
            VALUES (@receipt,CONCAT('B4-',@receipt),2,'RESTOCK',3,
                    DATEADD(hour,7,@day),DATEADD(hour,9,@day),'ORDERED');
            INSERT dbo.PurchaseOrderItem(purchase_id,product_id,ordered_qty,unit_cost,received_qty)
            SELECT @receipt,p.product_id,25,ROUND(p.sale_price*0.60,2),25
            FROM dbo.Inventory i JOIN dbo.Product p ON p.product_id=i.product_id
            WHERE i.product_id BETWEEN 1 AND 6 AND i.on_hand_qty-i.reserved_qty<=i.reorder_point;
            EXEC dbo.SetInventoryAuditContext 'RESTOCK',2,@receipt;
            UPDATE i SET on_hand_qty=i.on_hand_qty+l.received_qty,updated_at=DATEADD(hour,9,@day)
            FROM dbo.Inventory i JOIN dbo.PurchaseOrderItem l ON l.product_id=i.product_id
            WHERE l.purchase_id=@receipt;
            UPDATE dbo.PurchaseOrder SET purchase_status='RECEIVED',received_by=2,received_time=DATEADD(hour,9,@day)
            WHERE purchase_id=@receipt;
        END;

        -- 先由 CheckSpotCompletion 校验可售量和成交价，再逐单扣实存。预留量保持原值。
        DECLARE checkout CURSOR LOCAL FAST_FORWARD FOR
            SELECT order_id,sold_at FROM @baskets WHERE sold_at>=@day AND sold_at<DATEADD(day,1,@day)
            ORDER BY sold_at;
        OPEN checkout;
        FETCH NEXT FROM checkout INTO @order,@time;
        WHILE @@FETCH_STATUS=0
        BEGIN
            EXEC dbo.SetInventoryAuditContext 'SALE',1,@order;
            UPDATE dbo.SalesOrder SET order_status='COMPLETED',order_time=@time WHERE order_id=@order;
            UPDATE i SET on_hand_qty=i.on_hand_qty-l.quantity,updated_at=@time
            FROM dbo.Inventory i JOIN dbo.SalesOrderItem l ON l.product_id=i.product_id
            WHERE l.order_id=@order AND i.on_hand_qty-i.reserved_qty>=l.quantity;
            IF @@ROWCOUNT <> (SELECT COUNT(*) FROM dbo.SalesOrderItem WHERE order_id=@order)
                THROW 54153, N'扣减行数与销售明细不一致。', 1;
            FETCH NEXT FROM checkout INTO @order,@time;
        END;
        CLOSE checkout;
        DEALLOCATE checkout;
        SET @day=DATEADD(day,1,@day);
    END;
    EXEC dbo.SetInventoryAuditContext;
    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF XACT_STATE()<>0 ROLLBACK TRANSACTION;
    EXEC dbo.SetInventoryAuditContext;
    THROW;
END CATCH;

/* 第10周 B：补货量；A 的销售汇总与折扣函数在合并时加入本文件。 */
CREATE OR ALTER FUNCTION dbo.RestockQuantity(@product_id int, @target_qty int = NULL)
RETURNS bigint
AS
BEGIN
    IF @target_qty < 0 RETURN NULL;
    DECLARE @gap bigint;
    SELECT @gap = CONVERT(bigint, COALESCE(@target_qty, i.reorder_point, 0))
                  - (COALESCE(i.on_hand_qty, 0) - COALESCE(i.reserved_qty, 0))
    FROM dbo.Product AS p
    LEFT JOIN dbo.Inventory AS i ON i.product_id = p.product_id
    WHERE p.product_id = @product_id;

    IF @gap IS NULL RETURN NULL;
    RETURN IIF(@gap > 0, @gap, 0);
END;
GO
GRANT EXECUTE ON dbo.RestockQuantity TO web_manager, web_inventory;
GO

-- 会员九五折、散客原价，先将每件成交价舍入到分，再乘数量。
CREATE OR ALTER FUNCTION dbo.SaleQuote(@is_member int,@unit_price decimal(10,2))
RETURNS TABLE AS RETURN
    SELECT rate AS paid_rate,paid AS paid_unit_price,@unit_price-paid AS unit_discount
    FROM (VALUES(CONVERT(decimal(4,3),CASE WHEN @is_member=1 THEN 0.950 ELSE 1.000 END))) r(rate)
    CROSS APPLY (VALUES(CONVERT(decimal(10,2),ROUND(@unit_price*rate,2)))) q(paid)
    WHERE @is_member IN (0,1) AND @unit_price>0;
GO
CREATE OR ALTER FUNCTION dbo.ProductSales(@first date,@last date)
RETURNS TABLE AS RETURN
    SELECT p.product_id,p.product_name,SUM(CONVERT(bigint,i.quantity)) AS sale_qty,
           SUM(i.quantity*COALESCE(i.paid_unit_price,i.unit_price)) AS sale_amount,COUNT_BIG(*) AS order_count
    FROM dbo.SalesOrder o JOIN dbo.SalesOrderItem i ON i.order_id=o.order_id
    JOIN dbo.Product p ON p.product_id=i.product_id
    WHERE o.order_status='COMPLETED' AND CONVERT(date,o.order_time) BETWEEN @first AND @last
    GROUP BY p.product_id,p.product_name;
GO
GRANT SELECT ON dbo.SaleQuote TO web_manager,web_clerk,web_customer;
GO

-- 草稿按当前选定会员试算；已完成现货读取快照。旧预售沿用登记价。
CREATE OR ALTER VIEW dbo.WebSaleLinePrice AS
SELECT i.order_id,i.product_id,i.quantity,i.unit_price AS registered_unit_price,
       CASE WHEN o.order_type='SPOT' AND o.order_status='CREATED' THEN q.paid_unit_price
            ELSE COALESCE(i.paid_unit_price,i.unit_price) END AS unit_price
FROM dbo.SalesOrderItem i JOIN dbo.SalesOrder o ON o.order_id=i.order_id
OUTER APPLY dbo.SaleQuote(IIF(o.member_id IS NULL,0,1),i.unit_price) q;
GO
GRANT SELECT ON dbo.WebSaleLinePrice TO web_manager,web_clerk,web_customer;
GO

-- 第三阶段沿用原经营视图的列与订单范围。已完成现货按成交快照计价。
CREATE OR ALTER VIEW dbo.vw_OrderDetail AS
SELECT o.order_id, o.order_no, o.order_type, o.order_status, o.order_time,
       o.member_id, m.member_no, m.member_name,
       o.cashier_id, e.employee_no AS cashier_no, e.employee_name AS cashier_name,
       i.product_id, p.product_code, p.product_name,
       i.quantity, price.unit_price, i.quantity * price.unit_price AS item_amount
FROM dbo.SalesOrder AS o
JOIN dbo.SalesOrderItem AS i ON i.order_id = o.order_id
JOIN dbo.Product AS p ON p.product_id = i.product_id
JOIN dbo.Employee AS e ON e.employee_id = o.cashier_id
LEFT JOIN dbo.Member AS m ON m.member_id = o.member_id
CROSS APPLY (VALUES (CASE WHEN o.order_type = 'SPOT' AND o.order_status = 'COMPLETED'
                          THEN i.paid_unit_price ELSE i.unit_price END)) AS price(unit_price);
GO

CREATE OR ALTER VIEW dbo.vw_ProductSalesSummary AS
SELECT p.product_id, p.product_code, p.product_name,
       COALESCE(SUM(d.quantity), 0) AS total_sales_qty,
       COALESCE(SUM(d.item_amount), 0) AS total_sales_amount
FROM dbo.Product AS p
LEFT JOIN dbo.vw_OrderDetail AS d ON d.product_id = p.product_id AND d.order_status = 'COMPLETED'
GROUP BY p.product_id, p.product_code, p.product_name;
GO

CREATE OR ALTER VIEW dbo.vw_MemberConsumptionSummary AS
SELECT m.member_id, m.member_no, m.member_name,
       COUNT(DISTINCT o.order_id) AS completed_order_count,
       COALESCE(SUM(d.item_amount), 0) AS total_consumption
FROM dbo.Member AS m
LEFT JOIN dbo.SalesOrder AS o ON o.member_id = m.member_id AND o.order_status = 'COMPLETED'
LEFT JOIN dbo.vw_OrderDetail AS d ON d.order_id = o.order_id
GROUP BY m.member_id, m.member_no, m.member_name;
GO

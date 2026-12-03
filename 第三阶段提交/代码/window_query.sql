-- 现货与预售提货成交，按实付金额排名；同额同名次，商品编号仅用于稳定展示。
SELECT product_id,product_name,sale_qty,sale_amount,
       DENSE_RANK() OVER (ORDER BY sale_amount DESC) AS amount_rank
FROM dbo.ProductSales('00010101','99991231') ORDER BY amount_rank,product_id;

-- 一行一笔订单。时间相同以订单号区分，累计值和最近三单均使用同一顺序。
WITH receipts AS (
    SELECT o.order_id,o.order_time,SUM(i.quantity*COALESCE(i.paid_unit_price,i.unit_price)) AS paid
    FROM dbo.SalesOrder o JOIN dbo.SalesOrderItem i ON i.order_id=o.order_id
    WHERE o.order_status='COMPLETED'
    GROUP BY o.order_id,o.order_time
)
SELECT order_id,order_time,paid,
       SUM(paid) OVER (ORDER BY order_time,order_id ROWS UNBOUNDED PRECEDING) AS running_paid,
       AVG(paid) OVER (ORDER BY order_time,order_id ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS last_three_average
FROM receipts ORDER BY order_time,order_id;

-- 固定截点快照。日历含次日，但训练标签只覆盖已结束的 90 个营业日。
-- 当前可售量和警戒线仅供下一阶段计算补货，不回填过去的特征。
SET XACT_ABORT ON;
IF LEFT(DB_NAME(),LEN(N'AnimeGoodsStoreDB_Week6_Stage4_'))<>N'AnimeGoodsStoreDB_Week6_Stage4_'
    THROW 54170,N'请选择第四阶段副本。',1;
IF EXISTS(SELECT 1 FROM dbo.Product p LEFT JOIN dbo.Inventory i ON i.product_id=p.product_id
          WHERE p.product_status='ON_SALE' AND i.product_id IS NULL)
    THROW 54171,N'在售商品缺少库存档案。',1;

BEGIN TRANSACTION;
CREATE TABLE dbo.Stage4DailySales (
    product_id int NOT NULL REFERENCES dbo.Product(product_id),
    sale_date date NOT NULL REFERENCES dbo.Stage4Calendar(sale_date),
    weekday_no int NOT NULL, is_weekend bit NOT NULL, is_holiday bit NOT NULL,
    is_workday bit NOT NULL, holiday_name nvarchar(10) NOT NULL,
    sales_qty int NOT NULL CHECK(sales_qty>=0),
    split varchar(5) NOT NULL CHECK(split IN ('train','test')),
    dataset_version varchar(32) NOT NULL,
    PRIMARY KEY(product_id, sale_date)
);
DECLARE @asof date='20261223';
WITH spot AS (
    SELECT i.product_id,CONVERT(date,o.order_time) AS sale_date,SUM(i.quantity) AS qty
    FROM dbo.SalesOrder o JOIN dbo.SalesOrderItem i ON o.order_id=i.order_id
    WHERE o.order_type='SPOT' AND o.order_status='COMPLETED'
      AND o.order_time>=DATEADD(day,-89,@asof) AND o.order_time<DATEADD(day,1,@asof)
    GROUP BY i.product_id,CONVERT(date,o.order_time)
)
INSERT dbo.Stage4DailySales
SELECT p.product_id,c.sale_date,c.weekday_no,c.is_weekend,c.is_holiday,c.is_workday,
       c.holiday_name,COALESCE(s.qty,0),
       IIF(c.sale_date<=DATEADD(day,-18,@asof),'train','test'),'spot-20261223-v1'
FROM dbo.Product p JOIN dbo.Inventory i ON i.product_id=p.product_id
CROSS JOIN dbo.Stage4Calendar c
LEFT JOIN spot s ON s.sale_date=c.sale_date AND s.product_id=p.product_id
WHERE p.product_status='ON_SALE' AND c.sale_date BETWEEN DATEADD(day,-89,@asof) AND @asof;
IF (SELECT COUNT(*) FROM dbo.Stage4DailySales)<>540
    THROW 54172,N'商品日数量应为 6 × 90。',1;
COMMIT;
GO
CREATE VIEW dbo.Stage4Stock AS
SELECT product_id,product_code,product_name,on_hand_qty,reserved_qty,available_qty,reorder_point
FROM dbo.vw_InventoryStatus
WHERE product_id IN (SELECT product_id FROM dbo.Stage4DailySales);
GO

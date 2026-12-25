USE [AnimeGoodsStoreDB_Week6_Stage4_1224R002];
SET NOCOUNT ON;
-- 第 15 周，按完整自然日分割门店现货销量
SELECT split AS [集合], MIN(sale_date) AS [起日], MAX(sale_date) AS [止日],
       COUNT(DISTINCT product_id) AS [商品数], COUNT(DISTINCT sale_date) AS [天数],
       COUNT(*) AS [样本行数], SUM(IIF(sales_qty=0,1,0)) AS [零销量行数], SUM(sales_qty) AS [现货件数]
FROM dbo.Stage4DailySales
GROUP BY split ORDER BY MIN(sale_date);

-- 当前库存独立展示，不作为过去每日的训练特征
SELECT i.product_code AS [货号], i.product_name AS [商品], COUNT(*) AS [天数],
       SUM(d.sales_qty) AS [现货件数], SUM(IIF(d.sales_qty=0,1,0)) AS [零销量天数],
       i.on_hand_qty AS [实存], i.reserved_qty AS [预留], i.available_qty AS [可售], i.reorder_point AS [警戒线]
FROM dbo.Stage4DailySales AS d JOIN dbo.Stage4Stock AS i ON i.product_id=d.product_id
GROUP BY i.product_code,i.product_name,i.on_hand_qty,i.reserved_qty,i.available_qty,i.reorder_point
ORDER BY i.product_code;

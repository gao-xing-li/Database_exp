USE [AnimeGoodsStoreDB_Week6_Stage4_1224R002];
SET NOCOUNT ON;
-- Q01 题目列序为商品 ID、商品名称、标价，45 元也计入。
-- 首轮
SELECT product_id, product_name, sale_price
FROM dbo.Product
WHERE product_status = 'ON_SALE' AND sale_price <= 45.00
ORDER BY sale_price ASC, product_id ASC;

-- 第二轮，名称和价格次序颠倒
SELECT product_id, sale_price AS price, product_name
FROM dbo.Product WHERE product_status = 'ON_SALE' AND sale_price <= 45
ORDER BY sale_price, product_id;

-- 单独修正并重新执行，不计入第二轮原始得分
SELECT product_id, product_name, sale_price AS price
FROM dbo.Product
WHERE product_status = 'ON_SALE' AND sale_price <= 45
ORDER BY sale_price, product_id;

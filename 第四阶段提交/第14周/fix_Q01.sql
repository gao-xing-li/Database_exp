-- 第二轮另存修正。只将名称与标价还原为题目约定的列序。
SELECT product_id, product_name, sale_price AS price
FROM dbo.Product
WHERE product_status = 'ON_SALE' AND sale_price <= 45
ORDER BY sale_price, product_id;

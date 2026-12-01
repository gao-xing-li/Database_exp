/* 历史现货沿用原成交价。新订单在结账事务中同时保存折扣与实付单价。 */
IF COL_LENGTH('dbo.SalesOrderItem','paid_unit_price') IS NULL
    ALTER TABLE dbo.SalesOrderItem ADD paid_unit_price decimal(10,2) NULL, paid_rate decimal(4,3) NULL;
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE parent_object_id=OBJECT_ID('dbo.SalesOrderItem') AND name='CK_SalePriceSnapshot')
    ALTER TABLE dbo.SalesOrderItem ADD CONSTRAINT CK_SalePriceSnapshot CHECK (
        (paid_unit_price IS NULL AND paid_rate IS NULL) OR
        (paid_unit_price IS NOT NULL AND paid_rate IS NOT NULL AND paid_rate BETWEEN 0.001 AND 1
         AND paid_unit_price = ROUND(unit_price * paid_rate,2) AND paid_unit_price > 0));
GO
UPDATE i SET paid_unit_price=i.unit_price, paid_rate=1
FROM dbo.SalesOrderItem i JOIN dbo.SalesOrder o ON o.order_id=i.order_id
WHERE o.order_type='SPOT' AND o.order_status='COMPLETED' AND i.paid_unit_price IS NULL;
GO

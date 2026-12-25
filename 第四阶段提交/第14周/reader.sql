-- 模型 SQL 只在这个无登录的库用户下执行。仅授予 schema.md 中的列。
IF LEFT(DB_NAME(),LEN(N'AnimeGoodsStoreDB_Week6_Stage4_'))<>N'AnimeGoodsStoreDB_Week6_Stage4_'
    THROW 54180,N'请选择第四阶段副本。',1;
CREATE USER Stage4Reader WITHOUT LOGIN;
GRANT SELECT ON dbo.ProductCategory(category_id,category_name) TO Stage4Reader;
GRANT SELECT ON dbo.AnimeIP(ip_id,ip_name) TO Stage4Reader;
GRANT SELECT ON dbo.Product(product_id,product_code,product_name,category_id,ip_id,sale_price,product_status) TO Stage4Reader;
GRANT SELECT ON dbo.Inventory(product_id,on_hand_qty,reserved_qty,reorder_point) TO Stage4Reader;
GRANT SELECT ON dbo.Member(member_id,member_no,member_status) TO Stage4Reader;
GRANT SELECT ON dbo.SalesOrder(order_id,order_no,order_type,member_id,reservation_id,order_time,order_status) TO Stage4Reader;
GRANT SELECT ON dbo.SalesOrderItem(order_id,product_id,quantity,unit_price,paid_unit_price,paid_rate) TO Stage4Reader;
GRANT SELECT ON dbo.PresaleActivity(presale_id,presale_code,product_id,end_time,decision_demand_qty,extra_stock_qty,planned_purchase_qty,presale_status) TO Stage4Reader;
GRANT SELECT ON dbo.PresaleReservation(reservation_id,presale_id,member_id,quantity,deposit_paid,deposit_refunded,cancelled_at,reservation_status) TO Stage4Reader;
GRANT SELECT ON dbo.PurchaseOrder(purchase_id,purchase_no,purchase_type,presale_id,order_time,received_time,purchase_status) TO Stage4Reader;
GRANT SELECT ON dbo.PurchaseOrderItem(purchase_id,product_id,ordered_qty,received_qty) TO Stage4Reader;

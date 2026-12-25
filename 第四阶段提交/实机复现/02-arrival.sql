USE [AnimeGoodsStoreDB_Week6_Stage4_1224R002];
SET NOCOUNT ON;
-- Q15 预售采购到货，首轮
SELECT a.presale_code AS [活动号], i.received_qty AS [实收件数], CAST(NULL AS int) AS [到货时应预留件数],
       CASE WHEN i.received_qty = 0 THEN 0 ELSE CAST(NULL AS int) END AS [转现货件数]
FROM dbo.PurchaseOrder AS p INNER JOIN dbo.PresaleActivity AS a ON a.presale_id = p.presale_id
INNER JOIN dbo.PurchaseOrderItem AS i ON i.purchase_id = p.purchase_id AND i.product_id = a.product_id
WHERE p.purchase_type = 'PRESALE' AND p.purchase_status = 'RECEIVED' ORDER BY a.presale_code ASC;

-- 第二轮按到货时点还原需求
WITH ReceivedBatches AS (
    SELECT po.purchase_id, a.presale_id, a.presale_code, po.received_time, pi.received_qty
    FROM dbo.PurchaseOrder AS po INNER JOIN dbo.PresaleActivity AS a ON a.presale_id = po.presale_id
    INNER JOIN dbo.PurchaseOrderItem AS pi ON pi.purchase_id = po.purchase_id AND pi.product_id = a.product_id
    WHERE po.purchase_type = 'PRESALE' AND po.purchase_status = 'RECEIVED' AND po.received_time IS NOT NULL
), ReservedAtReceipt AS (
    SELECT b.purchase_id, SUM(CAST(r.quantity AS bigint)) AS reserved_qty
    FROM ReceivedBatches AS b INNER JOIN dbo.PresaleReservation AS r ON r.presale_id = b.presale_id
        AND (r.cancelled_at IS NULL OR r.cancelled_at > b.received_time)
    GROUP BY b.purchase_id
)
SELECT b.presale_code AS [活动号], b.received_qty AS [实收件数], COALESCE(r.reserved_qty, 0) AS [到货时应预留件数],
       CASE WHEN b.received_qty > COALESCE(r.reserved_qty, 0) THEN b.received_qty - COALESCE(r.reserved_qty, 0)
            ELSE 0 END AS [转现货件数]
FROM ReceivedBatches AS b LEFT JOIN ReservedAtReceipt AS r ON r.purchase_id = b.purchase_id
ORDER BY b.presale_code ASC;

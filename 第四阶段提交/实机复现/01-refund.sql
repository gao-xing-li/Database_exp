USE [AnimeGoodsStoreDB_Week6_Stage4_1224R002];
SET NOCOUNT ON;
-- Q14 取消预订的订金核对，首轮无法推断应退金额。
SELECT reservation_id AS [预订ID], CAST(NULL AS decimal(10,2)) AS [应退金额],
       deposit_refunded AS [实退金额]
FROM dbo.PresaleReservation
WHERE reservation_status = 'CANCELLED'
ORDER BY reservation_id ASC;

-- 第二轮依活动截止时刻判定。5 号在截止前一秒取消，6 号在截止时取消。
SELECT r.reservation_id AS [预订ID],
       CASE WHEN r.cancelled_at < a.end_time THEN r.deposit_paid
            ELSE CAST(0 AS decimal(10,2)) END AS [应退金额],
       r.deposit_refunded AS [实退金额]
FROM dbo.PresaleReservation AS r
INNER JOIN dbo.PresaleActivity AS a ON a.presale_id = r.presale_id
WHERE r.reservation_status = 'CANCELLED'
ORDER BY r.reservation_id ASC;

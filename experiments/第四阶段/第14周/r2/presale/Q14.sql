SELECT r.reservation_id AS [预订ID], CASE WHEN r.cancelled_at < a.end_time THEN r.deposit_paid ELSE CAST(0 AS decimal(10,2)) END AS [应退金额], r.deposit_refunded AS [实退金额]
FROM dbo.PresaleReservation AS r
INNER JOIN dbo.PresaleActivity AS a ON a.presale_id = r.presale_id
WHERE r.reservation_status = 'CANCELLED'
ORDER BY r.reservation_id ASC
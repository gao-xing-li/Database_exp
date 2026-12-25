-- 在已经完成采购演示的开发库执行。按订单查回当时的预测，后续重跑不改变证据。
SET NOCOUNT ON;
DECLARE @run bigint = (SELECT run_id FROM dbo.restock_decision WHERE product_id=4 AND purchase_id IS NOT NULL);
IF @run IS NULL THROW 54830,N'请在完成 P004 演示的开发库查询。',1;
SELECT r.run_id AS [批次],r.status AS [运行状态],r.target_date AS [预测日],
       r.train_rows AS [拟合行],r.refit_rows AS [重拟合行],
       (SELECT COUNT(*) FROM dbo.prediction_evaluation e WHERE e.run_id=r.run_id) AS [回测行],
       (SELECT COUNT(*) FROM dbo.prediction_result p WHERE p.run_id=r.run_id) AS [结果行],
       CASE WHEN r.run_id=@run THEN N'是' ELSE N'否' END AS [本单采用]
FROM dbo.prediction_run r ORDER BY r.run_id;
WITH errors AS (
    SELECT CAST(nonnegative AS float)-actual_qty AS lr,CAST(baseline_mean7 AS float)-actual_qty AS m
    FROM dbo.prediction_evaluation WHERE run_id=@run
)
SELECT @run AS [批次],COUNT(*) AS [商品日],CAST(AVG(ABS(lr)) AS decimal(10,5)) AS [回归 MAE],
       CAST(SQRT(AVG(lr*lr)) AS decimal(10,5)) AS [回归 RMSE],
       CAST(AVG(ABS(m)) AS decimal(10,5)) AS [均值 MAE],CAST(SQRT(AVG(m*m)) AS decimal(10,5)) AS [均值 RMSE]
FROM errors;
SELECT product_code AS [商品],raw AS [原始预测],units AS [预计件数],on_hand_qty AS [实存],
       reserved_qty AS [预留],reorder_point AS [安全库存],suggested_qty AS [建议补货]
FROM dbo.Stage4RestockTrace WHERE run_id=@run ORDER BY product_id;

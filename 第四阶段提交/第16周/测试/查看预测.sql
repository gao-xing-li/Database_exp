-- SSMS 只读核对。可以把 NULL 换成指定成功批次；空值默认展示最近完成的一批。
DECLARE @run_id bigint = NULL;
IF @run_id IS NULL
    SELECT TOP (1) @run_id=run_id FROM dbo.prediction_run
    WHERE status='SUCCESS' ORDER BY finished_at DESC,run_id DESC;

SELECT DB_NAME() AS database_name,run_id,status,started_at,finished_at,
       target_date,dataset_version,train_end,history_end,train_rows,refit_rows,error_message
FROM dbo.prediction_run ORDER BY run_id DESC;
IF NOT EXISTS (SELECT 1 FROM dbo.prediction_run WHERE run_id=@run_id AND status='SUCCESS')
    THROW 54630,N'请指定一个成功批次。',1;

SELECT dataset_version,split,MIN(sale_date) first_day,MAX(sale_date) last_day,
       COUNT(*) AS row_count,COUNT(DISTINCT product_id) AS products,SUM(sales_qty) AS sales_units
FROM dbo.Stage4DailySales GROUP BY dataset_version,split ORDER BY first_day;
SELECT c.* FROM dbo.Stage4Calendar c JOIN dbo.prediction_run r ON c.sale_date=r.target_date
WHERE r.run_id=@run_id;

SELECT run_id,product_id,sale_date,actual_qty,lag1,raw,nonnegative,baseline_mean7,
       nonnegative-actual_qty AS error_lr,baseline_mean7-actual_qty AS error_mean7
FROM dbo.prediction_evaluation WHERE run_id=@run_id ORDER BY product_id,sale_date;

-- 先逐行转浮点，再聚合，避免 AVG(int) 或固定精度截断。
WITH errors AS (
    SELECT product_id,CAST(nonnegative AS float)-actual_qty AS lr,
           CAST(baseline_mean7 AS float)-actual_qty AS mean7
    FROM dbo.prediction_evaluation WHERE run_id=@run_id
)
SELECT @run_id AS run_id,COALESCE(CONVERT(varchar(12),product_id),'ALL') AS product,
       COUNT(*) AS n,AVG(ABS(lr)) AS mae_lr,SQRT(AVG(lr*lr)) AS rmse_lr,
       AVG(ABS(mean7)) AS mae_mean7,SQRT(AVG(mean7*mean7)) AS rmse_mean7
FROM errors GROUP BY GROUPING SETS ((product_id),())
ORDER BY GROUPING(product_id),product_id;

SELECT p.run_id,r.target_date,p.product_id,p.raw,p.nonnegative,p.units,
       p.on_hand_qty,p.reserved_qty,p.reorder_point AS safety,p.suggested_qty,p.snapshot_at
FROM dbo.prediction_result p JOIN dbo.prediction_run r ON r.run_id=p.run_id
WHERE p.run_id=@run_id ORDER BY p.product_id;

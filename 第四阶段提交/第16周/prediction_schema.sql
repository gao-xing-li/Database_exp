-- 在第四阶段受检开发库中通过 dev_db.py install 16 一次性安装，由驱动管理 DDL 事务。
IF @@TRANCOUNT = 0 OR LEFT(DB_NAME(), LEN(N'AnimeGoodsStoreDB_Week6_Stage4_')) <> N'AnimeGoodsStoreDB_Week6_Stage4_'
    THROW 54600, N'请用第四阶段安装入口及独立副本。', 1;
IF OBJECT_ID(N'dbo.prediction_run') IS NOT NULL OR OBJECT_ID(N'dbo.prediction_result') IS NOT NULL
   OR OBJECT_ID(N'dbo.prediction_evaluation') IS NOT NULL OR OBJECT_ID(N'dbo.Stage4PublishPrediction') IS NOT NULL
    THROW 54601, N'预测对象已经存在。请核对已安装版本，勿重复安装或覆盖已有结果。', 1;

CREATE TABLE dbo.prediction_run (
    run_id bigint IDENTITY PRIMARY KEY,
    target_date date NOT NULL,
    dataset_version varchar(32) NOT NULL,
    model_name varchar(64) NOT NULL,
    model_version varchar(64) NOT NULL,
    feature_version varchar(32) NOT NULL,
    history_start date NOT NULL,
    history_end date NOT NULL,
    train_end date NOT NULL,
    started_at datetime2(7) NOT NULL DEFAULT SYSDATETIME(),
    status varchar(10) NOT NULL,
    finished_at datetime2(7) NULL,
    error_message nvarchar(1000) NULL,
    train_rows int NULL,
    refit_rows int NULL,
    input_digest char(64) NULL,
    dependencies nvarchar(1000) NULL,
    CONSTRAINT UQ_prediction_run_day UNIQUE (run_id, target_date),
    CONSTRAINT CK_prediction_dates CHECK (
        history_start <= train_end AND train_end < history_end
        AND (finished_at IS NULL OR finished_at >= started_at)
    ),
    CONSTRAINT CK_prediction_status CHECK (
        (status = 'RUNNING' AND finished_at IS NULL AND error_message IS NULL)
        OR (status = 'FAILED' AND finished_at IS NOT NULL AND error_message IS NOT NULL
            AND LEN(LTRIM(error_message)) > 0)
        OR (status = 'SUCCESS' AND finished_at IS NOT NULL AND error_message IS NULL
            AND DATEDIFF(day,history_end,target_date) = 1
            AND train_rows IS NOT NULL AND train_rows = 390
            AND refit_rows IS NOT NULL AND refit_rows = 498
            AND input_digest IS NOT NULL AND LEN(input_digest) = 64
            AND dependencies IS NOT NULL AND LEN(LTRIM(dependencies)) > 0)
    )
);

CREATE TABLE dbo.prediction_evaluation (
    run_id bigint NOT NULL REFERENCES dbo.prediction_run(run_id),
    product_id int NOT NULL REFERENCES dbo.Product(product_id),
    sale_date date NOT NULL,
    actual_qty int NOT NULL CHECK (actual_qty >= 0),
    raw decimal(19,8) NOT NULL,
    nonnegative decimal(19,8) NOT NULL,
    baseline_mean7 decimal(19,8) NOT NULL CHECK (baseline_mean7 >= 0),
    lag1 int NOT NULL CHECK (lag1 >= 0),
    PRIMARY KEY (run_id, product_id, sale_date),
    CHECK (nonnegative = CASE WHEN raw < 0 THEN 0 ELSE raw END)
);

CREATE TABLE dbo.prediction_result (
    run_id bigint NOT NULL REFERENCES dbo.prediction_run(run_id),
    product_id int NOT NULL REFERENCES dbo.Product(product_id),
    raw decimal(19,8) NOT NULL,
    nonnegative decimal(19,8) NOT NULL,
    units int NOT NULL,
    on_hand_qty int NOT NULL CHECK (on_hand_qty >= 0),
    reserved_qty int NOT NULL CHECK (reserved_qty >= 0),
    reorder_point int NOT NULL CHECK (reorder_point >= 0),
    suggested_qty int NOT NULL CHECK (suggested_qty >= 0),
    snapshot_at datetime2(7) NOT NULL DEFAULT SYSDATETIME(),
    PRIMARY KEY (run_id, product_id),
    CHECK (nonnegative = CASE WHEN raw < 0 THEN 0 ELSE raw END AND units = CEILING(nonnegative)),
    CHECK (suggested_qty = CASE WHEN CONVERT(bigint, units) + reorder_point + reserved_qty > on_hand_qty
          THEN CONVERT(bigint, units) + reorder_point + reserved_qty - on_hand_qty ELSE 0 END)
);
GO

-- 仅在持有发布锁、写入同一批的评估和结果之后调用。失败由调用者回滚后另记 FAILED。
CREATE PROCEDURE dbo.Stage4PublishPrediction
    @run_id bigint, @train_rows int, @refit_rows int, @digest char(64), @dependencies nvarchar(1000)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    IF @@TRANCOUNT <> 1 OR ISNULL(APPLOCK_MODE(N'public', N'Stage4Restock', N'Transaction'), N'') <> 'Exclusive'
        THROW 54610, N'发布需要持有第四阶段事务锁。', 1;

    -- 主键保证键不重复；数量相同且没有越界键，才能覆盖完整的 6 × 18 及 6 × 1。
    IF (SELECT COUNT(*) FROM dbo.prediction_evaluation WHERE run_id = @run_id) <> 108
       OR EXISTS (SELECT 1 FROM dbo.prediction_evaluation e
                  LEFT JOIN dbo.Stage4DailySales s ON e.product_id=s.product_id AND e.sale_date=s.sale_date
                  WHERE e.run_id = @run_id AND (e.product_id NOT BETWEEN 1 AND 6
                      OR e.sale_date NOT BETWEEN '20261206' AND '20261223'
                      OR s.sales_qty IS NULL OR e.actual_qty <> s.sales_qty))
        THROW 54611, N'回测键集合不完整或真实值与原表不符。', 1;
    IF (SELECT COUNT(*) FROM dbo.prediction_result WHERE run_id = @run_id) <> 6
       OR EXISTS (SELECT 1 FROM dbo.prediction_result r
                  JOIN dbo.Product p ON r.product_id=p.product_id
                  LEFT JOIN dbo.Inventory i ON r.product_id=i.product_id
                  WHERE r.run_id = @run_id AND (r.product_id NOT BETWEEN 1 AND 6 OR p.product_status <> 'ON_SALE'
                      OR i.product_id IS NULL OR r.on_hand_qty <> i.on_hand_qty
                      OR r.reserved_qty <> i.reserved_qty OR r.reorder_point <> i.reorder_point))
        THROW 54612, N'预测商品、在售状态或库存快照不符。', 1;

    UPDATE dbo.prediction_run
       SET status='SUCCESS', finished_at=SYSDATETIME(), train_rows=@train_rows, refit_rows=@refit_rows,
           input_digest=@digest, dependencies=@dependencies
     WHERE run_id=@run_id AND status='RUNNING' AND dataset_version='spot-20261223-v1'
       AND history_start='20260925' AND train_end='20261205' AND history_end='20261223'
       AND target_date='20261224';
    IF @@ROWCOUNT <> 1
        THROW 54613, N'运行状态或版本变化，禁止重复发布。', 1;
END;
GO

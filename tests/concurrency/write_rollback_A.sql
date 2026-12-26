-- 锁等待：订单回滚后补货 · 会话 A
-- 按 A侧交接.md 的顺序，选中一个标记及其下方语句，执行到下个标记前。
RAISERROR(N'请选中一个步骤执行。', 16, 1);
RETURN;

-- [order_hold]
-- A1 结账并持有库存锁。完成后暂停，切到 B1。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
BEGIN TRANSACTION;
EXEC dbo.CompleteSpotOrder 90013201,1;

-- [rollback]
-- A2 确认 B 正在等待后回滚。B 随后入库，P 最终为 15。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
ROLLBACK;

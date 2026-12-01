-- 反向锁序：A 持有 P，B 持有 Q · 会话 A
-- 按 A侧交接.md 的顺序，选中一个标记及其下方语句，执行到下个标记前。
RAISERROR(N'请选中一个步骤执行。', 16, 1);
RETURN;

-- [dead_first]
-- A1 以较低死锁优先级开事务，更新 P 后切到 B1。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
SET DEADLOCK_PRIORITY LOW;
BEGIN TRANSACTION;
UPDATE dbo.Inventory WITH (ROWLOCK) SET on_hand_qty=on_hand_qty-2 WHERE product_id=90001301;

-- [dead_second]
-- A2 B1 完成后请求 Q，等待时切到 B2。预期收到 1205 并被回滚。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
UPDATE dbo.Inventory WITH (ROWLOCK) SET on_hand_qty=on_hand_qty-1 WHERE product_id=90001302;

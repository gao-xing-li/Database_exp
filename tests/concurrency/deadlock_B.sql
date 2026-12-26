-- 反向锁序：A 持有 P，B 持有 Q · 会话 B
-- 按 A侧交接.md 的顺序，选中一个标记及其下方语句，执行到下个标记前。
RAISERROR(N'请选中一个步骤执行。', 16, 1);
RETURN;

-- [dead_first]
-- B1 A1 完成后更新 Q，保留事务，再切回 A2。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
BEGIN TRANSACTION;
UPDATE dbo.Inventory WITH (ROWLOCK) SET on_hand_qty=on_hand_qty+5 WHERE product_id=90001302;

-- [dead_second]
-- B2 观察到 A2 等待 Q 后请求 P。A 被回滚后，本段继续并提交。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
UPDATE dbo.Inventory WITH (ROWLOCK) SET on_hand_qty=on_hand_qty+5 WHERE product_id=90001301;
COMMIT;

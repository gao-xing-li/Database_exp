-- 可重复读：REPEATABLE READ 事务内两次读取 · 会话 A
-- 按 A侧交接.md 的顺序，选中一个标记及其下方语句，执行到下个标记前。
RAISERROR(N'请选中一个步骤执行。', 16, 1);
RETURN;

-- [read_repeatable]
-- A1 开事务，第一次读 P=10。随后切到 B1。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
SET TRANSACTION ISOLATION LEVEL REPEATABLE READ;
BEGIN TRANSACTION;
SELECT on_hand_qty FROM dbo.Inventory WHERE product_id=90001301;

-- [read_again]
-- A2 确认 B 等待后，在原事务中第二次读到 P=10。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
SELECT on_hand_qty FROM dbo.Inventory WHERE product_id=90001301;

-- [commit]
-- A3 提交释放读锁。B 随后入库，P 最终为 15。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
COMMIT;

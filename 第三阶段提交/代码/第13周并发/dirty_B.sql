-- 脏读：读取未提交的补货量 · 会话 B
-- 按 A侧交接.md 的顺序，选中一个标记及其下方语句，执行到下个标记前。
RAISERROR(N'请选中一个步骤执行。', 16, 1);
RETURN;

-- [dirty]
-- B1 在 A1 后读到 15。A2 回滚后，原样执行本段作为 B2，读到 10。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED;
SELECT on_hand_qty FROM dbo.Inventory WHERE product_id=90001301;

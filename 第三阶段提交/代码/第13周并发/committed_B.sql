-- 已提交读：与脏读对照 · 会话 B
-- 按 A侧交接.md 的顺序，选中一个标记及其下方语句，执行到下个标记前。
RAISERROR(N'请选中一个步骤执行。', 16, 1);
RETURN;

-- [committed]
-- B1 在 A1 后读取。RCSI 关则等 A2 回滚，RCSI 开则直接读到 10。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
SELECT on_hand_qty FROM dbo.Inventory WHERE product_id=90001301;

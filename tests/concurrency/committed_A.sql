-- 已提交读：与脏读对照 · 会话 A
-- 按 A侧交接.md 的顺序，选中一个标记及其下方语句，执行到下个标记前。
RAISERROR(N'请选中一个步骤执行。', 16, 1);
RETURN;

-- [receipt_hold]
-- A1 补货并保留外层事务。P 在 A 中为 15，切到 B1。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
BEGIN TRANSACTION;
EXEC dbo.ReceiveRestock 90013101,2;

-- [rollback]
-- A2 RCSI 关闭时等到 B 阻塞后回滚。RCSI 开启时等 B 读到 10 后回滚。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
ROLLBACK;

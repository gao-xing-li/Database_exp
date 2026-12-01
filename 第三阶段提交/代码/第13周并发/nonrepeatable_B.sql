-- 不可重复读：READ COMMITTED 事务内两次读取 · 会话 B
-- 按 A侧交接.md 的顺序，选中一个标记及其下方语句，执行到下个标记前。
RAISERROR(N'请选中一个步骤执行。', 16, 1);
RETURN;

-- [receipt]
-- B1 在 A1 后入库 5 件并提交，再切到 A2。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
EXEC dbo.ReceiveRestock 90013101,2;

-- 可重复读：REPEATABLE READ 事务内两次读取 · 会话 B
-- 按 A侧交接.md 的顺序，选中一个标记及其下方语句，执行到下个标记前。
RAISERROR(N'请选中一个步骤执行。', 16, 1);
RETURN;

-- [receipt]
-- B1 在 A1 后尝试入库。等待 A3 提交，随后完成入库。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
EXEC dbo.ReceiveRestock 90013101,2;

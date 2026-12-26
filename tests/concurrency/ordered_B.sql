-- 统一锁序：两笔业务均先锁 P 后锁 Q · 会话 B
-- 按 A侧交接.md 的顺序，选中一个标记及其下方语句，执行到下个标记前。
RAISERROR(N'请选中一个步骤执行。', 16, 1);
RETURN;

-- [receipt_pair]
-- B1 在 A1 后补货。等待 A2 释放 P，随后更新 P、Q 并提交。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
EXEC dbo.ReceiveRestock 90013102,2;

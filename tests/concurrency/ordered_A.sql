-- 统一锁序：两笔业务均先锁 P 后锁 Q · 会话 A
-- 按 A侧交接.md 的顺序，选中一个标记及其下方语句，执行到下个标记前。
RAISERROR(N'请选中一个步骤执行。', 16, 1);
RETURN;

-- [pair_hold]
-- A1 结账并保持外层事务。切到 B1。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
BEGIN TRANSACTION;
EXEC dbo.CompleteSpotOrder 90013202,1;

-- [commit]
-- A2 确认 B 等待后提交。两笔完成后 P=13、Q=10。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
COMMIT;

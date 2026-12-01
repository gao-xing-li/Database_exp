-- 同货争购：两单各买 6 件 P · 会话 B
-- 按 A侧交接.md 的顺序，选中一个标记及其下方语句，执行到下个标记前。
RAISERROR(N'请选中一个步骤执行。', 16, 1);
RETURN;

-- [race]
-- B1 在 A1 后结账。A2 提交后收到 53206，本单保持草稿。
IF DB_NAME() <> N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance'
BEGIN
    RAISERROR(N'请选择独立 A 验收库。', 16, 1);
    RETURN;
END;
EXEC dbo.CompleteSpotOrder 90013204,1;

-- 门店营业日历，包含下一预测日，但不为该日构造任何销量。
-- 国办发明电〔2025〕7号。周末按自然星期，调休工作日另列。
IF LEFT(DB_NAME(),LEN(N'AnimeGoodsStoreDB_Week6_Stage4_'))<>N'AnimeGoodsStoreDB_Week6_Stage4_'
    THROW 54140,N'请选择第四阶段副本。',1;
CREATE TABLE dbo.Stage4Calendar (
    sale_date date PRIMARY KEY, weekday_no int NOT NULL CHECK(weekday_no BETWEEN 1 AND 7),
    is_weekend bit NOT NULL, is_holiday bit NOT NULL, is_workday bit NOT NULL,
    holiday_name nvarchar(10) NOT NULL
);
WITH days AS (
    SELECT CONVERT(date,'20260925') AS d
    UNION ALL SELECT DATEADD(day,1,d) FROM days WHERE d<'20261224'
), labels AS (
    SELECT d, DATEDIFF(day,'19000101',d)%7+1 AS wd,
       CASE WHEN d BETWEEN '20260925' AND '20260927' THEN N'中秋节'
            WHEN d BETWEEN '20261001' AND '20261007' THEN N'国庆节'
            ELSE N'无' END AS holiday
    FROM days
)
INSERT dbo.Stage4Calendar
SELECT d,wd,IIF(wd>=6,1,0),IIF(holiday=N'无',0,1),
       IIF((wd<6 AND holiday=N'无') OR d='20261010',1,0),holiday
FROM labels;
GO

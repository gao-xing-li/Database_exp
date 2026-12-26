/* 第 17 周预测补货。使用已部署的原门店过程，业务时间与 SQL Server 真实时间分开。
   客户端须读完所有结果集。WebOrderRestock 与 ReceiveRestock 返回的中间行早于外层提交。 */
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
IF @@TRANCOUNT=0 OR OBJECT_ID('dbo.restock_day','U') IS NULL
    THROW 54730, N'请先在开发库安装事务中部署补货表。', 1;
GO

-- 仅第 17 周安装。旧过程仍能处理普通单。预测单只能由经过前置检查的过程更新。
-- 以实际执行身份区分调用链，调用者不能用参数、嵌套层数或会话标记声明已通过检查。
CREATE OR ALTER TRIGGER dbo.Stage4ProtectRequest ON dbo.WebRestockRequest
AFTER UPDATE AS
BEGIN
    SET NOCOUNT ON;
    IF USER_NAME()<>N'Stage4RestockWriter' AND EXISTS (
        SELECT 1 FROM inserted i JOIN dbo.restock_decision d ON d.request_id=i.request_id)
        THROW 54723, N'预测补货申请必须通过 Stage4Approve 审批或批零。', 1;
END;
GO
CREATE OR ALTER TRIGGER dbo.Stage4ProtectPurchase ON dbo.PurchaseOrder
AFTER UPDATE AS
BEGIN
    SET NOCOUNT ON;
    IF USER_NAME()<>N'Stage4RestockWriter' AND EXISTS (
        SELECT 1 FROM inserted i JOIN dbo.restock_decision d ON d.purchase_id=i.purchase_id)
        THROW 54724, N'预测采购单必须在结束采购后通过 Stage4Receive 验收。', 1;
END;
GO

-- 两个集合各有主键。限定键的范围并核对行数，即可排除缺少、重复和多余的键。
CREATE OR ALTER VIEW dbo.Stage4LatestPrediction AS
WITH valid AS (
    SELECT TOP (1) r.run_id,r.target_date,r.dataset_version,r.finished_at
    FROM dbo.restock_day d JOIN dbo.prediction_run r
      ON r.target_date=d.target_date AND r.dataset_version=d.dataset_version
    WHERE r.status='SUCCESS' AND r.finished_at IS NOT NULL
      AND r.history_start=DATEADD(day,-90,d.target_date) AND r.history_end=DATEADD(day,-1,d.target_date)
      AND r.train_end=DATEADD(day,-19,d.target_date) AND r.train_rows=390 AND r.refit_rows=498
      AND (SELECT COUNT_BIG(*) FROM dbo.prediction_result p WHERE p.run_id=r.run_id)=6
      AND NOT EXISTS (SELECT 1 FROM dbo.prediction_result p WHERE p.run_id=r.run_id AND p.product_id NOT BETWEEN 1 AND 6)
      AND (SELECT COUNT_BIG(*) FROM dbo.prediction_evaluation e WHERE e.run_id=r.run_id)=108
      AND NOT EXISTS (SELECT 1 FROM dbo.prediction_evaluation e WHERE e.run_id=r.run_id
                      AND (e.product_id NOT BETWEEN 1 AND 6 OR e.sale_date<=r.train_end OR e.sale_date>r.history_end))
    ORDER BY r.finished_at DESC,r.run_id DESC
)
SELECT v.run_id,v.target_date,v.dataset_version,v.finished_at,
       p.product_id,p.raw,p.nonnegative,p.units,p.on_hand_qty,p.reserved_qty,p.reorder_point,p.suggested_qty,p.snapshot_at
FROM valid v JOIN dbo.prediction_result p ON p.run_id=v.run_id;
GO

-- 追溯每款商品的实际入库只连接唯一成功反馈。失败尝试另查 restock_feedback。
CREATE OR ALTER VIEW dbo.Stage4RestockTrace AS
SELECT p.run_id,r.target_date,r.dataset_version,r.finished_at,p.product_id,s.product_code,
       p.raw,p.nonnegative,p.units,p.on_hand_qty,p.reserved_qty,p.reorder_point,p.suggested_qty,p.snapshot_at,
       d.state,d.request_id,d.requested_by,d.requested_at,q.proposed_qty,
       d.request_on_hand,d.request_reserved,d.request_reorder_point,d.request_timely,d.request_net,d.request_transit,
       d.decided_by,d.decided_at,d.approval_on_hand,d.approval_reserved,d.approval_reorder_point,
       d.approval_timely,d.approval_net,d.approval_transit,d.approval_issue,d.approved_qty,d.reason,d.transit_note,
       d.purchase_id,o.purchase_no,o.purchase_status,o.supplier_id,o.order_time,d.business_order_at,d.business_eta,
       i.ordered_qty,i.unit_cost,i.received_qty,o.received_time,o.received_by,
       f.feedback_id,f.status AS feedback_status,f.attempted_at,f.counted_qty,f.business_received_at,
       a.audit_id,a.before_on_hand,a.after_on_hand,a.before_reserved,a.after_reserved,a.on_hand_delta,a.changed_at
FROM dbo.prediction_result p
JOIN dbo.prediction_run r ON r.run_id=p.run_id
JOIN dbo.Product s ON s.product_id=p.product_id
LEFT JOIN dbo.restock_decision d ON d.run_id=p.run_id AND d.product_id=p.product_id
LEFT JOIN dbo.WebRestockRequest q ON q.request_id=d.request_id
LEFT JOIN dbo.PurchaseOrder o ON o.purchase_id=d.purchase_id
LEFT JOIN dbo.PurchaseOrderItem i ON i.purchase_id=o.purchase_id AND i.product_id=p.product_id
LEFT JOIN dbo.restock_feedback f ON f.purchase_id=d.purchase_id AND f.status='SUCCESS'
LEFT JOIN dbo.InventoryAudit a ON a.audit_id=f.audit_id;
GO

-- 仅在四个入口已经开始的短事务中调用。与第 16 周发布事务共用同一个库内锁。
CREATE OR ALTER PROCEDURE dbo.Stage4LockDay
    @actor int, @role nvarchar(50), @day date OUTPUT, @version varchar(32) OUTPUT, @closed_at datetime2(7) OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @rc int;
    EXEC @rc=sys.sp_getapplock @Resource=N'Stage4Restock', @LockMode='Exclusive',
        @LockOwner='Transaction', @LockTimeout=10000, @DbPrincipal='public';
    IF @rc<0 THROW 54701, N'未取得第四阶段业务锁，请核查事务状态。', 1;
    SELECT @day=target_date,@version=dataset_version,@closed_at=closed_at
    FROM dbo.restock_day WITH(UPDLOCK,HOLDLOCK);
    IF @@ROWCOUNT<>1 THROW 54702, N'缺少唯一业务日配置。', 1;
    EXEC dbo.WebCheckPresaleEmployee @actor,@role;
END;
GO

-- 在途明细按采购单和商品读取，不与一对多的尝试反馈连接。
-- 异常以 @issue 返回，让店长在资料不全时仍可批零关闭，不允许生成正量订单。
CREATE OR ALTER PROCEDURE dbo.Stage4Snapshot
    @day date,@product int,@units int,
    @status varchar(20) OUTPUT,@on_hand int OUTPUT,@reserved int OUTPUT,@point int OUTPUT,
    @timely bigint OUTPUT,@net int OUTPUT,@transit nvarchar(max) OUTPUT,@issue nvarchar(300) OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    SELECT @status=NULL,@on_hand=NULL,@reserved=NULL,@point=NULL,@timely=NULL,@net=NULL,@transit=NULL,@issue=NULL;
    DECLARE @start datetime2(7)=DATEADD(hour,7,CONVERT(datetime2(7),@day)),
            @cutoff datetime2(7)=DATEADD(hour,9,CONVERT(datetime2(7),@day)),@need bigint;
    DECLARE @lines TABLE (purchase_id int PRIMARY KEY, purchase_no varchar(20), ordered_qty int,
                          received_qty int, eta datetime2(7), category varchar(10));
    INSERT @lines(purchase_id,purchase_no,ordered_qty,received_qty,eta,category)
    SELECT o.purchase_id,o.purchase_no,i.ordered_qty,i.received_qty,t.eta,
           CASE WHEN t.eta IS NULL THEN 'UNKNOWN' WHEN t.eta<@start THEN 'OVERDUE'
                WHEN t.eta>@cutoff THEN 'LATE' ELSE 'TIMELY' END
    FROM dbo.PurchaseOrder o WITH(UPDLOCK,HOLDLOCK)
    JOIN dbo.PurchaseOrderItem i WITH(UPDLOCK,HOLDLOCK) ON i.purchase_id=o.purchase_id
    LEFT JOIN dbo.restock_decision d WITH(UPDLOCK,HOLDLOCK) ON d.purchase_id=o.purchase_id
    CROSS APPLY (VALUES(CASE WHEN d.purchase_id IS NULL THEN o.expected_arrival ELSE d.business_eta END)) t(eta)
    WHERE o.purchase_type='RESTOCK' AND o.purchase_status='ORDERED' AND o.received_time IS NULL
      AND i.product_id=@product;

    -- 空在途清单也必须是一份有效的 JSON 快照。
    SELECT @transit=ISNULL((SELECT purchase_id,purchase_no,category,ordered_qty,eta
                     FROM @lines ORDER BY purchase_no,purchase_id FOR JSON PATH,INCLUDE_NULL_VALUES),N'[]');
    IF EXISTS (SELECT 1 FROM @lines WHERE received_qty<>0 OR ordered_qty<=0)
    BEGIN
        SET @issue=N'在途明细存在非正订购量或已有实收。';
        RETURN;
    END;
    SELECT @timely=COALESCE(SUM(CONVERT(bigint,ordered_qty)),0) FROM @lines WHERE category='TIMELY';
    SELECT @status=product_status FROM dbo.Product WITH(UPDLOCK,HOLDLOCK) WHERE product_id=@product;
    SELECT @on_hand=on_hand_qty,@reserved=reserved_qty,@point=reorder_point
    FROM dbo.Inventory WITH(UPDLOCK,HOLDLOCK) WHERE product_id=@product;
    IF @status IS NULL OR @on_hand IS NULL OR @units IS NULL
    BEGIN
        SET @issue=N'缺少商品、库存档案或预测件数。';
        RETURN;
    END;
    SET @need=CONVERT(bigint,@units)+@point+@reserved-@on_hand-@timely;
    IF @need>2147483647 SET @issue=N'现场需求超出 int 范围。';
    ELSE SET @net=IIF(@need>0,@need,0);
END;
GO

-- 去除首尾空白，保留正文及其中的分隔符。普通 TRIM 默认只去半角空格。
CREATE OR ALTER FUNCTION dbo.Stage4TrimNote(@note nvarchar(max))
RETURNS nvarchar(max)
AS
BEGIN
    DECLARE @spaces nvarchar(32)=N' '+NCHAR(9)+NCHAR(10)+NCHAR(11)+NCHAR(12)+NCHAR(13)
        +NCHAR(160)+NCHAR(12288)+NCHAR(8203)+NCHAR(65279);
    RETURN NULLIF(TRIM(@spaces FROM @note), N'');
END;
GO

-- 批正量前，每张逾期或未知 ETA 的采购单都要有一条明确的核实依据。
-- 示例 [{"purchase_id":2,"conclusion":"NOT_IN_TIME","evidence":"电话确认开店前不能到货"}]
CREATE OR ALTER PROCEDURE dbo.Stage4CheckTransit @transit nvarchar(max),@note nvarchar(max)
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @missing TABLE (id int PRIMARY KEY);
    INSERT @missing SELECT purchase_id FROM OPENJSON(@transit)
        WITH(purchase_id int,category varchar(10)) WHERE category IN ('OVERDUE','UNKNOWN');
    IF @note IS NULL AND NOT EXISTS(SELECT 1 FROM @missing) RETURN;
    IF @note IS NULL OR ISJSON(@note)<>1 OR LEFT(LTRIM(@note),1)<>N'['
        THROW 54714, N'请按单号提交逾期及无预计到货时间采购单的核实数组。', 1;
    IF EXISTS (SELECT 1 FROM OPENJSON(@note) WHERE [type]<>5)
        THROW 54714, N'每一条核实结论均应为 JSON 对象。', 1;
    DECLARE @notes TABLE (id int, conclusion nvarchar(4000), evidence nvarchar(4000));
    INSERT @notes
    SELECT TRY_CONVERT(int,JSON_VALUE([value],'$.purchase_id')),
           JSON_VALUE([value],'$.conclusion'),JSON_VALUE([value],'$.evidence')
    FROM OPENJSON(@note);
    IF EXISTS (SELECT 1 FROM @notes WHERE id IS NULL OR conclusion IS NULL OR conclusion<>N'NOT_IN_TIME'
               OR dbo.Stage4TrimNote(evidence) IS NULL)
       OR EXISTS (SELECT id FROM @notes GROUP BY id HAVING COUNT(*)>1)
       OR EXISTS (SELECT id FROM @missing EXCEPT SELECT id FROM @notes)
       OR EXISTS (SELECT id FROM @notes EXCEPT SELECT id FROM @missing)
        THROW 54714, N'每张异常在途单须逐一确认开店前不能到货并留下依据，不得重复、遗漏或混入其他单。', 1;
END;
GO

CREATE OR ALTER PROCEDURE dbo.Stage4Propose
    @day date,@version varchar(128),@warehouse_actor int
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT OFF;
    IF @@TRANCOUNT<>0 THROW 54700, N'请在独立会话发起申请。', 1;
    SET IMPLICIT_TRANSACTIONS OFF;
    SET XACT_ABORT ON;
    DECLARE @target date,@dataset varchar(32),@closed datetime2(7),@run bigint,
            @product int=1,@units int,@pending int,@prior int,@reason nvarchar(500),@request int,
            @status varchar(20),@on_hand int,@reserved int,@point int,@timely bigint,@net int,
            @transit nvarchar(max),@issue nvarchar(300);
    DECLARE @keys TABLE (product_id int PRIMARY KEY,request_id int);
    DECLARE @conflicts TABLE (product_id int PRIMARY KEY,request_id int,net int,transit nvarchar(max));
    BEGIN TRY
        BEGIN TRANSACTION;
        EXEC dbo.Stage4LockDay @warehouse_actor,N'库存管理员',@target OUTPUT,@dataset OUTPUT,@closed OUTPUT;
        IF @day IS NULL OR @day<>@target OR @version IS NULL OR @version<>@dataset
            THROW 54702, N'补货日期或数据版本与实验日不符。', 1;
        IF @closed IS NOT NULL THROW 54703, N'当日采购已结束。', 1;
        SELECT TOP (1) @run=run_id FROM dbo.Stage4LatestPrediction;
        IF @run IS NULL THROW 54704, N'无完整、有效且成功的预测批次。', 1;

        -- 当前批次已作决定的商品原样返回；此前被其他未决申请挡住的商品可以补提。
        WHILE @product<=6
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM dbo.restock_decision WITH(UPDLOCK,HOLDLOCK)
                           WHERE run_id=@run AND product_id=@product)
            BEGIN
                SELECT @reason=NULL,@prior=NULL,@request=NULL,@pending=NULL;
                SELECT @units=units FROM dbo.prediction_result WITH(UPDLOCK,HOLDLOCK)
                WHERE run_id=@run AND product_id=@product;
                SELECT @prior=purchase_id FROM dbo.restock_decision WITH(UPDLOCK,HOLDLOCK)
                WHERE target_date=@day AND product_id=@product AND purchase_id IS NOT NULL;
                SELECT @pending=MIN(request_id) FROM dbo.WebRestockRequest WITH(UPDLOCK,HOLDLOCK)
                WHERE product_id=@product AND decided_by IS NULL;
                EXEC dbo.Stage4Snapshot @day,@product,@units,@status OUTPUT,@on_hand OUTPUT,@reserved OUTPUT,
                     @point OUTPUT,@timely OUTPUT,@net OUTPUT,@transit OUTPUT,@issue OUTPUT;
                IF @issue IS NOT NULL THROW 54705, @issue, 1;

                IF @prior IS NOT NULL SET @reason=CONCAT(N'当天已生成预测采购单 ',@prior);
                ELSE IF @status<>'ON_SALE' SET @reason=N'商品已下架。';
                ELSE IF @pending IS NOT NULL
                BEGIN
                    INSERT @conflicts VALUES(@product,@pending,@net,@transit);
                    SET @product+=1;
                    CONTINUE;
                END;
                ELSE IF @net=0 SET @reason=N'首次决定时库存及有效在途已满足需求。如有盘亏，请先发布新批再申请。';
                ELSE
                BEGIN
                    INSERT dbo.WebRestockRequest(product_id,proposed_qty,requested_by)
                    OUTPUT inserted.product_id,inserted.request_id INTO @keys
                    VALUES(@product,@net,@warehouse_actor);
                    SELECT @request=request_id FROM @keys WHERE product_id=@product;
                END;
                INSERT dbo.restock_decision(run_id,product_id,target_date,state,request_id,requested_by,requested_at,
                    request_on_hand,request_reserved,request_reorder_point,request_timely,request_net,request_transit,reason)
                VALUES(@run,@product,@day,IIF(@request IS NULL,'SKIPPED','PENDING'),@request,@warehouse_actor,SYSDATETIME(),
                    @on_hand,@reserved,@point,@timely,@net,@transit,@reason);
            END;
            SET @product+=1;
        END;
        SELECT p.run_id,p.product_id,p.units,p.suggested_qty,COALESCE(d.request_net,c.net) AS request_net,
               COALESCE(d.request_transit,c.transit) AS request_transit,
               COALESCE(d.state,'CONFLICT') AS state,d.request_id,c.request_id AS conflicting_request_id,d.reason
        INTO #stage4_proposals
        FROM dbo.prediction_result p
        LEFT JOIN dbo.restock_decision d ON d.run_id=p.run_id AND d.product_id=p.product_id
        LEFT JOIN @conflicts c ON c.product_id=p.product_id
        WHERE p.run_id=@run;
        COMMIT;
        SELECT * FROM #stage4_proposals ORDER BY product_id;
    END TRY
    BEGIN CATCH
        IF XACT_STATE()<>0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO

CREATE OR ALTER PROCEDURE dbo.Stage4Approve
    @request_id int,@manager_actor int,@approved_qty decimal(38,18),
    @supplier_id int=NULL,@unit_cost decimal(38,18)=NULL,
    @reason nvarchar(max)=NULL,@transit_note nvarchar(max)=NULL
WITH EXECUTE AS 'Stage4RestockWriter'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT OFF;
    IF @@TRANCOUNT<>0 THROW 54700, N'请在独立会话进行采购审批。', 1;
    SET IMPLICIT_TRANSACTIONS OFF;
    SET XACT_ABORT ON;
    DECLARE @day date,@version varchar(32),@closed datetime2(7),@run bigint,@product int,@purchase int,
            @units int,@suggested int,@request_net int,@requester int,@qty int,@new_state varchar(10),
            @status varchar(20),@on_hand int,@reserved int,@point int,@timely bigint,@net int,
            @transit nvarchar(max),@issue nvarchar(300);
    BEGIN TRY
        BEGIN TRANSACTION;
        EXEC dbo.Stage4LockDay @manager_actor,N'店长/管理员',@day OUTPUT,@version OUTPUT,@closed OUTPUT;
        IF @closed IS NOT NULL THROW 54703, N'当日采购已结束。', 1;
        SELECT @run=d.run_id,@product=d.product_id,@units=p.units,@suggested=p.suggested_qty,
               @request_net=d.request_net,@requester=d.requested_by
        FROM dbo.restock_decision d WITH(UPDLOCK,HOLDLOCK)
        JOIN dbo.prediction_result p WITH(UPDLOCK,HOLDLOCK) ON p.run_id=d.run_id AND p.product_id=d.product_id
        JOIN dbo.prediction_run r ON r.run_id=p.run_id
        WHERE d.request_id=@request_id AND d.state='PENDING' AND d.target_date=@day AND r.dataset_version=@version;
        IF @run IS NULL OR NOT EXISTS (
            SELECT 1 FROM dbo.WebRestockRequest WITH(UPDLOCK,HOLDLOCK)
            WHERE request_id=@request_id AND decided_by IS NULL AND purchase_id IS NULL
              AND product_id=@product AND requested_by=@requester AND proposed_qty=@request_net)
            THROW 54706, N'未找到一致的未决预测申请，可能已完成审批。', 1;
        IF @approved_qty IS NULL OR @approved_qty NOT BETWEEN 0 AND 2147483647 OR @approved_qty<>FLOOR(@approved_qty)
            THROW 54707, N'批准量应为非负整数，且不能超过 int 上限。', 1;
        SET @qty=CONVERT(int,@approved_qty);
        SET @reason=dbo.Stage4TrimNote(@reason);
        IF DATALENGTH(@reason)>1000 THROW 54713, N'审批原因最多 500 个字符。', 1;
        IF @qty>0
        BEGIN
            IF NOT EXISTS(SELECT 1 FROM dbo.Stage4LatestPrediction WHERE run_id=@run AND product_id=@product)
                THROW 54708, N'当前申请已不属于最新有效批次，请批零关闭后重新申请。', 1;
            IF EXISTS(SELECT 1 FROM dbo.restock_decision WITH(UPDLOCK,HOLDLOCK)
                      WHERE target_date=@day AND product_id=@product AND purchase_id IS NOT NULL)
               OR EXISTS(SELECT 1 FROM dbo.WebRestockRequest WITH(UPDLOCK,HOLDLOCK)
                         WHERE product_id=@product AND request_id<>@request_id AND decided_by IS NULL)
                THROW 54710, N'同日同款已有采购单或该款有其他未决申请。', 1;
        END;
        EXEC dbo.Stage4Snapshot @day,@product,@units,@status OUTPUT,@on_hand OUTPUT,@reserved OUTPUT,
             @point OUTPUT,@timely OUTPUT,@net OUTPUT,@transit OUTPUT,@issue OUTPUT;

        IF @qty=0
        BEGIN
            IF @reason IS NULL THROW 54713, N'批零时必须说明不采购原因。', 1;
            SET @new_state='DECLINED';
            SET @transit_note=NULL;
            UPDATE dbo.WebRestockRequest SET decided_by=@manager_actor
            WHERE request_id=@request_id AND decided_by IS NULL AND purchase_id IS NULL;
            IF @@ROWCOUNT<>1 THROW 54706, N'未能关闭原申请。', 1;
        END
        ELSE
        BEGIN
            IF @issue IS NOT NULL THROW 54705, @issue, 1;
            IF @status<>'ON_SALE' THROW 54709, N'已下架商品不能批准采购。', 1;
            IF @net=0 THROW 54711, N'已无现场净需求，请批零结案。', 1;
            -- 同一事务中已锁定实存。此处阻止下单时就不可能整单入库的数量。
            IF CONVERT(bigint,@on_hand)+@qty>2147483647
                THROW 54725, N'当前实存加批准量超出库存容量，请减少批准量。', 1;
            IF @unit_cost IS NULL OR @unit_cost<=0 OR @unit_cost>99999999.99 OR @unit_cost<>ROUND(@unit_cost,2)
               OR NOT EXISTS (SELECT 1 FROM dbo.Supplier WITH(UPDLOCK,HOLDLOCK)
                              WHERE supplier_id=@supplier_id AND supplier_status='ACTIVE')
                THROW 54712, N'需指定有效供应商和不超过两位小数的正采购单价。', 1;
            IF (@qty<>@net OR @qty<>@suggested) AND @reason IS NULL
                THROW 54713, N'批准量与审批净需求或原建议不一致，必须说明原因。', 1;
            EXEC dbo.Stage4CheckTransit @transit,@transit_note;
            SET @new_state='ORDERED';
            EXEC dbo.WebOrderRestock @request_id,@qty,@supplier_id,@unit_cost,@manager_actor;
            SELECT @purchase=purchase_id FROM dbo.WebRestockRequest
            WHERE request_id=@request_id AND decided_by=@manager_actor;
            IF @purchase IS NULL OR NOT EXISTS (
                SELECT 1 FROM dbo.PurchaseOrder o JOIN dbo.PurchaseOrderItem i ON i.purchase_id=o.purchase_id
                WHERE o.purchase_id=@purchase AND o.purchase_type='RESTOCK' AND o.purchase_status='ORDERED'
                  AND o.supplier_id=@supplier_id AND i.product_id=@product AND i.ordered_qty=@qty
                  AND i.unit_cost=@unit_cost AND i.received_qty=0)
               OR (SELECT COUNT(*) FROM dbo.PurchaseOrderItem WHERE purchase_id=@purchase)<>1
                THROW 54706, N'采购单与批准的申请不一致。', 1;
        END;
        UPDATE dbo.restock_decision
        SET state=@new_state,decided_by=@manager_actor,decided_at=SYSDATETIME(),approved_qty=@qty,
            reason=@reason,transit_note=@transit_note,purchase_id=@purchase,
            business_order_at=CASE WHEN @qty>0 THEN DATEADD(hour,7,CONVERT(datetime2(7),@day)) END,
            business_eta=CASE WHEN @qty>0 THEN DATEADD(hour,9,CONVERT(datetime2(7),@day)) END,
            approval_on_hand=@on_hand,approval_reserved=@reserved,approval_reorder_point=@point,
            approval_timely=@timely,approval_net=@net,approval_transit=@transit,approval_issue=@issue
        WHERE request_id=@request_id AND state='PENDING';
        IF @@ROWCOUNT<>1 THROW 54706, N'未能保存采购决定。', 1;
        COMMIT;
        SELECT @run AS run_id,@product AS product_id,@request_id AS request_id,@new_state AS state,
               @suggested AS suggested_qty,@net AS approval_net,@qty AS approved_qty,@purchase AS purchase_id;
    END TRY
    BEGIN CATCH
        IF XACT_STATE()<>0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO

CREATE OR ALTER PROCEDURE dbo.Stage4ClosePurchasing @day date,@manager_actor int
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT OFF;
    IF @@TRANCOUNT<>0 THROW 54700, N'请在独立会话结束采购。', 1;
    SET IMPLICIT_TRANSACTIONS OFF;
    SET XACT_ABORT ON;
    DECLARE @target date,@version varchar(32),@closed datetime2(7),@ids nvarchar(max),@message nvarchar(2048);
    BEGIN TRY
        BEGIN TRANSACTION;
        EXEC dbo.Stage4LockDay @manager_actor,N'店长/管理员',@target OUTPUT,@version OUTPUT,@closed OUTPUT;
        IF @day IS NULL OR @day<>@target THROW 54702, N'结束采购的日期与实验日不符。', 1;
        IF @closed IS NULL
        BEGIN
            SELECT @ids=STRING_AGG(CONVERT(nvarchar(max),request_id),N',') WITHIN GROUP (ORDER BY request_id)
            FROM dbo.restock_decision WITH(UPDLOCK,HOLDLOCK) WHERE target_date=@day AND state='PENDING';
            IF @ids IS NOT NULL
            BEGIN
                SET @message=CONCAT(N'尚有未决申请，不能结束采购。申请号 ',@ids);
                THROW 54715, @message, 1;
            END;
            UPDATE dbo.restock_day SET closed_by=@manager_actor,closed_at=SYSDATETIME()
            WHERE target_date=@day AND closed_at IS NULL;
        END;
        COMMIT;
        SELECT target_date,dataset_version,closed_at,closed_by FROM dbo.restock_day WHERE target_date=@day;
    END TRY
    BEGIN CATCH
        IF XACT_STATE()<>0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO

CREATE OR ALTER PROCEDURE dbo.Stage4Receive
    @purchase_id int,@product_id int,@counted_qty decimal(38,18),@warehouse_actor int
WITH EXECUTE AS 'Stage4RestockWriter'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT OFF;
    IF @@TRANCOUNT<>0 THROW 54700, N'请在独立会话验收采购单。', 1;
    SET IMPLICIT_TRANSACTIONS OFF;
    SET XACT_ABORT ON;
    DECLARE @day date,@version varchar(32),@closed datetime2(7),@attempted datetime2(7)=SYSDATETIME(),
            @run bigint,@product int,@request int,@manager int,@approved int,@units int,@suggested int,
            @before int,@reserved int,@audit bigint,@feedback bigint,@received_at datetime2(7);
    BEGIN TRY
        BEGIN TRANSACTION;
        EXEC dbo.Stage4LockDay @warehouse_actor,N'库存管理员',@day OUTPUT,@version OUTPUT,@closed OUTPUT;
        IF @closed IS NULL THROW 54716, N'店长结束采购后方可验收。', 1;
        -- 以已下单时的固定批次追溯，绝不改挂更新的预测批次。
        SELECT @run=d.run_id,@product=d.product_id,@request=d.request_id,@manager=d.decided_by,
               @approved=d.approved_qty,@units=p.units,@suggested=p.suggested_qty
        FROM dbo.restock_decision d WITH(UPDLOCK,HOLDLOCK)
        JOIN dbo.prediction_result p ON p.run_id=d.run_id AND p.product_id=d.product_id
        JOIN dbo.prediction_run r ON r.run_id=d.run_id
        WHERE d.purchase_id=@purchase_id AND d.state='ORDERED' AND d.target_date=@day
          AND r.dataset_version=@version AND r.status='SUCCESS';
        IF @run IS NULL OR NOT EXISTS (
            SELECT 1 FROM dbo.WebRestockRequest WITH(UPDLOCK,HOLDLOCK)
            WHERE request_id=@request AND product_id=@product AND purchase_id=@purchase_id AND decided_by=@manager)
            THROW 54717, N'未找到与采购单一致的预测和已批准申请。', 1;
        IF @product_id IS NULL OR @product_id<>@product
            THROW 54718, N'实收商品与采购单不符。', 1;
        IF NOT EXISTS (SELECT 1 FROM dbo.PurchaseOrder WITH(UPDLOCK,HOLDLOCK)
                       WHERE purchase_id=@purchase_id AND purchase_type='RESTOCK' AND purchase_status='ORDERED'
                         AND received_time IS NULL AND received_by IS NULL AND created_by=@manager)
           OR EXISTS (SELECT 1 FROM dbo.restock_feedback WHERE purchase_id=@purchase_id AND status='SUCCESS')
            THROW 54719, N'采购单已验收或状态不允许验收。', 1;
        IF @counted_qty IS NULL OR @counted_qty<=0 OR @counted_qty<>@approved
           OR (SELECT COUNT(*) FROM dbo.PurchaseOrderItem WITH(UPDLOCK,HOLDLOCK) WHERE purchase_id=@purchase_id)<>1
           OR NOT EXISTS (SELECT 1 FROM dbo.PurchaseOrderItem WITH(UPDLOCK,HOLDLOCK)
                          WHERE purchase_id=@purchase_id AND product_id=@product AND ordered_qty=@approved AND received_qty=0)
            THROW 54720, N'只允许单品整单验收，实点件数须与批准量和订购量相同。', 1;
        IF NOT EXISTS (SELECT 1 FROM dbo.Product WITH(UPDLOCK,HOLDLOCK) WHERE product_id=@product)
            THROW 54721, N'商品不存在。', 1;
        SELECT @before=on_hand_qty,@reserved=reserved_qty FROM dbo.Inventory WITH(UPDLOCK,HOLDLOCK)
        WHERE product_id=@product;
        IF @before IS NULL THROW 54721, N'缺少原有库存档案。', 1;
        IF EXISTS (SELECT 1 FROM dbo.InventoryAudit WITH(UPDLOCK,HOLDLOCK)
                   WHERE business_type='RESTOCK' AND source_id=@purchase_id)
            THROW 54722, N'该单已有库存流水，请先核账。', 1;

        -- 原事务负责全部库存更新、触发器审计、单头与明细变更。外层只验账和登记反馈。
        EXEC dbo.ReceiveRestock @purchase_id,@warehouse_actor;
        SELECT @audit=audit_id FROM dbo.InventoryAudit
        WHERE business_type='RESTOCK' AND source_id=@purchase_id AND product_id=@product
          AND operation_type='U' AND employee_id=@warehouse_actor
          AND before_on_hand=@before AND on_hand_delta=@approved
          AND before_reserved=@reserved AND after_reserved=@reserved;
        SELECT @received_at=received_time FROM dbo.PurchaseOrder
        WHERE purchase_id=@purchase_id AND purchase_status='RECEIVED' AND received_by=@warehouse_actor;
        IF @audit IS NULL OR @received_at IS NULL
           OR (SELECT COUNT(*) FROM dbo.InventoryAudit WHERE business_type='RESTOCK' AND source_id=@purchase_id)<>1
           OR NOT EXISTS (SELECT 1 FROM dbo.Inventory WHERE product_id=@product
                          AND on_hand_qty=CONVERT(bigint,@before)+@approved AND reserved_qty=@reserved)
           OR NOT EXISTS (SELECT 1 FROM dbo.PurchaseOrderItem WHERE purchase_id=@purchase_id
                          AND product_id=@product AND received_qty=@approved AND ordered_qty=@approved)
            THROW 54722, N'入库单据、库存或流水对账失败。', 1;

        INSERT dbo.restock_feedback(run_id,product_id,purchase_id,attempted_purchase_id,attempted_product_id,
            counted_qty,actor_id,attempted_at,status,received_qty,business_received_at,audit_id)
        VALUES(@run,@product,@purchase_id,@purchase_id,@product_id,@counted_qty,@warehouse_actor,@attempted,
               'SUCCESS',@approved,DATEADD(hour,9,CONVERT(datetime2(7),@day)),@audit);
        SET @feedback=CONVERT(bigint,SCOPE_IDENTITY());
        COMMIT;
    END TRY
    BEGIN CATCH
        DECLARE @error int=ERROR_NUMBER(),@message nvarchar(4000)=ERROR_MESSAGE(),@logging nvarchar(2048);
        IF XACT_STATE()<>0 ROLLBACK;
        -- 回滚后独立写入失败事实，不能使用错误输入的商品编号拼接真实外键。
        BEGIN TRY
            EXEC dbo.SetInventoryAuditContext;
            INSERT dbo.restock_feedback(run_id,product_id,purchase_id,attempted_purchase_id,attempted_product_id,
                counted_qty,actor_id,attempted_at,status,received_qty,error_number,error_message)
            SELECT d.run_id,d.product_id,d.purchase_id,@purchase_id,@product_id,
                   @counted_qty,@warehouse_actor,@attempted,'FAILED',0,@error,@message
            FROM (VALUES(@purchase_id)) attempt(id)
            LEFT JOIN dbo.restock_decision d ON d.purchase_id=attempt.id;
        END TRY
        BEGIN CATCH
            SET @logging=ERROR_MESSAGE();
            RAISERROR(N'失败反馈未能持久化，请保存原始错误及本地记录。%s',10,1,@logging) WITH NOWAIT;
        END CATCH;
        THROW;
    END CATCH;
    SELECT @run AS run_id,@product AS product_id,@purchase_id AS purchase_id,@units AS units,
           @suggested AS suggested_qty,@approved AS received_qty,@received_at AS received_time,
           @audit AS audit_id,@feedback AS feedback_id,'SUCCESS' AS status;
END;
GO

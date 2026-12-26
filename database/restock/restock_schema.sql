/* 第 17 周。由 dev_db.py 在已核对库名的安装事务中按 GO 分批运行。
   预留数量包含在缺口中。登记业务日只做一次，重复安装不能重开采购。 */
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_WARNINGS ON;
SET ANSI_PADDING ON;
SET ARITHABORT ON;
SET CONCAT_NULL_YIELDS_NULL ON;
SET NUMERIC_ROUNDABORT OFF;
IF @@TRANCOUNT = 0 OR LEFT(DB_NAME(),LEN(N'AnimeGoodsStoreDB_Week6_Stage4_')) <> N'AnimeGoodsStoreDB_Week6_Stage4_'
    THROW 54730, N'请通过开发库安装事务部署第 17 周。', 1;
IF OBJECT_ID('dbo.prediction_result','U') IS NULL OR OBJECT_ID('dbo.prediction_evaluation','U') IS NULL
   OR OBJECT_ID('dbo.prediction_run','U') IS NULL OR OBJECT_ID('dbo.WebRestockRequest','U') IS NULL
   OR OBJECT_ID('dbo.WebOrderRestock','P') IS NULL OR OBJECT_ID('dbo.ReceiveRestock','P') IS NULL
   OR OBJECT_ID('dbo.WebCheckPresaleEmployee','P') IS NULL OR OBJECT_ID('dbo.TR_Inventory_Audit','TR') IS NULL
    THROW 54731, N'缺少预测或原门店对象。请先核对第四阶段建库和第 16 周安装结果。', 1;

IF OBJECT_ID('dbo.restock_day','U') IS NULL
BEGIN
    CREATE TABLE dbo.restock_day (
        target_date date NOT NULL PRIMARY KEY,
        dataset_version varchar(32) NOT NULL,
        closed_at datetime2(7) NULL,
        closed_by int NULL REFERENCES dbo.Employee(employee_id),
        CONSTRAINT CK_RestockDay_Sample CHECK (target_date='20261224' AND dataset_version='spot-20261223-v1'),
        CONSTRAINT CK_RestockDay_Closed CHECK (
            (closed_at IS NULL AND closed_by IS NULL) OR (closed_at IS NOT NULL AND closed_by IS NOT NULL))
    );
    INSERT dbo.restock_day(target_date,dataset_version) VALUES('20261224','spot-20261223-v1');
END;
GO
IF NOT EXISTS (SELECT 1 FROM dbo.restock_day WHERE target_date='20261224' AND dataset_version='spot-20261223-v1')
   OR (SELECT COUNT(*) FROM dbo.restock_day) <> 1
   OR OBJECT_ID('dbo.CK_RestockDay_Closed','C') IS NULL
    THROW 54732, N'实验日配置与目标版本不符，请检查已有结构。', 1;

IF OBJECT_ID('dbo.restock_decision','U') IS NULL
BEGIN
    CREATE TABLE dbo.restock_decision (
        run_id bigint NOT NULL,
        product_id int NOT NULL,
        target_date date NOT NULL REFERENCES dbo.restock_day(target_date),
        state varchar(10) NOT NULL,
        request_id int NULL REFERENCES dbo.WebRestockRequest(request_id),
        requested_by int NOT NULL REFERENCES dbo.Employee(employee_id),
        requested_at datetime2(7) NOT NULL,
        request_on_hand int NOT NULL,
        request_reserved int NOT NULL,
        request_reorder_point int NOT NULL,
        request_timely bigint NOT NULL,
        request_net int NOT NULL,
        request_transit nvarchar(max) NOT NULL,
        decided_by int NULL REFERENCES dbo.Employee(employee_id),
        decided_at datetime2(7) NULL,
        approval_on_hand int NULL,
        approval_reserved int NULL,
        approval_reorder_point int NULL,
        approval_timely bigint NULL,
        approval_net int NULL,
        approval_transit nvarchar(max) NULL,
        approval_issue nvarchar(300) NULL,
        approved_qty int NULL,
        reason nvarchar(500) NULL,
        transit_note nvarchar(max) NULL,
        purchase_id int NULL,
        business_order_at datetime2(7) NULL,
        business_eta datetime2(7) NULL,
        PRIMARY KEY (run_id,product_id),
        UNIQUE (run_id,product_id,purchase_id),
        FOREIGN KEY (run_id,product_id) REFERENCES dbo.prediction_result(run_id,product_id),
        FOREIGN KEY (run_id,target_date) REFERENCES dbo.prediction_run(run_id,target_date),
        FOREIGN KEY (purchase_id,product_id) REFERENCES dbo.PurchaseOrderItem(purchase_id,product_id),
        CONSTRAINT CK_RestockDecision_Request CHECK (
            request_on_hand>=0 AND request_reserved>=0 AND request_reorder_point>=0
            AND request_timely>=0 AND request_net>=0 AND ISJSON(request_transit)=1
            AND (reason IS NULL OR LEN(LTRIM(RTRIM(reason)))>0)
            AND (transit_note IS NULL OR ISJSON(transit_note)=1)),
        CONSTRAINT CK_RestockDecision_State CHECK (
            (state='SKIPPED' AND request_id IS NULL AND approved_qty IS NULL AND reason IS NOT NULL)
            OR (state='PENDING' AND request_id IS NOT NULL AND request_net>0 AND approved_qty IS NULL AND reason IS NULL)
            OR (state='DECLINED' AND request_id IS NOT NULL AND request_net>0 AND approved_qty IS NOT NULL
                AND approved_qty=0 AND reason IS NOT NULL)
            OR (state='ORDERED' AND request_id IS NOT NULL AND request_net>0 AND approved_qty IS NOT NULL
                AND approved_qty>0 AND approval_net IS NOT NULL AND approval_net>0
                AND (approved_qty=approval_net OR reason IS NOT NULL))),
        CONSTRAINT CK_RestockDecision_Approval CHECK (
            (state IN ('SKIPPED','PENDING') AND decided_at IS NULL AND decided_by IS NULL
                AND approval_on_hand IS NULL AND approval_reserved IS NULL AND approval_reorder_point IS NULL
                AND approval_timely IS NULL AND approval_net IS NULL AND approval_transit IS NULL
                AND approval_issue IS NULL AND transit_note IS NULL)
            OR (state IN ('DECLINED','ORDERED') AND decided_at IS NOT NULL AND decided_by IS NOT NULL AND (
                (approval_issue IS NULL AND approval_on_hand IS NOT NULL AND approval_on_hand>=0
                    AND approval_reserved IS NOT NULL AND approval_reserved>=0
                    AND approval_reorder_point IS NOT NULL AND approval_reorder_point>=0
                    AND approval_timely IS NOT NULL AND approval_timely>=0 AND approval_net IS NOT NULL AND approval_net>=0
                    AND approval_transit IS NOT NULL AND ISJSON(approval_transit)=1)
                OR (state='DECLINED' AND approval_issue IS NOT NULL AND LEN(approval_issue)>0 AND approval_net IS NULL)))),
        CONSTRAINT CK_RestockDecision_Order CHECK (
            (state='ORDERED' AND purchase_id IS NOT NULL AND business_order_at IS NOT NULL AND business_eta IS NOT NULL
                AND business_order_at=DATEADD(hour,7,CONVERT(datetime2(7),target_date))
                AND business_eta=DATEADD(hour,9,CONVERT(datetime2(7),target_date)))
            OR (state<>'ORDERED' AND purchase_id IS NULL AND business_order_at IS NULL AND business_eta IS NULL))
    );
    CREATE UNIQUE INDEX UX_RestockDecision_Request ON dbo.restock_decision(request_id) WHERE request_id IS NOT NULL;
    CREATE UNIQUE INDEX UX_RestockDecision_Purchase ON dbo.restock_decision(purchase_id) WHERE purchase_id IS NOT NULL;
    CREATE UNIQUE INDEX UX_RestockDecision_Once ON dbo.restock_decision(target_date,product_id) WHERE purchase_id IS NOT NULL;
    CREATE UNIQUE INDEX UX_RestockDecision_Pending ON dbo.restock_decision(product_id) WHERE state='PENDING';
END;
GO
IF OBJECT_ID('dbo.restock_feedback','U') IS NULL
BEGIN
    CREATE TABLE dbo.restock_feedback (
        feedback_id bigint IDENTITY PRIMARY KEY,
        -- 真实关联与尝试参数分开。错品、无效员工和未知单据也要保留失败记录。
        run_id bigint NULL,
        product_id int NULL,
        purchase_id int NULL,
        attempted_purchase_id int NULL,
        attempted_product_id int NULL,
        counted_qty decimal(38,18) NULL,
        actor_id int NULL,
        attempted_at datetime2(7) NOT NULL,
        status varchar(7) NOT NULL,
        received_qty int NOT NULL,
        business_received_at datetime2(7) NULL,
        audit_id bigint NULL REFERENCES dbo.InventoryAudit(audit_id),
        error_number int NULL,
        error_message nvarchar(4000) NULL,
        FOREIGN KEY (run_id,product_id,purchase_id) REFERENCES dbo.restock_decision(run_id,product_id,purchase_id),
        CONSTRAINT CK_RestockFeedback_Link CHECK (
            (run_id IS NULL AND product_id IS NULL AND purchase_id IS NULL) OR
            (run_id IS NOT NULL AND product_id IS NOT NULL AND purchase_id IS NOT NULL
             AND attempted_purchase_id IS NOT NULL AND attempted_purchase_id=purchase_id))
    );
    CREATE UNIQUE INDEX UX_RestockFeedback_Success ON dbo.restock_feedback(purchase_id) WHERE status='SUCCESS';
    CREATE UNIQUE INDEX UX_RestockFeedback_Audit ON dbo.restock_feedback(audit_id) WHERE audit_id IS NOT NULL;
END;
GO
-- 兼容早期副本。拒收时也要能原样记录 8 位以外的小数，不能舍入成整件。
IF EXISTS (SELECT 1 FROM sys.columns WHERE object_id=OBJECT_ID('dbo.restock_feedback')
           AND name='counted_qty' AND precision=28 AND scale=8)
BEGIN
    ALTER TABLE dbo.restock_feedback DROP CONSTRAINT CK_RestockFeedback_Status;
    ALTER TABLE dbo.restock_feedback ALTER COLUMN counted_qty decimal(38,18) NULL;
END;
IF OBJECT_ID('dbo.CK_RestockFeedback_Status','C') IS NULL
    ALTER TABLE dbo.restock_feedback WITH CHECK ADD CONSTRAINT CK_RestockFeedback_Status CHECK (
            (status='SUCCESS' AND purchase_id IS NOT NULL AND actor_id IS NOT NULL
                AND attempted_product_id IS NOT NULL AND attempted_product_id=product_id
                AND received_qty>0 AND counted_qty IS NOT NULL AND counted_qty=received_qty
                AND business_received_at IS NOT NULL AND audit_id IS NOT NULL
                AND error_number IS NULL AND error_message IS NULL)
            OR (status='FAILED' AND received_qty=0 AND business_received_at IS NULL AND audit_id IS NULL
                AND error_number IS NOT NULL AND error_message IS NOT NULL AND LEN(error_message)>0));
GO
-- 仅作为两个外层过程的执行身份，由 SQL Server 在过程退出时自动还原。
-- 不绑定登录，不给 Web 角色授予模拟身份或直接写表权限。
IF DATABASE_PRINCIPAL_ID(N'Stage4RestockWriter') IS NULL
    CREATE USER Stage4RestockWriter WITHOUT LOGIN;
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name=N'Stage4RestockWriter'
               AND type='S' AND authentication_type=0)
    THROW 54734, N'预测补货执行身份必须是无登录的库内用户。', 1;
GO
IF OBJECT_ID('dbo.CK_RestockDecision_State','C') IS NULL OR OBJECT_ID('dbo.CK_RestockFeedback_Status','C') IS NULL
   OR EXISTS (
       SELECT 1 FROM (VALUES
            ('restock_decision','UX_RestockDecision_Request'),('restock_decision','UX_RestockDecision_Purchase'),
            ('restock_decision','UX_RestockDecision_Once'),('restock_decision','UX_RestockDecision_Pending'),
            ('restock_feedback','UX_RestockFeedback_Success'),('restock_feedback','UX_RestockFeedback_Audit')
       ) required_index(tab,idx)
       WHERE NOT EXISTS (SELECT 1 FROM sys.indexes i WHERE i.object_id=OBJECT_ID('dbo.'+tab)
                         AND i.name=idx AND i.is_unique=1 AND i.is_disabled=0 AND i.has_filter=1))
    THROW 54733, N'补货表或唯一性保护不完整，停止安装。', 1;
GO

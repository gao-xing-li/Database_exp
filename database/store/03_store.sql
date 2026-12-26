/* 门店资料维护与普通补货申请，复用原业务实体和采购状态。 */
IF OBJECT_ID('dbo.WebRestockRequest','U') IS NULL
    CREATE TABLE dbo.WebRestockRequest(
        request_id int IDENTITY PRIMARY KEY, product_id int NOT NULL REFERENCES dbo.Product,
        proposed_qty int NOT NULL CHECK(proposed_qty>0), requested_by int NOT NULL REFERENCES dbo.Employee,
        requested_at datetime2 NOT NULL DEFAULT SYSDATETIME(), purchase_id int NULL REFERENCES dbo.PurchaseOrder,
        decided_by int NULL REFERENCES dbo.Employee);
GO
CREATE OR ALTER PROCEDURE dbo.WebSaveMember @id int,@name nvarchar(50),@phone varchar(20),@status varchar(20),
    @username varchar(50)=NULL,@hash varchar(255)=NULL
AS
BEGIN
    SET XACT_ABORT ON;
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
    IF @id IS NULL
    BEGIN
        IF @username IS NULL OR @hash IS NULL THROW 53401,N'新会员需要登录账号。',1;
        SELECT @id=ISNULL(MAX(member_id),0)+1 FROM dbo.Member WITH(UPDLOCK,HOLDLOCK);
        INSERT dbo.Member(member_id,member_no,member_name,phone,member_status) VALUES(@id,CONCAT('WM',@id),@name,@phone,@status);
        INSERT dbo.WebUser(username,password_hash,role,member_id) VALUES(@username,@hash,'customer',@id);
    END
    ELSE BEGIN
        UPDATE dbo.Member SET member_name=@name,phone=@phone,member_status=@status WHERE member_id=@id;
        IF @@ROWCOUNT=0 THROW 53401,N'会员不存在。',1;
    END;
    COMMIT;
    SELECT @id AS member_id;
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebSaveSupplier @id int,@name nvarchar(100),@contact nvarchar(50),@phone varchar(20),@status varchar(20)
AS
BEGIN
    SET XACT_ABORT ON;
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
    IF @id IS NULL
    BEGIN
        SELECT @id=ISNULL(MAX(supplier_id),0)+1 FROM dbo.Supplier WITH(UPDLOCK,HOLDLOCK);
        INSERT dbo.Supplier(supplier_id,supplier_code,supplier_name,contact_name,phone,supplier_status)
        VALUES(@id,CONCAT('WS',@id),@name,@contact,@phone,@status);
    END
    ELSE BEGIN
        UPDATE dbo.Supplier SET supplier_name=@name,contact_name=@contact,phone=@phone,supplier_status=@status WHERE supplier_id=@id;
        IF @@ROWCOUNT=0 THROW 53401,N'供应商不存在。',1;
    END;
    COMMIT;
    SELECT @id AS supplier_id;
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebSaveEmployee @id int,@name nvarchar(50),@role int,@phone varchar(20),
    @status varchar(20),@actor int,@username varchar(50)=NULL,@hash varchar(255)=NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @login_role varchar(20);
    BEGIN TRANSACTION;
    SELECT @login_role=CASE role_name WHEN N'店长/管理员' THEN 'manager' WHEN N'销售/收银店员' THEN 'clerk'
        WHEN N'库存管理员' THEN 'inventory' END FROM dbo.BusinessRole WHERE role_id=@role;
    IF @login_role IS NULL OR (@actor=@id AND (@login_role<>'manager' OR @status<>'ACTIVE'))
        THROW 53401,N'不能停用本人或取消本人的店长职责。',1;
    IF @id IS NULL
    BEGIN
        IF @username IS NULL OR @hash IS NULL THROW 53401,N'新员工需要登录账号。',1;
        SELECT @id=ISNULL(MAX(employee_id),0)+1 FROM dbo.Employee WITH(UPDLOCK,HOLDLOCK);
        INSERT dbo.Employee(employee_id,employee_no,employee_name,role_id,phone,hire_date,employee_status)
        VALUES(@id,CONCAT('WE',@id),@name,@role,@phone,CONVERT(date,SYSDATETIME()),@status);
        INSERT dbo.WebUser(username,password_hash,role,employee_id) VALUES(@username,@hash,@login_role,@id);
    END
    ELSE BEGIN
        UPDATE dbo.Employee SET employee_name=@name,role_id=@role,phone=@phone,employee_status=@status WHERE employee_id=@id;
        IF @@ROWCOUNT=0 THROW 53401,N'员工不存在。',1;
        UPDATE dbo.WebUser SET role=@login_role WHERE employee_id=@id;
    END;
    COMMIT;
    SELECT @id AS employee_id;
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebRequestRestock @product int,@qty int,@actor int AS
BEGIN
    SET NOCOUNT ON;
    EXEC dbo.WebCheckPresaleEmployee @actor,N'库存管理员';
    INSERT dbo.WebRestockRequest(product_id,proposed_qty,requested_by) VALUES(@product,@qty,@actor);
    SELECT CONVERT(int,SCOPE_IDENTITY()) AS request_id;
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebOrderRestock @request int,@qty int,@supplier int,@cost decimal(10,2),@actor int AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    SET IMPLICIT_TRANSACTIONS OFF;
    DECLARE @product int,@id int,@own bit=IIF(@@TRANCOUNT=0,1,0);
    -- 独立调用时自行收尾。外层审批需等预测决策也写入后再一起提交。
    BEGIN TRY
        IF @own=1 BEGIN TRANSACTION;
        ELSE SAVE TRANSACTION WebOrderRestock;
        EXEC dbo.WebCheckPresaleEmployee @actor,N'店长/管理员';
        SELECT @product=product_id FROM dbo.WebRestockRequest WITH(UPDLOCK,HOLDLOCK) WHERE request_id=@request AND decided_by IS NULL;
        IF @product IS NULL OR @qty<0 OR @cost<=0 OR NOT EXISTS(SELECT 1 FROM dbo.Supplier WHERE supplier_id=@supplier AND supplier_status='ACTIVE')
            THROW 53402,N'核对待处理申请、供应商与数量。',1;
        IF @qty>0
        BEGIN
            SELECT @id=ISNULL(MAX(purchase_id),0)+1 FROM dbo.PurchaseOrder WITH(UPDLOCK,HOLDLOCK);
            INSERT dbo.PurchaseOrder(purchase_id,purchase_no,supplier_id,purchase_type,created_by,purchase_status)
            VALUES(@id,CONCAT('WSPO',@id),@supplier,'RESTOCK',@actor,'ORDERED');
            INSERT dbo.PurchaseOrderItem(purchase_id,product_id,ordered_qty,unit_cost) VALUES(@id,@product,@qty,@cost);
        END;
        UPDATE dbo.WebRestockRequest SET purchase_id=@id,decided_by=@actor WHERE request_id=@request;
        IF @own=1 COMMIT;
    END TRY
    BEGIN CATCH
        IF @own=1 AND XACT_STATE()<>0 ROLLBACK;
        ELSE IF @own=0 AND XACT_STATE()=1 ROLLBACK TRANSACTION WebOrderRestock;
        THROW;
    END CATCH;
    SELECT @id AS purchase_id;
END;
GO
CREATE OR ALTER PROCEDURE dbo.WebReceiveStoreOrder @id int,@actor int AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    EXEC dbo.WebCheckPresaleEmployee @actor,N'库存管理员';
    IF OBJECT_ID('dbo.ReceiveRestock','P') IS NOT NULL
    BEGIN
        EXEC dbo.ReceiveRestock @id,@actor;
        RETURN;
    END;
    DECLARE @product int,@qty int;
    BEGIN TRANSACTION;
    IF NOT EXISTS(SELECT 1 FROM dbo.PurchaseOrder WITH(UPDLOCK,HOLDLOCK) WHERE purchase_id=@id AND purchase_type='RESTOCK' AND purchase_status='ORDERED')
        THROW 53402,N'采购单已处理或状态错误。',1;
    IF NOT EXISTS(SELECT 1 FROM dbo.PurchaseOrderItem WHERE purchase_id=@id)
        OR EXISTS(SELECT 1 FROM dbo.PurchaseOrderItem WHERE purchase_id=@id AND received_qty<>0)
        THROW 53402,N'请核对整单明细。',1;
    DECLARE items CURSOR LOCAL FAST_FORWARD FOR SELECT product_id,ordered_qty FROM dbo.PurchaseOrderItem WHERE purchase_id=@id ORDER BY product_id;
    OPEN items;
    FETCH NEXT FROM items INTO @product,@qty;
    WHILE @@FETCH_STATUS=0
    BEGIN
        EXEC dbo.WebPresaleStock @product,@qty,0,'RESTOCK',@id,@actor;
        FETCH NEXT FROM items INTO @product,@qty;
    END;
    CLOSE items;
    DEALLOCATE items;
    UPDATE dbo.PurchaseOrderItem SET received_qty=ordered_qty WHERE purchase_id=@id;
    UPDATE dbo.PurchaseOrder SET received_by=@actor,received_time=SYSDATETIME(),purchase_status='RECEIVED' WHERE purchase_id=@id;
    COMMIT;
    SELECT @id AS purchase_id;
END;
GO
GRANT EXECUTE ON dbo.WebSaveMember TO web_manager,web_clerk;
GRANT EXECUTE ON dbo.WebSaveSupplier TO web_manager;
GRANT EXECUTE ON dbo.WebSaveEmployee TO web_manager;
GRANT EXECUTE ON dbo.WebRequestRestock TO web_inventory;
GRANT EXECUTE ON dbo.WebOrderRestock TO web_manager;
GRANT EXECUTE ON dbo.WebReceiveStoreOrder TO web_inventory;
GRANT SELECT ON dbo.Supplier TO web_manager;
GRANT SELECT ON dbo.Employee TO web_manager;
GRANT SELECT ON dbo.BusinessRole TO web_manager;
GRANT SELECT ON dbo.WebRestockRequest TO web_inventory,web_manager;
GO
CREATE OR ALTER VIEW dbo.WebRestockLines AS
SELECT o.purchase_id,o.purchase_no,o.purchase_status,p.product_name,i.ordered_qty,i.received_qty
FROM dbo.PurchaseOrder o JOIN dbo.PurchaseOrderItem i ON i.purchase_id=o.purchase_id JOIN dbo.Product p ON p.product_id=i.product_id
WHERE o.purchase_type='RESTOCK';
GO
GRANT SELECT ON dbo.WebRestockLines TO web_manager,web_inventory;
GO
-- 启动脚本通过版本确认本次预购及补货增量已经完整安装。
CREATE OR ALTER VIEW dbo.WebStoreSchemaVersion AS
SELECT 1 AS schema_version;
GO
GRANT SELECT ON dbo.WebStoreSchemaVersion TO web_manager;
GO

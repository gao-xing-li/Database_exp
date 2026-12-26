"""用一个受限 SQL Server 连接的 #临时表和 #临时过程演练，不向课程库写入数据。"""
import json
from pathlib import Path
import re
import sys

import pymssql

ROOT = Path(__file__).resolve().parents[2]
STAGE = ROOT / "scripts/stage3"
APP = ROOT / "web"
SQL = ROOT / "database"
sys.path.insert(0, str(APP))
from scripts.init_demo import execute_script


def setup(db, prefix="#"):
    execute_local = lambda sql: execute_script(db, sql.replace("#",prefix))
    schema = (SQL / "base/01_create_tables.sql").read_text(encoding="gb18030")
    for batch in re.split(r"^GO\s*$",schema,flags=re.M):
        if "CREATE TABLE dbo." in batch:
            batch = batch[batch.index("CREATE TABLE dbo."):]
            # 与 Web 增量一致，临时库存允许记录盘亏造成的预留缺口。
            batch = re.sub(r",\s*CONSTRAINT CK_Inventory_ReservedNotExceedOnHand\s+"
                           r"CHECK \(reserved_qty <= on_hand_qty\)", "", batch)
            # 临时约束由 SQL Server 命名，避免不同验收会话间的名称冲突。
            execute_local(re.sub(r"CONSTRAINT \w+\s+", "", batch.replace("dbo.","#")))
    def seed(sql):
        db.cursor().execute(sql.replace("#", prefix))
    seed("ALTER TABLE #PresaleReservation ADD request_key uniqueidentifier NULL")
    seed("CREATE UNIQUE INDEX UX_Request ON #PresaleReservation(member_id,request_key) WHERE request_key IS NOT NULL")
    seed("INSERT #BusinessRole(role_id,role_name) VALUES(1,N'销售/收银店员'),(2,N'库存管理员'),(3,N'店长/管理员')")
    seed("INSERT #Employee(employee_id,employee_no,employee_name,role_id,hire_date) VALUES "
                "(1,'E1','A',1,'20200101'),(2,'E2','B',2,'20200101'),(3,'E3','C',3,'20200101')")
    seed("INSERT #Supplier(supplier_id,supplier_code,supplier_name) VALUES(1,'S1',N'样例供应商')")
    seed("INSERT #Product(product_id,product_code,product_name,category_id,sale_price) VALUES(1,'P1',N'演练商品',1,100)")
    seed("INSERT #Inventory(product_id,on_hand_qty) VALUES(1,0)")
    seed("INSERT #Member(member_id,member_no,member_name,phone) VALUES(1,'M1','A','1'),(2,'M2','B','2')")
    source = (SQL / "presale/02_presale.sql").read_text(encoding="utf-8")
    store = (SQL / "store/03_store.sql").read_text(encoding="utf-8")
    seed("CREATE TABLE #WebUser(user_id int IDENTITY PRIMARY KEY,username varchar(50) UNIQUE,password_hash varchar(255),role varchar(20),employee_id int,member_id int,is_active bit DEFAULT 1)")
    request_table = store.split("CREATE TABLE dbo.WebRestockRequest",1)[1].split("\nGO",1)[0]
    execute_local("CREATE TABLE #WebRestockRequest"+request_table.replace("dbo.","#"))
    for batch in re.split(r"^GO\s*$",source+"\n"+store,flags=re.M):
        if "CREATE OR ALTER PROCEDURE" in batch:
            procedure = batch[batch.index("CREATE OR ALTER PROCEDURE"):].replace("CREATE OR ALTER PROCEDURE","CREATE PROCEDURE")
            procedure = procedure.replace("SET @order=NEXT VALUE FOR dbo.WebOrderSeq;",
                "SELECT @order=ISNULL(MAX(order_id),0)+1 FROM dbo.SalesOrder WITH(UPDLOCK,HOLDLOCK);")
            execute_local(procedure.replace("dbo.","#"))
    seed("ALTER TABLE #SalesOrderItem ADD paid_unit_price decimal(10,2) NULL")
    reporting = (SQL/"objects/procedure.sql").read_text(encoding="utf-8").split("CREATE OR ALTER PROCEDURE dbo.SalesStatistics",1)[1].split("\nGO",1)[0]
    execute_local("CREATE PROCEDURE #SalesStatistics"+reporting.replace("dbo.","#"))


def verify(db):
    cur = db.cursor()

    def query(sql, params=()):
        cur.execute(sql,params)
        return cur.fetchone()

    def rejected(sql,number):
        try:
            cur.execute(sql)
        except pymssql.Error as exc:
            assert exc.args[0]==number,(number,exc.args[0])
        else:
            raise AssertionError("应拒绝操作："+sql)
        assert query("SELECT @@TRANCOUNT")== (0,)

    def stock():
        return query("SELECT on_hand_qty,reserved_qty FROM #Inventory WHERE product_id=1")

    def reserve(qty,suffix):
        key=f"11111111-1111-4111-8111-{suffix:012d}"
        return query("EXEC #WebReserve 1,%s,%s",(qty,key))

    cur.execute("EXEC sys.sp_set_session_context N'member_id',1")
    assert query("DECLARE @s datetime2=DATEADD(hour,-1,SYSDATETIME()),@e datetime2=DATEADD(day,1,SYSDATETIME()),"
                 "@d datetime2=DATEADD(day,5,SYSDATETIME()); EXEC #WebCreatePresale 'TEST',1,@s,@e,@d,80,20,3")== (1,)
    assert reserve(3,1)==reserve(3,1)==(1,60)
    assert stock()==(0,0)
    rejected("EXEC #WebReserve 1,4,'11111111-1111-4111-8111-000000000001'",53305)
    cur.execute("UPDATE #Inventory SET on_hand_qty=1")
    rejected("DECLARE @k uniqueidentifier=NEWID(); EXEC #WebReserve 1,1,@k",53315)
    assert reserve(3,1)==(1,60)
    cur.execute("UPDATE #Inventory SET on_hand_qty=0")
    assert reserve(2,2)==(2,40)
    assert query("EXEC #WebCancelPresale 2")[2]==40
    print("通过 开放期整笔预订、重试只收一次订金、截止前整笔退款；实际/预留库存 0/0")
    assert reserve(2,3)==(3,40)
    assert reserve(1,4)==(4,20)
    assert reserve(4,5)==(5,80)
    assert reserve(2,6)==(6,40)
    cur.execute("EXEC sys.sp_set_session_context N'member_id',2")
    rejected("EXEC #WebCancelPresale 1",53311)
    cur.execute("EXEC sys.sp_set_session_context N'member_id',1")
    rejected("EXEC #WebPurchasePresale 1,1,2,40,3",53307)
    cur.execute("UPDATE #PresaleActivity SET start_time=DATEADD(day,-2,SYSDATETIME()),end_time=DATEADD(hour,-1,SYSDATETIME())")
    rejected("EXEC #WebReserve 1,1,'11111111-1111-4111-8111-000000000007'",53304)
    rejected("EXEC #WebPurchasePresale 1,1,2,40,3,1",53314)
    assert query("EXEC #WebPurchasePresale 1,1,2,40,3")== (1,14,12)
    assert query("EXEC #WebCancelPresale 5")[2]==0
    rejected("EXEC #WebPurchasePresale 1,1,2,40,3",53307)
    rejected("EXEC #WebPickupPresale 1,1",53312)
    print("通过 跨会员取消、提前采购、截止后预订均被拒绝；采购时需求12件加备货2件，采购后取消4件不退订金")
    rejected("DECLARE @d datetime2=DATEADD(day,6,SYSDATETIME()); EXEC #WebReceivePresale 1,13,@d,2",53309)
    assert stock()==(0,0)
    assert query("DECLARE @d datetime2=DATEADD(day,6,SYSDATETIME()); EXEC #WebReceivePresale 1,14,@d,2")== (14,8,6,0)
    assert stock()==(14,8)
    rejected("DECLARE @d datetime2=DATEADD(day,6,SYSDATETIME()); EXEC #WebReceivePresale 1,14,@d,2",53309)
    assert query("SELECT decision_demand_qty,planned_purchase_qty FROM #PresaleActivity")== (12,14)
    assert query("EXEC #WebCancelPresale 3")[2]==0 and stock()==(14,6)
    print("通过 整批到货14件、仅预留8件、6件转现货；到货后取消2件，只释放预留")
    cur.execute("UPDATE #Inventory SET on_hand_qty=2 WHERE product_id=1")
    desk = query("EXEC #WebPresaleDesk")
    assert dict(zip((column[0] for column in cur.description), desk))["status"]=="AWAITING_RESTOCK"
    # 本笔只提 1 件，实际库存虽够本笔，仍须先补齐全部预留。
    rejected("EXEC #WebPickupPresale 4,1",53316)
    rejected("EXEC #WebCheckPresaleProduct 1",53316)
    assert stock()==(2,6)
    assert query("SELECT COUNT(*) FROM #SalesOrder WHERE reservation_id=4")== (0,)
    cur.execute("UPDATE #Inventory SET on_hand_qty=14 WHERE product_id=1")
    desk = query("EXEC #WebPresaleDesk")
    assert dict(zip((column[0] for column in cur.description), desk))["status"]=="ARRIVED"
    print("通过 实际库存低于预留时显示等待补货，拒绝提货和新增预订，补足后恢复可提货")
    order,paid,refund,total,balance=query("EXEC #WebPickupPresale 1,1")
    assert (paid,refund,total,balance)==(60,0,240,180) and stock()==(11,3)
    rejected("EXEC #WebPickupPresale 1,1",53311)
    assert query("SELECT COUNT(*),SUM(i.quantity*i.unit_price) FROM #SalesOrder o JOIN #SalesOrderItem i "
                 "ON i.order_id=o.order_id WHERE o.order_type='PRESALE' AND reservation_id=1")== (1,240)
    # 只快进当前连接的测试活动，跨过提货期限。
    cur.execute("UPDATE #PresaleActivity SET pickup_deadline=DATEADD(minute,-5,SYSDATETIME())")
    rejected("EXEC #WebPickupPresale 4,1",53312)
    cur.execute("EXEC #WebExpirePresales")
    cur.execute("EXEC #WebExpirePresales")
    assert stock()==(11,0)
    assert query("SELECT COUNT(*) FROM #PresaleReservation WHERE reservation_status='EXPIRED'")== (2,)
    assert query("SELECT presale_status FROM #PresaleActivity")== ("FINISHED",)
    print("通过 3件原价240元，扣已交订金60元只收尾款180元；拦截重复提货；两笔逾期共释放3件，重复清理无额外变动")

    publish=("DECLARE @s datetime2=DATEADD(hour,-1,SYSDATETIME()),@e datetime2=DATEADD(day,1,SYSDATETIME()),"
             "@d datetime2=DATEADD(day,5,SYSDATETIME()); EXEC #WebCreatePresale 'NEXT',1,@s,@e,@d,80,0,3")
    rejected(publish,53315)
    cur.execute("UPDATE #Product SET product_status='STOPPED' WHERE product_id=1")
    rejected(publish,53302)
    cur.execute("UPDATE #Product SET product_status='PENDING' WHERE product_id=1")
    assert query(publish)==(2,)
    assert query("DECLARE @k uniqueidentifier=NEWID(); EXEC #WebReserve 2,1,@k")[0] is not None
    print("通过 在售有现货时拒绝发布或新增预订，重试已收订金的旧请求不会重复扣款；未发售商品可接受预订")


if __name__=="__main__":
    c=json.loads((STAGE/"acceptance.local.json").read_text(encoding="utf-8-sig"))
    a=c["accounts"]["manager"]
    with pymssql.connect(server=c["server"],port=str(c["port"]),database=c["database"],user=a["user"],
                         password=a["password"],autocommit=True,charset="UTF-8",login_timeout=5) as db:
        setup(db)
        verify(db)

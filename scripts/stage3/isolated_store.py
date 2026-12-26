"""同一个门店应用的隔离演示数据，业务写入均指向本轮 SQL Server 临时对象。"""
from contextlib import contextmanager
from pathlib import Path
import re
import secrets
import sys
from uuid import uuid4
import pymssql

STAGE = Path(__file__).resolve().parent
sys.path.insert(0, str(STAGE.parents[1] / "tests/stage3"))
from verify_presale_session import SQL, setup
from app import create_app
from app.repository import Repository


def connect(config,role):
    a=config["accounts"][role]
    return pymssql.connect(server=config["server"],port=str(config["port"]),database=config["database"],
                           user=a["user"],password=a["password"],autocommit=True,charset="UTF-8",as_dict=True)


@contextmanager
def isolated_store(config, work, *, catalog=False):
    prefix="##PS"+uuid4().hex[:12]+"_"
    config=dict(config,secret_key=secrets.token_hex(32),log_file=str(work/"requests.jsonl"),inventory_v2=True)
    app=create_app(config)
    app.jinja_env.globals["isolated_demo"] = True
    service=app.extensions["services"]
    from werkzeug.security import generate_password_hash
    password=secrets.token_urlsafe(12)

    with connect(config,"manager") as owner:
        setup(owner,prefix)
        c=owner.cursor()
        c.execute(f"INSERT {prefix}ProductCategory(category_id,category_name) VALUES(1,N'立牌')")
        if catalog:
            # 只复制商品目录和库存；会员、账号、订单留在原库。
            for table in ("Inventory", "Product", "CharacterInfo", "AnimeIP", "ProductCategory"):
                c.execute(f"DELETE FROM {prefix}{table}")
            for table in ("ProductCategory", "AnimeIP", "CharacterInfo", "Product", "Inventory"):
                c.execute(f"SELECT TOP (0) * FROM {prefix}{table}")
                columns = ",".join("[" + column[0] + "]" for column in c.description)
                c.execute(f"INSERT {prefix}{table} ({columns}) SELECT {columns} FROM dbo.{table}")
            # 单独提供一款零库存商品，使原目录里的现货仍可照常销售。
            c.execute(f"""
                DECLARE @id int=(SELECT ISNULL(MAX(product_id),0)+1 FROM {prefix}Product);
                INSERT {prefix}Product(product_id,product_code,product_name,category_id,sale_price)
                    SELECT @id,%s,N'预购演示立牌',MIN(category_id),100 FROM {prefix}ProductCategory;
                INSERT {prefix}Inventory(product_id) VALUES(@id);
            """, ("DEMO-" + uuid4().hex[:12],))
        # 临时过程属于 tempdb，在调用库计算 Web 角色后写入此隔离会话。
        # 权限分支仍由真实受限 SQL 登录决定。
        source=(SQL/"presale/02_presale.sql").read_text(encoding="utf-8")
        desk="ALTER PROCEDURE dbo.WebPresaleDesk"+source.split("CREATE OR ALTER PROCEDURE dbo.WebPresaleDesk",1)[1].split("\nGO",1)[0]
        desk=re.sub(r"IS_MEMBER\('web_(\w+)'\)",r"TRY_CONVERT(int,SESSION_CONTEXT(N'test_\1'))",desk)
        c.execute(desk.replace("dbo.",prefix))
        hashed=generate_password_hash(password)
        for name,role,emp,member in (("manager","manager",3,None),("inventory","inventory",2,None),("clerk","clerk",1,None),
                                      ("customer1","customer",None,1),("customer2","customer",None,2)):
            c.execute(f"INSERT {prefix}WebUser(username,password_hash,role,employee_id,member_id) VALUES(%s,%s,%s,%s,%s)",
                      (name,hashed,role,emp,member))
        store=(SQL/"store/03_store.sql").read_text(encoding="utf-8")
        lines=store.split("VIEW dbo.WebRestockLines AS",1)[1].split(";\nGO",1)[0]
        # 安装现货结账所需的真实过程。全部业务表使用本轮临时前缀。
        # SaleQuote 是原库只读计价函数，按同一会员规则计算成交价。
        quote = "[" + config["database"].replace("]", "]]") + "].dbo.SaleQuote"
        c.execute(f"ALTER TABLE {prefix}SalesOrderItem ADD paid_rate decimal(4,3) NULL")
        c.execute(f"CREATE TABLE {prefix}AdjustId(id bigint IDENTITY PRIMARY KEY)")
        for filename, names in [("objects/procedure.sql", ("LockInventoryRow", "SetInventoryAuditContext", "AdjustInventory", "SetInventoryReorderPoint")),
                                ("sales/order_transaction.sql", ("CompleteSpotOrder", "CancelSpotDraft"))]:
            source = (SQL / filename).read_text(encoding="utf-8")
            for name in names:
                body = source.split("CREATE OR ALTER PROCEDURE dbo." + name, 1)[1].split("\nGO", 1)[0]
                body = body.replace("SELECT @adjustment_id = NEXT VALUE FOR dbo.InventoryAdjustmentSeq;",
                                    "INSERT dbo.AdjustId DEFAULT VALUES; SET @adjustment_id=SCOPE_IDENTITY();")
                body = body.replace("dbo.", prefix).replace(prefix + "SaleQuote", quote)
                c.execute("CREATE PROCEDURE " + prefix + name + body)

        view = (SQL / "objects/function.sql").read_text(encoding="utf-8").split(
            "VIEW dbo.WebSaleLinePrice AS", 1)[1].split(";\nGO", 1)[0]
        class LocalRepository(Repository):
            def execute(self, sql, params=()):
                return super().execute(sql.replace("dbo.", prefix), params)

            def one(self,sql,params=()):
                if sql == "SELECT NEXT VALUE FOR dbo.WebOrderSeq AS id":
                    sql = "SELECT ISNULL(MAX(order_id),0)+1 AS id FROM dbo.SalesOrder WITH(UPDLOCK,HOLDLOCK)"
                elif sql == "SELECT NEXT VALUE FOR dbo.WebProductSeq AS id":
                    sql = "SELECT ISNULL(MAX(product_id),0)+1 AS id FROM dbo.Product WITH(UPDLOCK,HOLDLOCK)"
                return super().one(sql.replace("dbo.",prefix),params)

            def all(self,sql,params=()):
                sql=sql.replace("dbo.WebRestockLines","("+lines+") AS receipt")
                sql = sql.replace("dbo.WebSaleLinePrice", "(" + view + ")")
                sql = sql.replace("dbo.RestockQuantity(p.product_id,NULL)",
                                  "IIF(COALESCE(CONVERT(bigint,i.reorder_point)-i.on_hand_qty+i.reserved_qty,0)>0,"
                                  "CONVERT(bigint,i.reorder_point)-i.on_hand_qty+i.reserved_qty,0)")
                return super().all(sql.replace("dbo.",prefix).replace(prefix+"SaleQuote",quote),params)

        @contextmanager
        def local_connection(role,member_id=None,*,autocommit=False):
            with connect(config,role) as db:
                cur=db.cursor()
                cur.execute("SET ANSI_WARNINGS ON; SET ARITHABORT ON; SET QUOTED_IDENTIFIER ON; SET NUMERIC_ROUNDABORT OFF")
                cur.execute("EXEC sys.sp_set_session_context N'member_id',%s",(member_id,))
                for check in ("customer","inventory","manager"):
                    cur.execute(f"DECLARE @i int=IS_MEMBER('web_{check}'); EXEC sys.sp_set_session_context N'test_{check}',@i")
                if role!="auth":
                    cur.execute(f"EXEC {prefix}WebExpirePresales")
                db.autocommit(autocommit)
                try:
                    yield LocalRepository(cur, sales_v2=True)
                    if not autocommit:
                        db.commit()
                except BaseException:
                    if not autocommit:
                        db.rollback()
                    raise
        service.db.connection=local_connection

        try:
            yield app, prefix, c, password, local_connection
        finally:
            logger = app.extensions["audit_logger"]
            for handler in list(logger.handlers):
                logger.removeHandler(handler)
                handler.close()

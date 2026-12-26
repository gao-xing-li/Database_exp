"""按业务角色打开 SQL Server 连接，管理会员上下文和提交、回滚。"""
from contextlib import contextmanager
import pymssql
from .repository import Repository


SESSION_OPTIONS = (
    "SET XACT_ABORT ON; SET ANSI_NULLS ON; SET ANSI_PADDING ON; "
    "SET ANSI_WARNINGS ON; SET ARITHABORT ON; SET CONCAT_NULL_YIELDS_NULL ON; "
    "SET QUOTED_IDENTIFIER ON; SET NUMERIC_ROUNDABORT OFF;"
)
# 即使打开查询页面，业务连接也会推进活动状态，并释放过期提货预留。
PROCESS_DUE_PRESALES = " IF OBJECT_ID('dbo.WebExpirePresales','P') IS NOT NULL EXEC dbo.WebExpirePresales"


class Database:
    def __init__(self, config):
        self.config = config
        self.sales_v2 = config.get("sales_v2", False)
        self.inventory_v2 = config.get("inventory_v2", False)

    def transaction(self, role, member_id=None):
        return self.connection(role, member_id)

    def _connect(self, role, autocommit):
        account = self.config["accounts"][role]
        return pymssql.connect(
            server=self.config["server"], port=str(self.config["port"]),
            database=self.config["database"], user=account["user"],
            password=account["password"], charset="UTF-8", as_dict=True,
            login_timeout=5, timeout=10, tds_version="7.4", autocommit=autocommit,
        )

    @contextmanager
    def connection(self, role, member_id=None, *, autocommit=False):
        connection = self._connect(role, autocommit)
        try:
            cursor = connection.cursor()
            cursor.execute(SESSION_OPTIONS if role == "auth" else SESSION_OPTIONS + PROCESS_DUE_PRESALES)
            if role == "customer":
                cursor.execute("EXEC sys.sp_set_session_context @key=N'member_id', "
                               "@value=%s, @read_only=1", (member_id,))
            yield Repository(cursor, sales_v2=self.sales_v2)
            if not autocommit:
                connection.commit()
        except BaseException:
            if not autocommit:
                connection.rollback()
            raise
        finally:
            connection.close()

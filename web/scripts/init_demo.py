"""从空环境建立专用课程样例库；存在时立即退出，不清空任何已有库。
管理口令通过 DB_ADMIN_PASSWORD 传入；Windows 本机可设 DB_ADMIN_TRUSTED=1。
Web 配置只保存随机受限账户，运行时连接方式不变。
"""
import json
import os
from pathlib import Path
import re
import secrets
import sys
import pymssql
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parent.parent
SQL = ROOT.parent / "database"
ROLES = ("auth", "manager", "clerk", "inventory", "customer")
DATABASE = "AnimeGoodsStoreDB_Week6App"
BASE_SCRIPTS = (
    "01_create_tables.sql", "02_insert_sample_data.sql", "03_crud.sql",
    "04_query.sql", "05_view.sql", "06_constraint.sql", "07_role.sql",
)


def resolve_sources():
    """开发目录与完整项目包沿用相同的相对路径。"""
    base = SQL / "base"
    migration = SQL / "migrations/migration.sql"
    if not all((base / name).is_file() for name in BASE_SCRIPTS) or not migration.is_file():
        raise FileNotFoundError("缺少 database/base 下的 01—07 或 database/migrations/migration.sql。")
    return base, migration


def execute_script(connection, source):
    for batch in re.split(r"^\s*GO\s*(?:--[^\n]*)?$", source, flags=re.M | re.I):
        if not batch.strip():
            continue
        cursor = connection.cursor()
        cursor.execute(batch)
        while cursor.nextset():
            pass


def fetch_dict(cursor):
    """兼容 pymssql 字典行和 pyodbc 行；仅供初始化使用。"""
    row = cursor.fetchone()
    if row is None or isinstance(row, dict):
        return row
    return dict(zip((column[0] for column in cursor.description), row))


def connect_admin(server, port, trusted=False, password=None):
    if trusted:
        if os.name != "nt" or server not in {"127.0.0.1", "localhost", "."}:
            raise ValueError("Windows 身份初始化仅支持本机 SQL Server。")
        import pyodbc
        # 本机课程实例使用自签名证书，行为与 sqlcmd -E -C 一致。
        return pyodbc.connect(
            "DRIVER={ODBC Driver 18 for SQL Server};"
            f"SERVER=tcp:{server},{port};DATABASE=master;"
            "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes;",
            autocommit=True, timeout=5)
    return pymssql.connect(server=server, port=str(port),
        user=os.environ.get("DB_ADMIN_USER", "sa"), password=password,
        database="master", autocommit=True, charset="UTF-8", as_dict=True)


def create_database(connection, database, login_prefix, demo_password, *, extra_sources=(),
                    parameter="?", without_login=False):
    """在全新库中安装相同的表、过程和权限。隔离回归仅创建库内用户。"""
    if not all(re.fullmatch(r"[A-Za-z0-9_]+", name) for name in (database, login_prefix)):
        raise ValueError("非法的课程库名或账户前缀")
    base, migration = resolve_sources()
    sources = []
    for name in BASE_SCRIPTS:
        path = base / name
        source = path.read_text(encoding="gb18030" if int(name[:2]) <= 5 else "utf-8-sig")
        sources.append(source.replace("AnimeGoodsStoreDB", database))
    sources.append(migration.read_text(encoding="utf-8-sig"))
    security = (SQL / "security/01_web_security.sql").read_text(encoding="utf-8-sig")
    sources.append(security.replace("course_customer", login_prefix + "customer"))
    sources.extend(extra_sources)
    presale = (SQL / "presale/02_presale.sql").read_text(encoding="utf-8-sig")
    store = (SQL / "store/03_store.sql").read_text(encoding="utf-8-sig")

    c = connection.cursor()
    # 标识符由阶段入口固定，环境和网页均不能指定目标。
    c.execute(f"CREATE DATABASE [{database}]")
    c.execute(f"USE [{database}]")
    for source in sources:
        execute_script(connection, source)
    c = connection.cursor()
    for table, column, sequence in [("Product", "product_id", "WebProductSeq"), ("SalesOrder", "order_id", "WebOrderSeq")]:
        # 全部标识符来自本地常量，数字来自数据库；无用户输入拼接。
        c.execute(f"SELECT COALESCE(MAX({column}),0)+1 AS next_id FROM dbo.{table}")
        start = max(fetch_dict(c)["next_id"], 10000)
        c.execute(f"CREATE SEQUENCE dbo.{sequence} AS int START WITH {start} INCREMENT BY 1")
    execute_script(connection, presale)
    execute_script(connection, store)
    accounts = {}
    for role in ROLES:
        username = login_prefix + role
        if without_login:
            c.execute(f"CREATE USER [{username}] WITHOUT LOGIN")
        else:
            login_password = secrets.token_hex(24) + "aA1!"
            c.execute(f"CREATE LOGIN [{username}] WITH PASSWORD=N'{login_password}', CHECK_POLICY=ON")
            c.execute(f"CREATE USER [{username}] FOR LOGIN [{username}]")
            accounts[role] = {"user": username, "password": login_password}
        c.execute(f"ALTER ROLE [web_{role}] ADD MEMBER [{username}]")
        if role != "auth":
            for table in ["ProductCategory", "AnimeIP", "CharacterInfo"]:
                c.execute(f"GRANT SELECT ON dbo.[{table}] TO [web_{role}]")
    c.execute("GRANT UPDATE ON dbo.WebProductSeq TO web_manager")
    c.execute("GRANT UPDATE ON dbo.WebOrderSeq TO web_manager")
    c.execute("GRANT UPDATE ON dbo.WebOrderSeq TO web_clerk")
    for username, role, employee, member in [("manager","manager",3,None), ("clerk","clerk",1,None),
            ("inventory","inventory",2,None), ("customer1","customer",None,1), ("customer2","customer",None,2)]:
        # 占位符来自驱动选择，用户值始终通过参数绑定。
        c.execute("INSERT dbo.WebUser(username,password_hash,role,employee_id,member_id) VALUES ("
                  + ",".join([parameter] * 5) + ")",
                  (username, generate_password_hash(demo_password), role, employee, member))
    return accounts


def initialize(database, login_prefix, config_path, *, extra_scripts=(), config_fields=None):
    """初始化阶段指定的独立样例库。库名和登录名前缀由阶段入口固定。"""
    extra_sources = [script.read_text(encoding="utf-8-sig") for script in extra_scripts]
    trusted = os.environ.get("DB_ADMIN_TRUSTED") == "1"
    password = os.environ.get("DB_ADMIN_PASSWORD")
    if not trusted and not password:
        sys.exit("请先设置 DB_ADMIN_PASSWORD；此口令只供初始化，不会写入 Web 配置。")
    if config_path.exists():
        sys.exit("Web 配置已存在，停止；不覆盖账户配置或已有库。")
    demo_password = os.environ.get("COURSE_DEMO_PASSWORD")
    # 用户指定的本机演示短密码需要显式开启；默认要求仍为至少12位。
    minimum = 1 if trusted and os.environ.get("COURSE_DEMO_ALLOW_SHORT_PASSWORD") == "1" else 12
    if not demo_password or not minimum <= len(demo_password) <= 200:
        sys.exit(f"请设置 {minimum} 至200位 COURSE_DEMO_PASSWORD，作为本次样例 Web 账号密码。")
    server = os.environ.get("DB_SERVER", "127.0.0.1")
    port = int(os.environ.get("DB_PORT", "14333"))
    parameter = "?" if trusted else "%s"
    connection = connect_admin(server, port, trusted, password)
    try:
        c = connection.cursor()
        c.execute(f"SELECT DB_ID({parameter}) AS id", (database,))
        if fetch_dict(c)["id"] is not None:
            sys.exit("专用样例库已存在，停止；不会自动重建。请使用现有配置启动。")
        for role in ROLES:
            c.execute(f"SELECT name FROM sys.server_principals WHERE name={parameter}", (login_prefix + role,))
            if c.fetchone():
                sys.exit("同名课程 SQL 登录已存在，停止以避免覆盖。请改用独立 SQL 实例。")
        accounts = create_database(connection, database, login_prefix, demo_password,
                                   extra_sources=extra_sources, parameter=parameter)
        config = {"server": server, "port": port, "database": database,
                  "secret_key": secrets.token_hex(32), "cookie_secure": False,
                  "log_file": "results/app.local.jsonl", "accounts": accounts}
        config.update(config_fields or {})
        config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
        config_path.chmod(0o600)
        print("已完成原01–07、第六周迁移及Web认证/角色/RLS；独立样例库可启动。")
        print("Web账号：manager、clerk、inventory、customer1、customer2；密码为你设置的 COURSE_DEMO_PASSWORD。")
    finally:
        connection.close()


def main():
    config_path = Path(os.environ.get("COURSE_CONFIG", ROOT / "config.local.json"))
    initialize(DATABASE, "course_", config_path)


if __name__ == "__main__":
    main()

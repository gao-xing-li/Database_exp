"""仅创建新库。安装与工作台同源的对象，不创建服务器登录，不接入现用 Web。"""
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "analytics/common"))
from db import BASE, DB, REPO, connect, execute, script


def prepare():
    database = REPO / "database"
    dataset = REPO / "analytics/dataset"
    # 这些对象按依赖顺序安装，子目录仅用于分工，不按文件名字典序重排。
    sources = [next(BASE.glob(f"{i:02}_*.sql")) for i in range(1, 8)]
    sources.extend(database / path for path in (
        "migrations/migration.sql", "security/01_web_security.sql",
        "inventory/inventory_schema.sql", "sales/sales_schema.sql", "sales/sales_views.sql",
        "objects/function.sql", "objects/procedure.sql", "objects/trigger.sql",
        "sales/order_transaction.sql", "restock/restock_transaction.sql", "queries/recursive_query.sql",
    ))
    tail = [database / "presale/02_presale.sql", database / "store/03_store.sql",
            dataset / "calendar.sql", dataset / "history.sql", dataset / "presale.sql",
            dataset / "feature_dataset.sql", REPO / "analytics/nl2sql/reader.sql"]
    for path in sources + tail:
        if not path.is_file():
            raise FileNotFoundError(path)
    with closing(connect(master=True)) as conn:
        if conn.execute("SELECT DB_ID(?)", DB).fetchval() is not None:
            raise SystemExit(f"{DB} 已存在。请复用，或指定新的 STAGE4_ID。")
        print(datetime.now().astimezone().isoformat(), DB, flush=True)
        conn.execute(f"CREATE DATABASE [{DB}]")
    with closing(connect()) as conn:
        for path in sources:
            script(conn, path)
        execute(conn, """
            CREATE SEQUENCE dbo.WebProductSeq AS int START WITH 10000;
            CREATE SEQUENCE dbo.WebOrderSeq AS int START WITH 160000;
            -- 原样例未提供商品建档时间，避免把重放时间误认为历史上架日。
            UPDATE dbo.Product SET created_at='20260901' WHERE product_id BETWEEN 1 AND 6;
        """)
        for path in tail:
            script(conn, path)
        print("READY", conn.execute("SELECT DB_NAME(),COUNT(*) FROM dbo.Stage4DailySales").fetchone())


if __name__ == "__main__":
    prepare()

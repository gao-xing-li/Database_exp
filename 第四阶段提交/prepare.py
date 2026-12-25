"""仅创建新库。安装与工作台同源的对象，不创建服务器登录，不接入现用 Web。"""
from contextlib import closing
from datetime import datetime
from db import DB, REPO, ROOT, connect, execute, script


def prepare():
    base = REPO / "第1-4周业务产出"
    web = REPO / "第7-9周业务产出/sql"
    stage3 = REPO / "第三阶段提交/代码"
    week15 = ROOT / "第15周"
    sources = [next(base.glob(f"{i:02}_*.sql")) for i in range(1, 8)]
    sources.extend([REPO / "第六周业务产出/migration.sql", web / "01_web_security.sql"])
    sources.extend(stage3 / f"{name}.sql" for name in (
        "inventory_schema", "sales_schema", "sales_views", "function", "procedure",
        "trigger", "order_transaction", "restock_transaction", "recursive_query"))
    tail = [web / "02_presale.sql", web / "03_store.sql", week15 / "calendar.sql",
            week15 / "history.sql", week15 / "presale.sql", week15 / "feature_dataset.sql",
            ROOT / "第14周/reader.sql"]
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

"""只在本机的独立实验副本上工作。需要 SQL Server ODBC Driver 18。"""
from pathlib import Path
import os
import re

import pyodbc

REPO = Path(__file__).resolve().parents[2]
EVIDENCE = REPO / "experiments/第四阶段"
BASE = REPO / "database/base"
SUFFIX = os.environ.get("STAGE4_ID", "1224R002")
if not re.fullmatch(r"[A-Za-z0-9]{8}", SUFFIX):
    raise ValueError("STAGE4_ID 必须是 8 位 ASCII 字母或数字")
DB = "AnimeGoodsStoreDB_Week6_Stage4_" + SUFFIX


def connect(*, master=False):
    return pyodbc.connect(
        "DRIVER={ODBC Driver 18 for SQL Server};SERVER=localhost;"
        "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes;"
        "DATABASE=" + ("master" if master else DB),
        autocommit=True, timeout=6)


def execute(conn, sql):
    for batch in re.split(r"^\s*GO\s*(?:--[^\n]*)?$", sql, flags=re.M | re.I):
        if batch.strip():
            cur = conn.execute(batch)
            while cur.nextset():
                pass
            cur.close()


def script(conn, path):
    if conn.execute("SELECT DB_NAME()").fetchval() != DB:
        raise RuntimeError("目标库与专用库不符")
    source = path.read_text(encoding="gb18030" if path.parent == BASE
                            and int(path.name[:2]) <= 5 else "utf-8-sig")
    if path.parent == BASE:
        if source.count("USE AnimeGoodsStoreDB;") != 1:
            raise ValueError(f"基础脚本的 USE 入口已变化，请先检查 {path}")
        source = source.replace("USE AnimeGoodsStoreDB;", f"USE [{DB}];")
    if path.name == "inventory_schema.sql":
        # 仅在本次安装的内存副本中将第三阶段白名单收窄为刚建的新库。
        guard = "NOT IN (N'AnimeGoodsStoreDB_Week6App_Stage3',N'AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance')"
        if source.count(guard) != 1:
            raise ValueError("请检查库存安装脚本的目标库限制")
        source = source.replace(guard, f"<> N'{DB}'")
    print(path.relative_to(REPO), flush=True)
    execute(conn, source)

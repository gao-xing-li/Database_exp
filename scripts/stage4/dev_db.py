"""第 16、17 周开发库入口。在已通过 verify.py 的独立副本上部署或演示。"""
import argparse
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import re

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "analytics/common"))
import db
from db import DB, REPO


def check_target():
    """STAGE4_WRITE_DB 取自建库时的输出，不能由默认后缀自动补全。"""
    base = os.environ.get("STAGE4_BASE_ID", "")
    target = os.environ.get("STAGE4_ID", "")
    expected = os.environ.get("STAGE4_WRITE_DB", "")
    for name, value in (("STAGE4_ID", target), ("STAGE4_BASE_ID", base)):
        if not re.fullmatch(r"[A-Za-z0-9]{8}", value):
            raise ValueError(f"{name} 必须显式指定 8 位字母或数字")
    if target.upper() in (base.upper(), "1224R002"):
        raise ValueError("不允许向基线或原始归档库写入")
    if not (target.upper() == db.SUFFIX.upper() and expected.upper() == DB.upper()):
        raise ValueError("STAGE4_WRITE_DB 须与本次开发副本全名一致，请核对 READY 行")


def check_connection(conn):
    check_target()
    if conn.execute("SELECT DB_NAME()").fetchval().upper() != DB.upper():
        raise RuntimeError("实际数据库与选定副本不同")


def connect():
    check_target()
    conn = db.connect()
    try:
        check_connection(conn)
        return conn
    except BaseException:
        conn.close()
        raise


def run_file(conn, path):
    """执行项目内受信任的 SQL 文件。保留每一组结果，nextset 抛错也必须停止。"""
    path = Path(path)
    sql = path.read_text(encoding="utf-8-sig")
    if re.search(r"(?im)^\s*USE\b", sql):
        raise ValueError(f"{path.name} 不应切换数据库")
    results = []
    for batch in re.split(r"(?im)^[ \t]*GO[ \t]*(?:--[^\n]*)?$", sql):
        if not batch.strip():
            continue
        check_connection(conn)
        with closing(conn.cursor()) as cur:
            cur.execute(batch)
            while True:
                if cur.description:
                    columns = [c[0] for c in cur.description]
                    rows = [list(row) for row in cur.fetchall()]
                    results.append({"columns": columns, "rows": rows})
                if not cur.nextset():
                    break
    check_connection(conn)
    return results


def install(conn, week):
    files = {
        "16": [REPO / "analytics/prediction/prediction_schema.sql"],
        # 升级较早准备的开发副本时，也要更新 WebOrderRestock 的异常回滚处理。
        "17": [REPO / "database/restock/restock_schema.sql", REPO / "database/store/03_store.sql",
               REPO / "database/restock/prediction_restock.sql"],
    }[week]
    check_connection(conn)
    if conn.execute("SELECT @@TRANCOUNT").fetchval():
        raise RuntimeError("请在独立连接安装")
    conn.execute("SET XACT_ABORT ON; BEGIN TRANSACTION")
    try:
        for path in files:
            run_file(conn, path)
        conn.execute("COMMIT TRANSACTION")
    except BaseException:
        conn.execute("IF XACT_STATE() <> 0 ROLLBACK TRANSACTION")
        raise
    print(f"PASS {DB} 第 {week} 周安装完成")


def demo(conn):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    directory = REPO / "output" / "第四阶段" / f"demo-{db.SUFFIX}-{stamp}"
    directory.mkdir(parents=True, exist_ok=False)
    results = run_file(conn, Path(__file__).with_name("demo.sql"))
    if not results or results[-1]["columns"][0] != "demo_result" or results[-1]["rows"][0][0] != "PASS":
        raise RuntimeError("未读到演示的最终验收结果，请核对库内状态")
    with (directory / "demo.json").open("x", encoding="utf-8") as f:
        json.dump({"database": DB, "results": results}, f, ensure_ascii=False, default=str, indent=2)
    for result in results:
        print("\n" + "\t".join(result["columns"]))
        for row in result["rows"]:
            print("\t".join("NULL" if v is None else str(v) for v in row))
    print("证据", directory.relative_to(REPO))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("install").add_argument("week", choices=["16", "17"])
    commands.add_parser("demo")
    args = parser.parse_args()
    with closing(connect()) as conn:
        if args.command == "install":
            install(conn, args.week)
        else:
            demo(conn)


if __name__ == "__main__":
    main()

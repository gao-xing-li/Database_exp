"""在已存在的课程 Web 样例库安装预购增量。默认选第二阶段，--config 可选 A 库。"""
import argparse
import json
import os
from pathlib import Path

from init_demo import ROOT, SQL, connect_admin, execute_script


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config.local.json")
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    database = config["database"]
    phase2 = "AnimeGoodsStoreDB_Week6App"
    if database not in {phase2, phase2+"_Stage3", phase2+"_Stage3_AAcceptance"}:
        raise SystemExit("请选择第二阶段样例库或第三阶段专用副本。")
    files = []
    if database != phase2:
        files.extend(SQL / name for name in (
            "inventory/inventory_schema.sql", "objects/function.sql", "sales/sales_views.sql",
            "objects/procedure.sql", "objects/trigger.sql",
        ))
    files.append(SQL / "presale/02_presale.sql")
    files.append(SQL / "store/03_store.sql")
    sources = [p.read_text(encoding="utf-8-sig") for p in files]
    password = os.environ.get("DB_ADMIN_PASSWORD")
    db = connect_admin(config["server"],config["port"],trusted=not password,password=password)
    try:
        cursor = db.cursor()
        cursor.execute(f"USE [{database}]")
        cursor.execute("SET QUOTED_IDENTIFIER ON; SET ANSI_NULLS ON; SET ANSI_PADDING ON; SET ANSI_WARNINGS ON; "
                       "SET CONCAT_NULL_YIELDS_NULL ON; SET ARITHABORT ON; SET NUMERIC_ROUNDABORT OFF; "
                       "SET XACT_ABORT ON; BEGIN TRANSACTION")
        try:
            for source in sources:
                execute_script(db,source)
            cursor.execute("COMMIT")
        except BaseException:
            cursor.execute("IF @@TRANCOUNT>0 ROLLBACK")
            raise
        print(f"已安装预购增量：{database}")
    finally:
        db.close()


if __name__ == "__main__":
    main()

"""为第10—13周建立独立 v1.0 副本并安装第三阶段对象。"""
import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
APP = ROOT.parents[1] / "web"
SQL = ROOT.parents[1] / "database"
DATABASE = "AnimeGoodsStoreDB_Week6App_Stage3"
LOGIN_PREFIX = "course_stage3_"
SCRIPTS = (
    SQL / "inventory/inventory_schema.sql",
    SQL / "sales/sales_schema.sql",
    SQL / "sales/sales_views.sql",
    SQL / "objects/function.sql",
    SQL / "objects/procedure.sql",
    SQL / "objects/trigger.sql",
    SQL / "sales/order_transaction.sql",
    SQL / "restock/restock_transaction.sql",
    SQL / "queries/recursive_query.sql",
)

sys.path.insert(0, str(APP))
from scripts import init_demo


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--acceptance", action="store_true", help="新建独立 A 验收库及账户")
    acceptance = parser.parse_args().acceptance
    config_path = ROOT / "acceptance.local.json" if acceptance else Path(os.environ.get("COURSE_CONFIG", ROOT / "config.local.json"))
    init_demo.initialize(
        DATABASE + "_AAcceptance" if acceptance else DATABASE,
        "course_stage3a_" if acceptance else LOGIN_PREFIX, config_path,
        extra_scripts=SCRIPTS,
        config_fields={"inventory_v2": True, "sales_v2": True, "log_file": str(ROOT.parents[1] / "output/stage3/app.local.jsonl")},
    )


if __name__ == "__main__":
    main()

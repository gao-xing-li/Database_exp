"""打开原门店工作台，商品、现货、预购和日报共用第三阶段样例库。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import webbrowser

import pymssql
from waitress import create_server

ROOT = Path(__file__).resolve().parent
APP = ROOT / "第7-9周业务产出"
CONFIG = ROOT / "第三阶段提交/acceptance.local.json"
DATABASE = "AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance"
sys.path.insert(0, str(APP))
from app import create_app


def installed(config):
    account = config["accounts"]["manager"]
    with pymssql.connect(server=config["server"], port=str(config["port"]),
                         database=config["database"], user=account["user"],
                         password=account["password"], login_timeout=5) as db:
        cursor = db.cursor()
        cursor.execute("SELECT OBJECT_ID('dbo.WebPresaleDesk','P'), "
                       "OBJECT_ID('dbo.WebRestockLines','V'), OBJECT_ID('dbo.SalesStatistics','P'), "
                       "OBJECT_ID('dbo.ProtectCompletedOrderMember','TR')")
        return all(value is not None for value in cursor.fetchone())


def main():
    if not CONFIG.is_file():
        raise SystemExit(
            f"缺少统一工作台配置：{CONFIG}\n"
            "首次建库请按《第三阶段提交/结果/预购演示与验收.md》中的“换一台 Windows 电脑运行”"
            "设置环境，然后从仓库根目录运行 python 第三阶段提交/prepare_stage3.py --acceptance。"
        )
    config = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    database = config.get("database")
    if database != DATABASE:
        raise SystemExit(f"配置 {CONFIG} 指向 {database or '（未填写库名）'}，统一工作台需要 {DATABASE}。"
                         "请使用该 A 验收库对应的配置。")
    if not config.get("sales_v2") or not config.get("inventory_v2"):
        raise SystemExit(f"配置 {CONFIG} 需要同时启用 sales_v2 和 inventory_v2。")
    if not installed(config):
        print("正在为现有门店样例库安装预购和普通补货增量。", flush=True)
        result = subprocess.run([sys.executable, str(APP / "scripts/upgrade_presale.py"), "--config", str(CONFIG)])
        if result.returncode or not installed(config):
            print("当前使用隔离展示：读取原商品和库存，操作只保留到关闭窗口。", flush=True)
            sys.path.insert(0, str(CONFIG.parent))
            from isolated_store import isolated_store
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
                with isolated_store(config, Path(work), catalog=True) as (app, _, _, password, _):
                    print("账号 manager、clerk、inventory、customer1、customer2；本次演示密码", password, flush=True)
                    serve_store(app)
            return
    print("已连接原 A 样例库，请使用原门店账号和密码。", flush=True)
    serve_store(create_app(config))


def serve_store(app):
    server = create_server(app, host="127.0.0.1", port=0, threads=8)
    url = f"http://127.0.0.1:{server.effective_port}/"
    print(f"门店工作台 {url}   按 Ctrl+C 停止。", flush=True)
    try:
        webbrowser.open(url)
        server.run()
    finally:
        server.close()


if __name__ == "__main__":
    main()

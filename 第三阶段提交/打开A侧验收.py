"""运行 A 侧数据库验收，或使用 --web-only 查看现有验收数据。"""
import argparse
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
import webbrowser

from waitress import create_server

STAGE = Path(__file__).resolve().parent
APP = STAGE.parent / "第7-9周业务产出"
DATABASE = "AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-only", action="store_true", help="只打开现有 A 验收库的工作台")
    args = parser.parse_args()

    sys.path.insert(0, str(APP))
    config = STAGE / "acceptance.local.json"
    env = dict(os.environ, DB_ADMIN_TRUSTED="1", DB_SERVER="127.0.0.1",
               DB_PORT="1433", PYTHONUTF8="1")
    if not config.exists():
        if args.web_only:
            raise SystemExit("缺少 acceptance.local.json，无法打开现有验收库。")
        secret = getpass.getpass("为 A 验收库的店员设置登录密码（至少 12 位，输入时不回显）：")
        subprocess.run([sys.executable, str(STAGE / "prepare_stage3.py"), "--acceptance"],
                       env={**env, "COURSE_DEMO_PASSWORD": secret}, check=True)
    settings = json.loads(config.read_text(encoding="utf-8-sig"))
    if (settings.get("database") != DATABASE or not settings.get("sales_v2")
            or settings.get("server") not in {"localhost", "127.0.0.1"}
            or int(settings["port"]) != 1433):
        raise SystemExit("配置与 A 专用验收库不一致，已停止。")
    if not args.web_only:
        env.update(DB_SERVER=settings["server"], DB_PORT=str(settings["port"]))
        log = STAGE / "结果/sql_server_a_acceptance.txt"
        with log.open("w", encoding="utf-8") as output:
            with subprocess.Popen([sys.executable, "-u", str(STAGE / "测试/run_sales_acceptance.py")],
                                  env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, encoding="utf-8") as process:
                for line in process.stdout:
                    print(line, end="", flush=True)
                    output.write(line)
                result = process.wait()
        print(f"验收输出：{log}")
        if result:
            raise SystemExit("数据库验收未通过，请检查输出中的首个错误。")
    os.environ["COURSE_CONFIG"] = str(config)
    from app import create_app
    port = 62078 if args.web_only else 0
    server = create_server(create_app(), host="127.0.0.1", port=port, threads=8)
    url = f"http://127.0.0.1:{server.effective_port}/"
    print(f"使用 clerk 登录，打开销售订单 W13-S-PQ。网页地址 {url}", flush=True)
    if not args.web_only:
        webbrowser.open(url)
    try:
        server.run()
    finally:
        server.close()


if __name__ == "__main__":
    main()

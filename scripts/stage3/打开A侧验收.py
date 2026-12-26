"""默认打开已有 A 验收库。--replay 重置实验样例并重放 SQL 验收。"""
import argparse
from datetime import datetime
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
import webbrowser

from waitress import create_server

STAGE = Path(__file__).resolve().parent
APP = STAGE.parents[1] / "web"
DATABASE = "AnimeGoodsStoreDB_Week6App_Stage3_AAcceptance"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--replay", action="store_true", help="重置 P/Q 实验基线并重放验收，输出到新日志")
    modes.add_argument("--web-only", dest="replay", action="store_false", help="仅启动工作台（兼容旧命令，也是默认行为）")
    parser.set_defaults(replay=False)
    args = parser.parse_args()

    sys.path.insert(0, str(APP))
    config = STAGE / "acceptance.local.json"
    env = dict(os.environ, DB_ADMIN_TRUSTED="1", DB_SERVER="127.0.0.1",
               DB_PORT="1433", PYTHONUTF8="1")
    if not config.exists():
        if not args.replay:
            raise SystemExit("缺少 acceptance.local.json，无法打开现有验收库。")
        secret = getpass.getpass("为 A 验收库的店员设置登录密码（至少 12 位，输入时不回显）：")
        subprocess.run([sys.executable, str(STAGE / "prepare_stage3.py"), "--acceptance"],
                       env={**env, "COURSE_DEMO_PASSWORD": secret}, check=True)
    settings = json.loads(config.read_text(encoding="utf-8-sig"))
    if (settings.get("database") != DATABASE or not settings.get("sales_v2")
            or settings.get("server") not in {"localhost", "127.0.0.1"}
            or int(settings["port"]) != 1433):
        raise SystemExit("配置与 A 专用验收库不一致，已停止。")
    if args.replay:
        env.update(DB_SERVER=settings["server"], DB_PORT=str(settings["port"]))
        log_dir = STAGE.parents[1] / "output" / "验收重放"
        log_dir.mkdir(parents=True, exist_ok=True)
        log = log_dir / f"A侧验收_{datetime.now():%Y%m%d_%H%M%S_%f}.txt"
        print(f"本次重放日志：{log}", flush=True)
        with log.open("x", encoding="utf-8") as output:
            with subprocess.Popen([sys.executable, "-u", str(STAGE.parents[1] / "tests/stage3/run_sales_acceptance.py")],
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
    port = 0 if args.replay else 62078
    server = create_server(create_app(), host="127.0.0.1", port=port, threads=8)
    url = f"http://127.0.0.1:{server.effective_port}/"
    print(f"使用 clerk 登录，打开销售订单 W13-S-PQ。网页地址 {url}", flush=True)
    if args.replay:
        webbrowser.open(url)
    try:
        server.run()
    finally:
        server.close()


if __name__ == "__main__":
    main()

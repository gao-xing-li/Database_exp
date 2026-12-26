"""Windows 本机集成认证复验。每轮新建并保留独立库，不读私有配置、不建 SQL 登录。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
import os
from pathlib import Path
import secrets
import sys
import tempfile
from uuid import uuid4

import pymssql

import run_sales_acceptance as sales

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/stage3"))
sys.path.insert(0, str(ROOT / "web/tests"))
from prepare_stage3 import DATABASE, SCRIPTS, init_demo
from app import create_app
from conftest import Client
import verify_presale_session


PREFIX = "course_stage3a_"


def role_connection(server, port, database, role, autocommit, *, as_dict=True):
    """仅替换创建连接的步骤，后续业务事务、会员上下文及存储过程沿用 Web 实现。"""
    if role not in init_demo.ROLES:
        raise ValueError(role)
    db = pymssql.connect(server=server, port=str(port), database=database, charset="UTF-8",
                         as_dict=as_dict, login_timeout=5, timeout=10, tds_version="7.4",
                         autocommit=True)
    try:
        cursor = db.cursor(as_dict=False)
        cursor.execute("SELECT DB_NAME()")
        if cursor.fetchone()[0] != database:
            raise RuntimeError("复验连接未进入本轮新库")
        cursor.execute("EXECUTE AS USER = %s", (PREFIX + role,))
        cursor.execute("SELECT USER_NAME(), IS_MEMBER(%s), IS_MEMBER('db_owner')", ("web_" + role,))
        if cursor.fetchone() != (PREFIX + role, 1, 0):
            raise RuntimeError(f"{role} 数据库身份或权限不符")
        db.autocommit(autocommit)
        return db
    except BaseException:
        db.close()
        raise


def verify_web(app, control, password):
    clients = {name: Client(app, name, password)
               for name in ("manager", "inventory", "clerk", "customer1", "customer2")}
    manager, inventory, clerk, member, other = clients.values()
    assert member.client.get("/").status_code == 200
    assert member.request("POST", "/store/request", {}).status_code == 403
    assert clerk.request("POST", "/store/suppliers", {}).status_code == 403
    print("PASS Web 五个账号登录、角色限制与 CSRF 会话", flush=True)

    product = manager.ok("POST", "/products", {
        "product_code": "PS-REPLAY", "product_name": "复验立牌", "category_id": 1,
        "sale_price": "100.00", "product_status": "ON_SALE",
    })["product_id"]
    supplier = manager.ok("POST", "/store/suppliers", {"name": "复验供应商"})["supplier_id"]
    now = control.execute("SELECT SYSDATETIME()").fetchval()

    def when(days):
        return (now + timedelta(days=days)).isoformat(timespec="seconds")

    def stock():
        return tuple(control.execute(
            "SELECT on_hand_qty,reserved_qty FROM dbo.Inventory WHERE product_id=?", product
        ).fetchone())

    activity = manager.ok("POST", "/presales", {
        "code": "PS-REPLAY", "product_id": product, "price": "80", "deposit": "20",
        "start": when(-1), "end": when(1), "deadline": when(5),
    })["presale_id"]
    path = f"/presales/{activity}"
    body = {"quantity": 3, "request_key": str(uuid4())}
    booking = member.ok("POST", path + "/reservations", body)
    assert booking["deposit_paid"] == "60.00"
    assert member.ok("POST", path + "/reservations", body) == booking
    reservation = booking["reservation_id"]
    assert other.request("POST", f"/reservations/{reservation}/cancel", {}).status_code == 409
    # 仅快进刚创建的活动，省去现场等待。
    control.execute("UPDATE dbo.PresaleActivity SET start_time=DATEADD(day,-2,SYSDATETIME()), "
                    "end_time=DATEADD(hour,-1,SYSDATETIME()) WHERE presale_id=?", activity)
    purchase = manager.ok("POST", path + "/purchase", {"supplier_id": supplier, "extra": 2, "cost": "40"})
    assert (purchase["ordered_qty"], purchase["decision_demand_qty"]) == (5, 3)
    assert inventory.request("POST", path + "/receive", {"actual": 4, "deadline": when(6)}).status_code == 409
    assert stock() == (0, 0)
    inventory.ok("POST", path + "/receive", {"actual": 5, "deadline": when(6)})
    assert stock() == (5, 3)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(
            lambda user: user.request("POST", f"/reservations/{reservation}/pickup", {}),
            (manager, clerk),
        ))
    assert sorted(r.status_code for r in results) == [200, 409], [r.json for r in results]
    pickup = next(r.json["data"] for r in results if r.status_code == 200)
    assert (pickup["order_amount"], pickup["balance_collected"]) == ("240.00", "180.00")
    order_path = f"/orders/{pickup['order_id']}"
    assert member.ok("GET", order_path)["amount"] == "240.00"
    assert other.request("GET", order_path).status_code == 404
    assert stock() == (2, 0)
    print("PASS 预购重试、跨会员隔离、少收回滚、5 件到货、并发提货 200/409，剩余现货 2 件", flush=True)

    draft = clerk.ok("POST", "/orders", {})["order_id"]
    line = f"/orders/{draft}/items/{product}"
    checkout = f"/orders/{draft}/checkout"
    clerk.ok("PUT", line, {"quantity": 3, "expected_unit_price": "100.00"})
    rejected = clerk.request("POST", checkout, {})
    assert rejected.status_code == 409 and rejected.json["code"] == "INSUFFICIENT_STOCK"
    assert stock() == (2, 0)
    clerk.ok("PUT", line, {"quantity": 2})
    clerk.ok("POST", checkout, {})
    assert clerk.ok("GET", f"/orders/{draft}")["amount"] == "200.00" and stock() == (0, 0)
    assert clerk.request("PATCH", f"/orders/{draft}", {"member_id": 1}).status_code == 409
    print("PASS 现货超卖被拒、结账 2 件 200 元、成交后拒绝修改会员", flush=True)

    request = inventory.ok("POST", "/store/request", {"product_id": product, "quantity": 4})
    order = manager.ok("POST", "/store/order", {
        "id": request["request_id"], "quantity": 5, "supplier_id": supplier, "cost": "40",
    })
    receipt = {"id": order["purchase_id"]}
    inventory.ok("POST", "/store/receive", receipt)
    assert inventory.request("POST", "/store/receive", receipt).status_code == 409
    assert stock() == (5, 0)
    inventory.ok("POST", f"/inventory/{product}/adjust", {"delta": -1, "reorder_point": 5, "reason": "盘亏"})
    assert stock() == (4, 0)
    print("PASS 库存建议 4 件、采购 5 件、入库仅一次，盘亏后实存 4 件", flush=True)


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    if not __debug__:
        raise SystemExit("复验依赖 Python 断言，请勿使用 -O。")
    server = os.environ.get("DB_SERVER", "127.0.0.1")
    port = int(os.environ.get("DB_PORT", "1433"))
    if server not in {"127.0.0.1", "localhost"}:
        raise SystemExit("仅支持本机 SQL Server")
    database = DATABASE + "_Replay_" + secrets.token_hex(6)
    password = secrets.token_urlsafe(24)
    print("本轮新建并保留", database, flush=True)
    with closing(init_demo.connect_admin(server, port, trusted=True)) as admin:
        init_demo.create_database(admin, database, PREFIX, password, without_login=True,
                                  extra_sources=[sales.read_sql(p, database) for p in SCRIPTS])
    print("PASS 01–07、迁移、Web 与第三阶段对象、五个库内用户", flush=True)
    with tempfile.TemporaryDirectory() as temp, closing(sales.connect(database)) as control:
        log = Path(temp) / "replay.jsonl"
        app = create_app(dict(secret_key=secrets.token_hex(32), inventory_v2=True,
                              sales_v2=True, log_file=str(log)))
        app.extensions["services"].db._connect = lambda role, autocommit: role_connection(
            server, port, database, role, autocommit)
        logger = app.extensions["audit_logger"]
        try:
            verify_web(app, control, password)
        except Exception:
            print(log.read_text(encoding="utf-8").splitlines()[-3:], file=sys.stderr)
            raise
        finally:
            for handler in list(logger.handlers):
                logger.removeHandler(handler)
                handler.close()
    with role_connection(server, port, database, "manager", True, as_dict=False) as db:
        verify_presale_session.setup(db)
        verify_presale_session.verify(db)
    sales.run(database)
    print("PASS Web 与第三阶段隔离验收", database)


if __name__ == "__main__":
    main()

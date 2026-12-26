"""预售网页入口。价格、退款、尾款和库存变化由数据库事务计算。"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

from flask import g

from .errors import AppError, integer, require, text


def amount(data, key, label, minimum):
    try:
        value = Decimal(str(data.get(key)))
        if value.is_finite() and minimum <= value <= Decimal("99999999.99") and value == value.quantize(Decimal(".01")):
            return value
    except (InvalidOperation, ValueError):
        pass
    raise AppError("INVALID_INPUT", f"请填写有效的{label}，金额最多两位小数")


def shop_time(data, key):
    try:
        value = datetime.fromisoformat(data[key])
        if value.tzinfo is None:
            return value.isoformat(timespec="seconds")
    except (ValueError, KeyError, TypeError):
        pass
    raise AppError("INVALID_INPUT", "请填写店铺当地的日期和时间")


def register_presales(app, service, data, result):
    def connection():
        return service.db.connection(g.user["role"], g.user.get("member_id"), autocommit=True)

    @app.get("/api/presales")
    def desk():
        with connection() as repo:
            activities = repo.all("EXEC dbo.WebPresaleDesk")
            repo.cursor.nextset()
            reservations = repo.cursor.fetchall()
            repo.cursor.nextset()
            suppliers = repo.cursor.fetchall()
        return result(dict(activities=activities, reservations=reservations, suppliers=suppliers))

    @app.post("/api/presales")
    def create_activity():
        require(g.user, {"manager"})
        body = data()
        code = text(body.get("code"), "活动编号", 20)
        if not code.isascii():
            raise AppError("INVALID_INPUT", "活动编号请使用英文和数字")
        params = (code, integer(body.get("product_id"), "商品"), shop_time(body,"start"),
                  shop_time(body,"end"), shop_time(body,"deadline"), amount(body,"price","预售价",Decimal(".01")),
                  amount(body,"deposit","每件订金",0), g.user["employee_id"])
        with connection() as repo:
            return result(repo.one("EXEC dbo.WebCreatePresale %s,%s,%s,%s,%s,%s,%s,%s",params), status=201)

    @app.post("/api/presales/<int:activity>/reservations")
    def reserve(activity):
        require(g.user, {"customer"})
        body = data()
        try:
            key = str(UUID(str(body.get("request_key"))))
        except ValueError:
            raise AppError("INVALID_INPUT","预订请求编号无效，请刷新页面")
        qty = integer(body.get("quantity"),"预订数量",1,1000000)
        with connection() as repo:
            return result(repo.one("EXEC dbo.WebReserve %s,%s,%s",(activity,qty,key)), status=201)

    @app.post("/api/presales/<int:activity>/purchase")
    def purchase(activity):
        require(g.user, {"manager"})
        body = data()
        params = (activity, integer(body.get("supplier_id"),"供应商"), integer(body.get("extra"),"额外备货",0,1000000),
                  amount(body,"cost","采购单价",Decimal(".01")), g.user["employee_id"],
                  integer(body.get("from_stock",0),"用现货抵用的件数",0,1000000),
                  shop_time(body,"deadline") if body.get("deadline") else None)
        with connection() as repo:
            return result(repo.one("EXEC dbo.WebPurchasePresale %s,%s,%s,%s,%s,%s,%s",params))

    @app.post("/api/presales/<int:activity>/receive")
    def receive(activity):
        require(g.user, {"inventory"})
        body = data()
        params = (activity,integer(body.get("actual"),"实收数量"),shop_time(body,"deadline"),g.user["employee_id"])
        with connection() as repo:
            return result(repo.one("EXEC dbo.WebReceivePresale %s,%s,%s,%s",params))

    @app.post("/api/reservations/<int:reservation>/cancel")
    def cancel_reservation(reservation):
        require(g.user, {"customer"})
        with connection() as repo:
            return result(repo.one("EXEC dbo.WebCancelPresale %s",(reservation,)))

    @app.post("/api/reservations/<int:reservation>/pickup")
    def pickup(reservation):
        require(g.user, {"clerk","manager"})
        with connection() as repo:
            return result(repo.one("EXEC dbo.WebPickupPresale %s,%s",(reservation,g.user["employee_id"])))

"""员工资料、会员登记和普通补货入口。账号密码只在登记时生成哈希。"""
from decimal import Decimal
from flask import g
from werkzeug.security import generate_password_hash

from .errors import AppError, require, integer, text
from .presales import amount


def register_store(app, service, data, result):
    @app.get("/api/store")
    def store_desk():
        role = g.user["role"]
        require(g.user, {"manager","inventory","clerk"})
        with service.connection(g.user) as repo:
            rows = {}
            if role in {"manager","clerk"}:
                rows["members"] = repo.all("SELECT member_id,member_name,phone,member_status FROM dbo.Member ORDER BY member_id")
            if role == "manager":
                rows["suppliers"] = repo.all("SELECT supplier_id,supplier_name,contact_name,phone,supplier_status FROM dbo.Supplier ORDER BY supplier_id")
                rows["employees"] = repo.all("SELECT employee_id,employee_name,role_id,phone,employee_status FROM dbo.Employee ORDER BY employee_id")
                rows["roles"] = repo.all("SELECT role_id,role_name FROM dbo.BusinessRole ORDER BY role_id")
            if role in {"manager","inventory"}:
                rows["requests"] = repo.all("SELECT r.request_id,p.product_name,r.proposed_qty,r.decided_by,r.purchase_id FROM dbo.WebRestockRequest r JOIN dbo.Product p ON p.product_id=r.product_id ORDER BY r.request_id DESC")
                rows["receipts"] = repo.all("SELECT * FROM dbo.WebRestockLines ORDER BY purchase_id DESC,product_name")
        return result(rows)

    @app.post("/api/store/<operation>")
    def store_action(operation):
        allowed = {"members":{"clerk","manager"},"employees":{"manager"},"suppliers":{"manager"},
                   "request":{"inventory"},"order":{"manager"},"receive":{"inventory"}}
        if operation not in allowed:
            raise AppError("NOT_FOUND","找不到这项操作",404)
        require(g.user,allowed[operation])
        body = data()
        actor = g.user["employee_id"]
        def num(key,minimum=1):
            return integer(body.get(key),key,minimum)
        if operation in {"members","employees","suppliers"}:
            record = num("id") if body.get("id") else None
            name = text(body.get("name"),"名称",100 if operation=="suppliers" else 50)
            phone = text(body.get("phone"),"联系电话",20) if body.get("phone") or operation=="members" else None
            status = body.get("status","ACTIVE")
            if status not in {"ACTIVE","INACTIVE"}:
                raise AppError("INVALID_INPUT","请选择有效状态")
            username = hashed = None
            if record is None and operation!="suppliers":
                username = text(body.get("username"),"登录名",50)
                password = body.get("password")
                if not username.isascii() or not isinstance(password,str) or not 12<=len(password)<=200:
                    raise AppError("INVALID_INPUT","登录名使用英文字符，初始密码为12至200位")
                hashed = generate_password_hash(password)
            if operation=="members":
                proc,params = "WebSaveMember",(record,name,phone,status,username,hashed)
            elif operation=="employees":
                proc,params = "WebSaveEmployee",(record,name,num("role_id"),phone,status,actor,username,hashed)
            else:
                contact = text(body["contact"],"联系人",50) if body.get("contact") else None
                proc,params = "WebSaveSupplier",(record,name,contact,phone,status)
        elif operation=="request":
            proc,params = "WebRequestRestock",(num("product_id"),num("quantity"),actor)
        elif operation=="order":
            proc,params = "WebOrderRestock",(num("id"),num("quantity",0),num("supplier_id"),amount(body,"cost","采购单价",Decimal(".01")),actor)
        else:
            proc,params = "WebReceiveStoreOrder",(num("id"),actor)
        with service.db.connection(g.user["role"],autocommit=True) as repo:
            return result(repo.one("EXEC dbo."+proc+" "+",".join(["%s"]*len(params)),params))

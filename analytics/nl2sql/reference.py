"""独立读取基础行后在 Python 中结算，不执行模型 SQL，也不用特征表推算答案。"""
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP


def money(x):
    return Decimal(x).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def reference(conn):
    def read(cols):
        return conn.execute("SELECT " + cols).fetchall()

    catalog = {p.id: p for p in read("product_id AS id,product_name AS name,category_id AS cat,"
                                     "ip_id AS ip,sale_price AS price,product_status FROM dbo.Product")}
    products = {p: item for p, item in catalog.items() if item.product_status == "ON_SALE"}
    stocks = {p: (max(0, h - r), level) for p, h, r, level in
              read("product_id,on_hand_qty,reserved_qty,reorder_point FROM dbo.Inventory")}
    # 销量并列时按本库的中文排序规则取名次，避免用 Python 的 Unicode 顺序。
    ips = dict(read("ip_id,ip_name FROM dbo.AnimeIP ORDER BY ip_name,ip_id"))
    ip_rank = {name: i for i, name in enumerate(ips.values())}
    members = dict(read("member_id,member_no FROM dbo.Member WHERE member_status='ACTIVE'"))
    orders = {o.id: o for o in read("order_id AS id,order_type AS kind, member_id AS mid,"
                                   "CONVERT(char(8),order_time,112) AS d FROM dbo.SalesOrder WHERE order_status='COMPLETED'")}
    lines = defaultdict(list)
    for oid, pid, qty, price, paid in read("order_id,product_id,quantity,unit_price,paid_unit_price FROM dbo.SalesOrderItem"):
        lines[oid].append((pid, qty, qty * (price if paid is None else paid)))

    def sales(start, end, kind="SPOT"):
        return [o for o in orders.values() if start <= o.d <= end and o.kind == kind]

    def stats(tickets):
        items = [line for o in tickets for line in lines[o.id]]
        return (len(tickets), sum(i[1] for i in items), money(sum(i[2] for i in items)))

    def quantities(tickets):
        total = Counter()
        for o in tickets:
            for pid, qty, _ in lines[o.id]:
                total[pid] += qty
        return total

    out = {}
    out["Q01"] = [(p.id, p.name, p.price) for p in sorted(products.values(), key=lambda p: (p.price, p.id))
                  if p.price <= 45]
    out["Q02"] = [(p, *stocks[p]) for p in sorted(products) if stocks[p][0] <= stocks[p][1]]
    out["Q03"] = [stats(sales("20261223", "20261223"))]
    out["Q04"] = [(k, *stats(sales("20260925", "20260927", k))) for k in ("PRESALE", "SPOT")]
    ip_sales = Counter()
    for p, qty in quantities(sales("20261001", "20261031")).items():
        if catalog[p].ip is not None:
            ip_sales[ips[catalog[p].ip]] += qty
    out["Q05"] = sorted(ip_sales.items(), key=lambda x: (-x[1], ip_rank[x[0]]))
    dec = sales("20261201", "20261223")
    out["Q06"] = sorted((no, *stats([o for o in dec if o.mid == mid])[::2]) for mid, no in members.items())

    # ISO 时间串保留 datetime2(7) 的第七位小数，避免驱动转换为微秒时丢失先后关系。
    activities = {a.id: a for a in read("presale_id AS id,presale_code AS code,product_id AS pid,"
                                        "decision_demand_qty AS demand,CONVERT(char(27),end_time,126) AS end_time FROM dbo.PresaleActivity")}
    reservations = read("reservation_id AS id,presale_id AS aid,quantity AS qty,deposit_paid AS paid,"
                        "deposit_refunded AS refund,CONVERT(char(27),cancelled_at,126) AS cancelled,reservation_status AS status "
                        "FROM dbo.PresaleReservation")
    out["Q07"] = sorted((a.code, a.demand, sum(r.qty for r in reservations if r.aid == a.id and r.status == "ACTIVE"))
                         for a in activities.values())
    purchases = {o.id: o for o in read("purchase_id AS id,purchase_no AS no,purchase_type AS kind,"
                                        "presale_id AS aid,CONVERT(char(27),received_time,126) AS arrived,purchase_status AS status FROM dbo.PurchaseOrder")}
    restock = Counter()
    pending, arrival = [], []
    for po, p, ordered, received in read("purchase_id,product_id,ordered_qty,received_qty FROM dbo.PurchaseOrderItem"):
        purchase = purchases[po]
        if purchase.kind == "RESTOCK":
            if purchase.status == "ORDERED":
                pending.append((purchase.no, p, ordered - received))
            if purchase.status == "RECEIVED" and "2026-09-25" <= purchase.arrived[:10] <= "2026-12-23":
                restock[p] += received
        elif purchase.status == "RECEIVED":
            activity = activities[purchase.aid]
            if activity.pid != p:
                raise ValueError("采购的商品与预售活动不一致")
            # 核对样例的历史分配。PS001 的 1 件已提货，PS002 的 2 件尚在预留。
            held = sum(r.qty for r in reservations if r.aid == activity.id
                       and (r.cancelled is None or r.cancelled > purchase.arrived))
            arrival.append((activity.code, received, held, max(0, received-held)))
    out["Q08"] = sorted(pending)
    week = quantities(sales("20261217", "20261223"))
    out["Q09"] = [(p, products[p].name) for p in sorted(products) if week[p] == 0]
    out["Q10"] = [(p, money(Decimal(week[p])/7)) for p in sorted(products)]
    holiday = quantities(sales("20261001", "20261007"))
    best = Counter()
    for p in holiday:
        cat = catalog[p].cat
        best[cat] = max(best[cat], holiday[p])
    out["Q11"] = sorted((catalog[p].cat, p, qty) for p, qty in holiday.items()
                        if qty == best[catalog[p].cat])
    full = sales("20260925", "20261223")
    sold = quantities(full)
    out["Q12"] = [(p, sold[p], restock[p], stocks[p][0]) for p in sorted(products)]
    out["Q13"] = [(money(stats(full)[2]/len(full)),)]
    out["Q14"] = sorted((r.id, r.paid if r.cancelled < activities[r.aid].end_time else money(0), r.refund)
                        for r in reservations if r.status == "CANCELLED")
    out["Q15"] = sorted(arrival)
    return out

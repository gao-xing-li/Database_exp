"""在同一个可回滚事务里核对统计结果、同额排名、逐单累计与最近三单均值。"""
from decimal import Decimal
from pathlib import Path

from run_sales_acceptance import execute


def verify_reports(db):
    source = (Path(__file__).resolve().parents[1] / "代码/window_query.sql").read_text(encoding="utf-8")
    execute(db,"BEGIN TRANSACTION")
    try:
        # 最早四笔测试成交单均为散客，P 和 Q 各卖 20 元。
        ids = (90013201,90013202,90013203,90013204)
        if db.execute("SELECT COUNT(*) FROM dbo.SalesOrder WHERE order_time<'19000102'").fetchval():
            raise AssertionError("报表样例日期已被占用")
        for index, oid in enumerate(ids):
            product = 90001301 if index < 2 else 90001302
            db.execute("DELETE dbo.SalesOrderItem WHERE order_id=?",oid)
            db.execute("UPDATE dbo.SalesOrder SET member_id=NULL WHERE order_id=?",oid)
            db.execute("INSERT dbo.SalesOrderItem(order_id,product_id,quantity,unit_price) VALUES(?,?,1,?)",
                       oid,product,(5,15,8,12)[index])
            execute(db,f"EXEC dbo.CompleteSpotOrder {oid},1")
            db.execute("UPDATE dbo.SalesOrder SET order_time='19000101' WHERE order_id=?",oid)
        with db.cursor() as cur:
            cur.execute("EXEC dbo.SalesStatistics '19000101','19000101'")
            assert tuple(cur.fetchone()) == (4,4,40)
            assert cur.nextset()
            by_product = [(r.product_id,r.sale_qty,r.sale_amount,r.order_count) for r in cur.fetchall()]
            assert by_product == [(90001301,2,20,2),(90001302,2,20,2)]
            print("销售统计",by_product,flush=True)
            cur.execute("EXEC dbo.SalesStatistics '18000101','18000101'")
            assert tuple(cur.fetchone()) == (0,0,0) and cur.nextset() and not cur.fetchall()
            cur.execute(source)
            ranked_products = cur.fetchall()
            # 同额并列，下一名只加一。把实际金额从大到小去重后逐项验算。
            amounts = sorted({row.sale_amount for row in ranked_products}, reverse=True)
            expected_rank = {amount: rank for rank, amount in enumerate(amounts, start=1)}
            for row in ranked_products:
                assert row.amount_rank == expected_rank[row.sale_amount], (row.product_id, row.sale_amount, row.amount_rank)
            ranks = {row.product_id:row.amount_rank for row in ranked_products}
            assert ranks[90001301] == ranks[90001302]
            assert cur.nextset()
            values = [(r.order_id,r.paid,r.running_paid,r.last_three_average) for r in cur.fetchall() if r.order_id in ids]
            assert [r[0] for r in values] == list(ids)
            assert [r[1] for r in values] == [5,15,8,12]
            assert [r[2] for r in values] == [5,20,28,40]
            assert [round(r[3],2) for r in values] == list(map(Decimal,["5","10","9.33","11.67"]))
            print("同额商品排名",ranks[90001301],"，累计与最近三单",values,flush=True)
    finally:
        execute(db,"IF @@TRANCOUNT>0 ROLLBACK")

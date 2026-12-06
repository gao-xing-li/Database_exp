"""真实 Flask 页面与 SQL Server 临时对象联测。测试身份仅在随机密钥的回环服务内有效。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread

from werkzeug.serving import make_server

from verify_presale_session import STAGE


sys.path.insert(0, str(STAGE))
from isolated_store import isolated_store


def verify(config, out, work, interactive=False):
    with isolated_store(config, work, catalog=interactive) as (app, prefix, c, password, local_connection):
        server=make_server("127.0.0.1",0,app,threaded=True)
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        url=f"http://127.0.0.1:{server.server_port}"
        if interactive:
            import webbrowser
            print(f"预购演示网页 {url}\n演示账号 manager、inventory、clerk、customer1、customer2；本次共同密码 {password}",flush=True)
            print("保持此窗口打开。回车结束演示，下次启动获得全新的样例。",flush=True)
            webbrowser.open(url)
            try:
                input()
            finally:
                server.shutdown()
                thread.join()
            return
        clients={}
        with local_connection("auth") as repo:
            for name in ("manager","customer1","customer2","inventory","clerk"):
                user=repo.user_by_name(name)
                client=app.test_client()
                with client.session_transaction() as session:
                    session.update(user_id=user["user_id"],csrf_token="temporary-test")
                clients[name]=client
        try:
            from playwright.sync_api import sync_playwright, expect
            with sync_playwright() as playwright:
                browser=playwright.chromium.launch_persistent_context(str(work/"profile"),channel="chrome",
                    headless=True,viewport={"width":1440,"height":960},locale="zh-CN")
                page=browser.new_page()
                page.on("dialog",lambda dialog: dialog.accept())
                errors=[]
                page.on("pageerror",lambda error: errors.append(str(error)))
                pages={}
                page.goto(url)
                launcher=page
                def open_as(name):
                    nonlocal page
                    if name in pages:
                        page=pages[name]
                        page.reload()
                    else:
                        if name=="new-member":
                            page=browser.new_page()
                            page.goto(url)
                        else:
                            menu=launcher.locator("#login-screen .window-menu")
                            if menu.get_attribute("open") is None:
                                menu.locator("summary").click()
                            with browser.expect_page() as opened:
                                menu.locator(f'a[href$="/windows/{name}/"]').click()
                            page=opened.value
                        pages[name]=page
                        page.on("dialog",lambda dialog: dialog.accept())
                        page.on("pageerror",lambda error: errors.append(str(error)))
                        page.locator('#login-form [name=username]').fill(name)
                        page.locator('#login-form [name=password]').fill(password)
                        page.locator('#login-form button[type=submit]').click()
                    expect(page.locator("#user-label")).to_contain_text(name)
                    page.locator('[data-tab="presales"]').click()
                    expect(page.locator("#presale-content table").first).to_be_visible()
                def shot(name):
                    page.locator("#presale-panel").screenshot(path=str(out/name))
                def form(path):
                    return page.locator(f'form[data-presale-path="{path}"]')
                def when(days):
                    return (datetime.now()+timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
                open_as("manager")
                page.get_by_text("新建预售活动",exact=True).click()
                f=form("/presales")
                for key,val in dict(code="PS-DEMO",price="80",deposit="20",start=when(-1),end=when(1),deadline=when(5)).items():
                    f.locator(f"[name={key}]").fill(val)
                f.get_by_text("发布活动").click()
                expect(page.locator("#presale-content")).to_contain_text("PS-DEMO")
                open_as("customer1")
                expect(page.locator('[data-tab="presales"]')).to_have_text("我的预购")
                expect(page.locator('#presale-content form[data-presale-path="/presales/1/reservations"]')).to_have_count(0)
                page.locator('[data-tab="products"]').click()
                f=form("/presales/1/reservations")
                f.locator("[name=quantity]").fill("3")
                f.locator("button").click()
                expect(page.locator("#presale-content")).to_contain_text("WR1")
                shot("预购01-会员订金.png")
                manager_page=pages["manager"]
                manager_page.locator("#presale-refresh").click()
                expect(manager_page.locator("#presale-content")).to_contain_text("WR1")
                expect(manager_page.locator("#user-label")).to_contain_text("manager")

                open_as("customer2")
                expect(page.get_by_text("WR1",exact=False)).to_have_count(0)
                page.locator("#logout").click()
                expect(page.locator("#login-screen")).to_be_visible()
                pages["customer1"].reload()
                expect(pages["customer1"].locator("#user-label")).to_contain_text("customer1")
                print("通过 同一个 Chrome 普通窗口多标签登录，店长刷新可见会员预订，会员二退出后其他身份保持登录")
                headers={"X-CSRF-Token":"temporary-test"}
                resp=clients["customer2"].post("/api/reservations/1/cancel",json={},headers=headers)
                assert resp.status_code==409,resp.json
                assert clients["customer2"].post("/api/presales/1/purchase",json={},headers=headers).status_code==403
                c.execute(f"UPDATE {prefix}PresaleActivity SET start_time=DATEADD(day,-2,SYSDATETIME()),end_time=DATEADD(hour,-1,SYSDATETIME())")
                open_as("manager")
                f=form("/presales/1/purchase")
                f.locator("[name=extra]").fill("2")
                f.locator("[name=cost]").fill("40")
                f.locator("button").click()
                expect(page.locator("#presale-content")).to_contain_text("已决定采购 5 件")
                shot("预购02-采购决策.png")
                open_as("inventory")
                f=form("/presales/1/receive")
                f.locator("[name=actual]").fill("4")
                f.locator("[name=deadline]").fill(when(6))
                f.locator("button").click()
                expect(page.locator("#notice")).to_contain_text("整批实收")
                assert c.execute(f"SELECT on_hand_qty,reserved_qty FROM {prefix}Inventory") is None
                assert tuple(c.fetchone().values())==(0,0)
                f.locator("[name=actual]").fill("5")
                f.locator("[name=deadline]").fill(when(6))
                f.locator("button").click()
                expect(page.locator("#notice")).to_contain_text("到货 5 件，预留 3 件，转现货 2 件")
                shot("预购03-到货留货.png")
                open_as("clerk")
                # 两名收银操作并发争取同一笔预订。每次请求打开独立数据库连接。
                statuses=[]
                def race(route):
                    with ThreadPoolExecutor(1) as pool:
                        other=pool.submit(clients["manager"].post,"/api/reservations/1/pickup",json={},headers=headers)
                        reply=route.fetch()
                        statuses.extend((reply.status,other.result().status_code))
                        route.fulfill(response=reply)
                page.route("**/api/reservations/1/pickup",race)
                with page.expect_response(lambda reply: reply.url.endswith("/reservations/1/pickup")):
                    form("/reservations/1/pickup").locator("button").click()
                statuses.sort()
                assert statuses==[200,409],statuses
                page.locator("#presale-refresh").click()
                expect(page.locator("#presale-content")).to_contain_text("PICK1")
                shot("预购04-提货结算.png")
                today=datetime.now().date().isoformat()
                response=clients["clerk"].get(f"/api/sales/statistics?first={today}&last={today}")
                assert response.status_code==200,response.json
                summary=response.json["data"]["summary"]
                assert (summary["order_count"],summary["sale_qty"],summary["sale_amount"])==(1,3,"240.00"),summary
                page.locator('[data-tab="orders"]').click()
                page.locator("#sales-report summary").click()
                page.locator('#sales-report-form [name=first]').fill(today)
                page.locator('#sales-report-form [name=last]').fill(today)
                page.locator('#sales-report-form button').click()
                expect(page.locator("#sales-report-result")).to_contain_text("240.00")
                page.locator("#sales-report").screenshot(path=str(out/"预购05-成交日报.png"))
                # 预订记录跳到原销售单详情；原收银入口销售同一款商品的剩余现货。
                page.locator('[data-tab="presales"]').click()
                page.get_by_role("button", name="查看销售单 PICK1").click()
                expect(page.locator("#detail-panel")).to_contain_text("240.00")
                clerk = clients["clerk"]
                draft = clerk.post("/api/orders", json={}, headers=headers)
                assert draft.status_code == 201, draft.json
                order_id = draft.json["data"]["order_id"]
                item_url = f"/api/orders/{order_id}/items/1"
                checkout_url = f"/api/orders/{order_id}/checkout"
                assert clerk.put(item_url, json={"quantity":3,"expected_unit_price":"100.00"}, headers=headers).status_code == 200
                assert clerk.post(checkout_url, json={}, headers=headers).status_code == 409
                assert clerk.put(item_url, json={"quantity":2}, headers=headers).status_code == 200
                sale = clerk.post(checkout_url, json={}, headers=headers)
                assert sale.status_code == 200, sale.json
                detail_url = f"/api/orders/{order_id}"
                before = clerk.get(detail_url).json["data"]
                assert before["order"]["member_id"] is None and before["amount"] == "200.00"
                late_member = clerk.patch(detail_url, json={"member_id":1}, headers=headers)
                assert late_member.status_code == 409, late_member.json
                assert clerk.get(detail_url).json["data"] == before
                detail_button = page.locator(f'#order-rows [data-action="view-order"][data-id="{order_id}"]')
                page.locator('[data-tab="orders"]').click()
                detail_button.click()
                expect(page.locator("#detail-panel")).to_contain_text("200.00")
                expect(page.locator('#detail-panel [data-action="save-member"]')).to_have_count(0)
                print("通过 散客结账后补报会员返回409，订单归属、明细及实收200元保持一致")
                report = clerk.get(f"/api/sales/statistics?first={today}&last={today}").json["data"]["summary"]
                assert (report["order_count"], report["sale_qty"], report["sale_amount"]) == (2,5,"440.00"), report
                c.execute(f"SELECT on_hand_qty,reserved_qty FROM {prefix}Inventory")
                assert tuple(c.fetchone().values()) == (0,0)
                print("通过 提货单跳到原订单详情；余货2件、买3件拒绝、卖2件成功；合并日报2单5件440元")
                # 普通补货也以店员实际登录身份逐步处理。
                def submit(name, op, body, expected=200):
                    response=clients[name].post("/api/store/"+op,headers=headers,json=body)
                    assert response.status_code==expected,(op,response.json)
                    return response.json["data"]
                open_as("manager")
                page.locator('[data-tab="store"]').click()
                expect(page.get_by_text("员工资料",exact=True)).to_be_visible()
                sup=submit("manager","suppliers",dict(name="验收供应商",contact="周",phone="1234"))["supplier_id"]
                submit("manager","suppliers",dict(id=sup,name="验收供应商二",phone="1234"))
                emp=submit("manager","employees",dict(name="新仓管",role_id=2,username="stock-new",password=password))["employee_id"]
                submit("manager","employees",dict(id=emp,name="新仓管",role_id=2,status="INACTIVE"))
                submit("manager","employees",dict(id=3,name="店长",role_id=1),409)
                member=submit("clerk","members",dict(name="店内登记会员",phone="10086",username="new-member",password=password))["member_id"]
                submit("clerk","members",dict(id=member,name="登记会员",phone="10087"))
                open_as("new-member")
                expect(page.get_by_text("WR1",exact=False)).to_have_count(0)
                submit("clerk","suppliers",dict(name="拒绝"),403)
                req=submit("inventory","request",dict(product_id=1,quantity=4))["request_id"]
                po=submit("manager","order",dict(id=req,quantity=5,supplier_id=sup,cost="0.01"))["purchase_id"]
                submit("manager","order",dict(id=req,quantity=5,supplier_id=sup,cost="0.01"),409)
                submit("inventory","receive",dict(id=po))
                submit("inventory","receive",dict(id=po),409)
                c.execute(f"SELECT on_hand_qty,reserved_qty FROM {prefix}Inventory")
                assert tuple(c.fetchone().values())==(5,0)
                print("通过 会员登记与登录、店员资料与权限、供应商维护；库存员建议4件、店长采购5件、整单收货一次")
                assert not errors,errors
                print("通过 Chrome 网页发布、会员预订与隔离、采购、到货；双连接争提货返回200/409；日报1单3件240元")
                browser.close()
        finally:
            server.shutdown()
            thread.join()
            for h in list(app.extensions["audit_logger"].handlers):
                app.extensions["audit_logger"].removeHandler(h)
                h.close()


if __name__=="__main__":
    config=json.loads((STAGE/"acceptance.local.json").read_text(encoding="utf-8-sig"))
    scratch=STAGE.parent/"output"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch,ignore_cleanup_errors=True) as work:
        interactive = "--interactive" in sys.argv
        screenshots = Path(work) if interactive else Path(tempfile.mkdtemp(prefix="预购截图_", dir=scratch))
        if not interactive:
            print(f"本轮截图目录：{screenshots}", flush=True)
        verify(config,screenshots,Path(work),interactive=interactive)

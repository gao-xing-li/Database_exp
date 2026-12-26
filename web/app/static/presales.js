"use strict";
const presaleNames = {PLANNED:"尚未开始", OPEN:"可预订", CLOSED:"已截止", PURCHASING:"采购中",
  ARRIVED:"可提货", AWAITING_RESTOCK:"等待补货", FINISHED:"已结束", ACTIVE:"有效", CANCELLED:"已取消", EXPIRED:"逾期放弃", PICKED_UP:"已提货"};
const presaleTime = value => esc(value?.replace("T"," ").slice(0,19) || "待确定");
let presaleRequest = 0;

function presaleForm(path, label, fields, attrs="") {
  return `<form class="order-tools" data-presale-path="${esc(path)}" ${attrs}>${fields}<button type="submit">${label}</button></form>`;
}
function numberField(key, label, min, decimal=false) {
  return `<label>${label}<input required type="number" name="${key}" min="${min}" step="${decimal?"0.01":"1"}"></label>`;
}
function timeField(key, label, value="") {
  return `<label>${label}<input required type="datetime-local" step="1" name="${key}" value="${esc(value?.slice(0,19))}"></label>`;
}
function createPresaleForm(products) {
  const eligible = products.filter(p=>reservationShortage(p)===0 &&
    (p.product_status==="PENDING" || (p.product_status==="ON_SALE" && Number(p.available_qty??0)===0)));
  if (!eligible.length) return "<p>暂无可开展预售的商品</p>";
  const fields = `<label>活动编号<input required maxlength="20" name="code" placeholder="例如 PS-1203"></label>
    <label>商品<select name="product_id" required>${eligible.map(p=>option(p.product_id,p.product_name)).join("")}</select></label>`
    + numberField("price","每件预售价（元）",0.01,true) + numberField("deposit","每件订金（元）",0,true)
    + timeField("start","预订开始") + timeField("end","预订截止") + timeField("deadline","最晚提货");
  return `<details><summary>新建预售活动</summary>${presaleForm("/presales","发布活动",fields)}</details>`;
}
function activityRow(a, role, suppliers) {
  const path = "/presales/"+a.presale_id;
  let action = "";
  if (role==="customer" && a.status==="OPEN" && a.can_reserve)
    action = presaleForm(path+"/reservations","确认交订金并预订",numberField("quantity","预订件数",1),
      `data-unit-deposit="${esc(a.deposit_per_unit)}" data-request-key="${crypto.randomUUID()}"`);
  if (role==="manager" && a.status==="CLOSED")
    action = presaleForm(path+"/purchase","确认采购决策",
      `<label>供应商<select name="supplier_id" required>${suppliers.map(s=>option(s.supplier_id,s.supplier_name)).join("")}</select></label>`
      +numberField("extra","额外备货（件）",0)+numberField("cost","采购单价（元）",0.01,true));
  if (role==="inventory" && a.status==="PURCHASING")
    action = presaleForm(path+"/receive","确认整批验收",numberField("actual","实际到货（件）",1)+timeField("deadline","确认提货期限",a.pickup_deadline));
  const demand = role==="customer" ? "" : `<small>有效预订 ${esc(a.demand_qty)} 件</small>
    <div>在手 ${esc(a.on_hand_qty??"—")} · 总预留 ${esc(a.stock_reserved_qty??"—")} · 可售 ${esc(a.available_qty??"—")}</div>
    ${a.ordered_qty==null?"":`<small>采购时需求 ${esc(a.decision_qty)} 件 · 已决定采购 ${esc(a.ordered_qty)} 件</small>`}
    ${a.received_qty==null?"":`<small>已验收 ${esc(a.received_qty)} 件 · 当前为本活动预留 ${esc(a.demand_qty)} 件</small>`}`;
  return `<tr><td><strong>${esc(a.product_name)}</strong><small>${esc(a.presale_code)}</small>${demand}</td>
    <td>¥${money(a.presale_unit_price)}<small>订金 ¥${money(a.deposit_per_unit)} / 件</small></td>
    <td>${presaleTime(a.start_time)}<small>至 ${presaleTime(a.end_time)}</small><small>提货期限 ${presaleTime(a.pickup_deadline)}</small></td>
    <td>${role==="customer"?"":esc(presaleNames[a.status])}${action}</td></tr>`;
}
function reservationRow(r, activity, role) {
  const path = "/reservations/"+r.reservation_id;
  let action = "";
  if (r.reservation_status==="ACTIVE" && role==="customer")
    action = presaleForm(path+"/cancel","整笔取消","",
      `data-confirm="${activity?.status==="OPEN"?"确认整笔取消并退回订金？":"已截止，取消后订金不退。确认整笔取消？"}"`);
  if (r.reservation_status==="ACTIVE" && activity?.status==="ARRIVED" && sales())
    action = presaleForm(path+"/pickup","收尾款并提货","",
      `data-confirm="确认收取尾款 ¥${money(r.balance)}，一次交付 ${esc(r.quantity)} 件？"`);
  const active=r.reservation_status==="ACTIVE", picked=r.reservation_status==="PICKED_UP";
  const progress=active ? ({OPEN:"已预订",CLOSED:"等待采购",PURCHASING:"等待到货",ARRIVED:"可提货",AWAITING_RESTOCK:"等待补货"})[activity?.status]||"已预订" : presaleNames[r.reservation_status];
  const showDeadline=active&&["ARRIVED","AWAITING_RESTOCK"].includes(activity?.status);
  const payment=active||picked ? (picked?"已收尾款":"待付尾款")+" ¥"+money(r.balance) : "已退订金 ¥"+money(r.deposit_refunded);
  return `<tr><td>${esc(r.product_name)}<div>预订号 ${esc(r.reservation_no)}</div>${role==="customer"?"":`<div>会员 #${esc(r.member_id)}</div>`}</td>
    <td>${esc(r.quantity)} 件<div>已交订金 ¥${money(r.deposit_paid)}</div><div>${payment}</div></td>
    <td>${esc(progress)}${showDeadline?`<div>提货期限 ${presaleTime(activity.pickup_deadline)}</div>`:""}
    ${r.order_id?`<button type="button" data-action="open-pickup-order" data-id="${esc(r.order_id)}">查看销售单 ${esc(r.order_no)}</button>`:esc(r.order_no||"")}${action}</td></tr>`;
}
async function loadCatalogOffers(term,request,user) {
  const output=$("#catalog-offers");
  const current=()=>state.productRequest===request&&state.user?.user_id===user&&state.tab==="products";
  output.textContent="正在读取可预购商品…";
  try {
    const desk=await api("/presales");
    if(!current())return;
    const needle=term.trim().toLowerCase();
    const rows=desk.activities.filter(a=>a.status==="OPEN"&&a.can_reserve&&[a.product_name,a.product_code,a.presale_code].some(v=>String(v||"").toLowerCase().includes(needle)));
    output.innerHTML=rows.length?`<div class="table-wrap"><table><thead><tr><th>商品 / 活动</th><th>价格</th><th>预订与提货时间</th><th>预订</th></tr></thead>
      <tbody>${rows.map(a=>activityRow(a,"customer",[])).join("")}</tbody></table></div>`:"暂无符合条件的预购活动";
  } catch(error) { if(current())output.textContent=error.message; }
}
async function loadPresales() {
  const request = ++presaleRequest, user = state.user, content = $("#presale-content");
  $("#presale-heading").textContent=user.role==="customer"?"预订记录":user.role==="clerk"?"会员提货":"预售活动";
  content.textContent = "正在读取预购记录…";
  try {
    const [desk,products] = await Promise.all([api("/presales"),user.role==="manager"?api("/products"):[]]);
    if (request!==presaleRequest || state.user!==user || state.tab!=="presales") return;
    const activities = new Map(desk.activities.map(a=>[a.presale_id,a]));
    content.innerHTML = (user.role==="manager"?createPresaleForm(products):"")
      + (["customer","clerk"].includes(user.role)?"":`<div class="table-wrap"><table><thead><tr><th>活动商品</th><th>预售价</th><th>预订与提货时间</th><th>进度与操作</th></tr></thead>
        <tbody>${desk.activities.map(a=>activityRow(a,user.role,desk.suppliers)).join("")||'<tr><td colspan="4">暂无活动</td></tr>'}</tbody></table></div>`)
      + (user.role==="inventory"?"":`${user.role==="manager"?"<h2>会员预订</h2>":""}
        <div class="table-wrap"><table><thead><tr><th>预订</th><th>数量与款项</th><th>状态与操作</th></tr></thead><tbody>
        ${desk.reservations.map(r=>reservationRow(r,activities.get(r.presale_id),user.role)).join("")||'<tr><td colspan="3">暂无预订</td></tr>'}</tbody></table></div>`);
  } catch (error) {
    if (request===presaleRequest && state.user===user && state.tab==="presales") content.textContent=error.message;
  }
}
$("#presale-refresh").addEventListener("click",guarded(loadPresales));
async function submitPresale(event) {
  const form=event.target;
  if (!form.matches("[data-presale-path]") || form.dataset.saving) return;
  const body=Object.fromEntries(new FormData(form));
  if (form.dataset.requestKey) {
    body.request_key=form.dataset.requestKey;
    const deposit=Number(body.quantity)*Number(form.dataset.unitDeposit);
    if (!confirm(`确认已交订金 ¥${money(deposit)}，整笔预订 ${body.quantity} 件？`)) return;
  } else if (form.dataset.confirm && !confirm(form.dataset.confirm)) return;
  form.dataset.saving="true";
  try {
    const value=await api(form.dataset.presalePath,"POST",body);
    if (form.dataset.requestKey) {
      await switchTab("presales");
      notice("已预订，已交订金 ¥"+money(value.deposit_paid));
      return;
    }
    await loadPresales();
    if (value.balance_collected!=null && value.order_id) notice(`提货完成，尾款 ¥${money(value.balance_collected)}，销售订单 #${value.order_id}`);
    else if (value.deposit_refunded!=null) notice(`预订已处理，退还订金 ¥${money(value.deposit_refunded)}`);
    else if (value.received_qty!=null) notice(`到货 ${value.received_qty} 件，预留 ${value.reserved_qty} 件，转现货 ${value.new_spot_qty} 件${value.used_spot_qty?`，另用已有现货 ${value.used_spot_qty} 件`:""}`);
    else notice("已登记");
  } finally { delete form.dataset.saving; }
}
for (const panel of ["#catalog-offers","#presale-content"]) $(panel).addEventListener("submit",guarded(submitPresale));

"use strict";
const storeNames = {members:"会员", employees:"员工", suppliers:"供应商"};
const storeFields = {members:["member_id","member_name","member_status"],employees:["employee_id","employee_name","employee_status"],
  suppliers:["supplier_id","supplier_name","supplier_status"]};
const storeInput = (key,label,type="text",attrs="") => `<label>${label}<input name="${key}" type="${type}" ${attrs}></label>`;
let storeVersion=0;
function directoryForm(kind, records, roles) {
  const [id,name,status]=storeFields[kind], label=storeNames[kind];
  const choose=option("","新增"+label)+records.map(r=>option(r[id],r[name]+" · "+(r[status]==="ACTIVE"?"有效":"停用"))).join("");
  return `<details><summary>${label}资料</summary><form data-store="${kind}" class="order-tools">
    <label>选择记录<select name="id">${choose}</select></label>
    ${storeInput("name",label+"姓名或名称","text","required")}${storeInput("phone","联系电话","tel",kind==="members"?"required":"")}
    ${kind==="suppliers"?storeInput("contact","联系人"):""}
    ${kind==="employees"?`<label>职责<select name="role_id">${roles.map(r=>option(r.role_id,r.role_name)).join("")}</select></label>`:""}
    <label>状态<select name="status">${option("ACTIVE","有效")}${option("INACTIVE","停用")}</select></label>
    ${kind==="suppliers"?"":`<fieldset data-credentials>${storeInput("username","新账号","text","required maxlength=50 autocomplete=off")}
    ${storeInput("password","初始密码","password","required minlength=12 maxlength=200 autocomplete=new-password")}</fieldset>`}
    <button>保存${label}</button></form></details>`;
}
async function loadStore() {
  const user=state.user, version=++storeVersion, panel=$("#store-content");
  panel.textContent="正在读取门店资料…";
  try {
    const [desk,products]=await Promise.all([api("/store"),user.role==="inventory"?api("/products"):[]]);
    if(user!==state.user||version!==storeVersion||state.tab!=="store")return;
    panel.innerHTML=Object.keys(storeNames).filter(k=>desk[k]).map(k=>directoryForm(k,desk[k],desk.roles||[])).join("");
    for(const select of panel.querySelectorAll("select[name=id]")){
      select.addEventListener("change",()=>{
        const f=select.form,k=f.dataset.store,[id,name,status]=storeFields[k],r=desk[k].find(row=>String(row[id])===select.value);
        f.elements.name.value=r?.[name]||"";f.elements.phone.value=r?.phone||"";f.elements.status.value=r?.[status]||"ACTIVE";
        if(f.elements.contact)f.elements.contact.value=r?.contact_name||"";
        if(f.elements.role_id&&r)f.elements.role_id.value=r.role_id;
        const credentials=f.querySelector("[data-credentials]");
        if(credentials){credentials.disabled=credentials.hidden=!!r;f.elements.password.value="";f.elements.username.value="";}
      });
    }
    if (!desk.requests)return;
    if(user.role==="inventory")panel.insertAdjacentHTML("beforeend",`<h2>提出补货需求</h2><form class="order-tools" data-store="request">
      <label>商品<select name="product_id">${products.map(p=>option(p.product_id,p.product_name+" · 可售 "+(p.available_qty??0))).join("")}</select></label>
      ${storeInput("quantity","建议补货件数","number","required min=1 step=1")}<button>提交需求</button></form>`);
    panel.insertAdjacentHTML("beforeend",`<h2>补货申请</h2><div class="table-wrap"><table><tbody>${desk.requests.map(r=>`<tr><td>${esc(r.product_name)}</td>
      <td>建议 ${esc(r.proposed_qty)} 件</td><td>${r.decided_by?(r.purchase_id?"已下单 #"+esc(r.purchase_id):"决定不采购"):"待店长决定"}
      ${!r.decided_by&&user.role==="manager"?`<form data-store="order" class="order-tools"><input name="id" type="hidden" value="${esc(r.request_id)}">
      <label>供应商<select name="supplier_id" required>${desk.suppliers.filter(s=>s.supplier_status==="ACTIVE").map(s=>option(s.supplier_id,s.supplier_name)).join("")}</select></label>
      ${storeInput("quantity","决定采购件数（0为不采购）","number","required min=0 step=1")}${storeInput("cost","采购单价","number","required min=0.01 step=0.01")}<button>确认决定</button></form>`:""}</td></tr>`).join("")||"<tr><td>暂无申请</td></tr>"}</tbody></table></div>
      <h2>普通采购单</h2><div class="table-wrap"><table><thead><tr><th>单号</th><th>商品</th><th>已收 / 订购</th><th>整单操作</th></tr></thead><tbody>
      ${desk.receipts.map(r=>`<tr><td>${esc(r.purchase_no)}</td><td>${esc(r.product_name)}</td><td>${esc(r.received_qty)} / ${esc(r.ordered_qty)}</td><td>
      ${user.role==="inventory"&&r.purchase_status==="ORDERED"?`<form data-store="receive"><input type="hidden" name="id" value="${esc(r.purchase_id)}"><button>整单验收入库</button></form>`:esc(({RECEIVED:"已入库",ORDERED:"待验收",CANCELLED:"已取消",CREATED:"已建单"})[r.purchase_status])}</td></tr>`).join("")||"<tr><td>暂无采购单</td></tr>"}</tbody></table></div>`);
  } catch(error){if(user===state.user&&version===storeVersion)panel.textContent=error.message;}
}
$("#store-content").addEventListener("submit",guarded(async event=>{
  const form=event.target, op=form.dataset.store;
  if(!op||form.dataset.busy)return;
  if(op==="receive"&&!confirm("确认已核对本单全部商品与订购数量，整单入库？"))return;
  form.dataset.busy="1";
  try {
    await api("/store/"+op,"POST",Object.fromEntries(new FormData(form)));
    state.lookups=await api("/lookups");fillLookups();await loadStore();notice("已保存");
  } finally { delete form.dataset.busy; }
}));

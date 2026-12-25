# 单门店周边店查询模式

SQL Server 2025 Express 17.0.1000.7，dbo 架构。只公开下列查询列，不提供个人资料、账户或连接信息。PK 是主键，→ 是外键，? 表示可空。未注明的 ID、数量和阈值为 int，价格和金额为 decimal(10,2)，时间为门店本地 datetime2，代码和状态为 varchar，名称为 nvarchar。例子用于说明含义，不是完整字典。

- ProductCategory(category_id PK, category_name 类别名如徽章)
- AnimeIP(ip_id PK, ip_name 作品名如原神)
- Product(product_id PK, product_code 唯一货号如 P001, product_name 名称如甘雨亚克力立牌, category_id → ProductCategory, ip_id? → AnimeIP, sale_price 当前正标价, product_status 上架状态 PENDING / ON_SALE / STOPPED)
- Inventory(product_id PK → Product, on_hand_qty 实存, reserved_qty 已为预售锁定, reorder_point 警戒线)。三者非负，盘亏时实存可能不足。普通现货和预售可对应同一商品。
- Member(member_id PK, member_no 唯一会员号如 M001, member_status ACTIVE / INACTIVE)
- SalesOrder(order_id PK, order_no 唯一单号, order_type SPOT 现货 / PRESALE 提货, member_id? → Member，空表示散客, reservation_id? → PresaleReservation，提货单才填且非空值唯一，另有 (reservation_id,member_id) 联合外键, order_time? 成交时间, order_status CREATED 草稿 / COMPLETED 成交 / CANCELLED 已取消)
- SalesOrderItem(order_id → SalesOrder, product_id → Product, quantity 正件数, unit_price 登记单价, paid_unit_price? 实付单价快照, paid_rate? decimal(4,3) 成交折扣率如 0.950)，PK(order_id,product_id)。旧单与预售可能没有实付快照。
- PresaleActivity(presale_id PK, presale_code 唯一活动号, product_id → Product, end_time 截止时间, decision_demand_qty? 采购决策时需求, extra_stock_qty 额外备货, planned_purchase_qty? 计划采购量, presale_status PLANNED / OPEN / CLOSED / PURCHASING / ARRIVED / FINISHED)
- PresaleReservation(reservation_id PK, presale_id → PresaleActivity, member_id → Member, quantity 正预订件数, deposit_paid 已收订金, deposit_refunded 已退订金, cancelled_at? 取消时间, reservation_status ACTIVE 有效 / CANCELLED 取消 / PICKED_UP 提货 / EXPIRED 逾期)
- PurchaseOrder(purchase_id PK, purchase_no 唯一采购号, purchase_type RESTOCK 普通补货 / PRESALE 预售采购, presale_id? → PresaleActivity，预售必填且每活动至多一单, order_time 下单时间, received_time? 收货时间, purchase_status CREATED / ORDERED / RECEIVED / CANCELLED)
- PurchaseOrderItem(purchase_id → PurchaseOrder, product_id → Product, ordered_qty 正订购件数, received_qty 非负实收件数)，PK(purchase_id,product_id)。本店整单验收。

计量单位为件和元。销量来自成交明细。订金属于预订，提货时结算。预售到货先满足仍有效的预订，余量转现货。普通补货面向日常现货。

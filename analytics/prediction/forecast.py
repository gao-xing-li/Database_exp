"""第 16 周离线逻辑。只接收查询结果，不读取配置或连接数据库。"""
import csv
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from math import ceil, sqrt
from pathlib import Path

from features import DAYS, PRODUCTS


FROZEN = Path(__file__).resolve().parents[2] / "experiments/第四阶段/第15周" / "data"
INT_MAX = 2**31 - 1


def check_frozen(daily, calendar):
    """以商品日和日期对账。数据库行参与训练，冻结 CSV 仅提供独立期望值。"""
    hashes = json.loads((FROZEN / "quality.json").read_text(encoding="utf-8-sig"))["sha256"]
    digest = hashlib.sha256()
    for name, rows, keys in (("feature_dataset.csv", daily, ("product_id", "sale_date")),
                             ("calendar.csv", calendar, ("sale_date",))):
        def key(row):
            return tuple(str(row[k]) for k in keys)

        path = FROZEN / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != hashes[name]:
            raise ValueError(f"{name} 与第 15 周记录的文件摘要不一致")
        with path.open(encoding="utf-8-sig", newline="") as f:
            source = csv.DictReader(f)
            expected = {key(row): row for row in source}
        if len(rows) != len(expected):
            raise ValueError(f"{name} 行数与冻结记录不符")
        for row in sorted(rows, key=key):
            k = key(row)
            values = {field: str(int(v) if isinstance(v, bool) else v) for field, v in row.items()}
            if expected.pop(k, None) != values:
                raise ValueError(f"{name} 键 {k} 重复或内容不符")
            digest.update(json.dumps(values, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    return digest.hexdigest()


def decimal8(value):
    d = Decimal(str(value))
    if not d.is_finite() or abs(d) >= 10**11:
        raise ValueError("预测不是有限值或超出 decimal(19,8)")
    d = d.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
    if abs(d) >= 10**11:
        raise ValueError("预测舍入后超出 decimal(19,8)")
    return d


def fit_and_forecast(samples):
    from sklearn.linear_model import LinearRegression

    def fit(rows):
        return LinearRegression().fit([s.x for s in rows], [s.actual for s in rows])

    evaluation, forecast = [], {}
    train_rows = refit_rows = 0
    for pid in PRODUCTS:
        train, test, _ = samples[pid]
        model = fit(train)
        train_rows += len(train)
        # 特征窗口严格止于各自的前一天，整段评估使用同一套参数。
        for day in test:
            raw = decimal8(model.predict([day.x])[0])
            evaluation.append(dict(product_id=pid, sale_date=day.day, actual_qty=day.actual,
                                   raw=raw, nonnegative=max(raw, 0), baseline_mean7=decimal8(day.x[-1]),
                                   lag1=day.x[-2]))
    for pid in PRODUCTS:
        train, test, tomorrow = samples[pid]
        model = fit(train + test)
        refit_rows += len(train) + len(test)
        forecast[pid] = decimal8(model.predict([tomorrow.x])[0])
    return evaluation, forecast, train_rows, refit_rows


def suggestion(raw, stock):
    on_hand, reserved, safety = (stock[k] for k in ("on_hand_qty", "reserved_qty", "reorder_point"))
    if any(type(v) is not int or not 0 <= v <= INT_MAX for v in (on_hand, reserved, safety)):
        raise ValueError("实存、预留和警戒线必须为非负整数")
    if stock["available_qty"] != max(0, on_hand - reserved):
        raise ValueError("可售库存与实存、预留不一致")
    raw = decimal8(raw)
    value = max(raw, 0)
    units = ceil(value)
    qty = max(0, units + safety + reserved - on_hand)
    if max(units, qty) > INT_MAX:
        raise ValueError("预测件数或补货量超出 int 范围")
    return dict(raw=raw, nonnegative=value, units=units, on_hand_qty=on_hand, reserved_qty=reserved,
                reorder_point=safety, suggested_qty=qty)


def metrics(evaluation):
    keys = {(e["product_id"], e["sale_date"]) for e in evaluation}
    if len(evaluation) != 108 or keys != {(p, d) for p in PRODUCTS for d in DAYS[72:90]}:
        raise ValueError("评估必须覆盖 6 款商品的所有 18 个测试日")
    result = []
    for pid in (*PRODUCTS, "ALL"):
        group = [r for r in evaluation if pid == "ALL" or r["product_id"] == pid]
        for method, key in (("LinearRegression", "nonnegative"), ("Mean7", "baseline_mean7")):
            errors = [r[key] - r["actual_qty"] for r in group]
            n = len(errors)
            result.append(dict(product_id=pid, method=method, n=n,
                               mae=float(sum(abs(e) for e in errors) / n),
                               rmse=sqrt(sum(e * e for e in errors) / n)))
    return result

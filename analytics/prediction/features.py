"""第 16 周固定样例。输入为销量和日历查询的字典行，日期使用 datetime.date。"""
from dataclasses import dataclass
from datetime import date, timedelta


VERSION = "spot-20261223-v1"
PRODUCTS = range(1, 7)
DAYS = tuple(date(2026, 9, 25) + timedelta(days=i) for i in range(91))
CALENDAR_FIELDS = ("weekday_no", "is_weekend", "is_holiday", "is_workday", "holiday_name")


@dataclass(frozen=True)
class Sample:
    day: date
    x: tuple[float, ...]
    actual: int | None


def build_samples(daily, calendar):
    """每款按日期返回 (65 条训练样本, 18 条测试样本, 1 条次日输入)。"""
    dates = {}
    for row in calendar:
        day = row["sale_date"]
        if day not in DAYS or day in dates:
            raise ValueError(f"日历越界或重复：{day}")
        if any(row[k] is None for k in CALENDAR_FIELDS):
            raise ValueError(f"日历缺值：{day}")
        if (row["weekday_no"] != day.isoweekday()
                or row["is_weekend"] != int(day.isoweekday() >= 6)
                or row["is_holiday"] not in (0, 1) or row["is_workday"] not in (0, 1)):
            raise ValueError(f"日历标记异常：{day}")
        dates[day] = row
    if len(dates) != len(DAYS):
        raise ValueError("日历必须包含历史 90 天及次日")

    sales = {pid: {} for pid in PRODUCTS}
    for row in daily:
        pid, day, qty = row["product_id"], row["sale_date"], row["sales_qty"]
        if pid not in sales or day not in dates or day == DAYS[-1] or day in sales[pid]:
            raise ValueError(f"商品日越界或重复：{pid}/{day}")
        if type(qty) is not int or qty < 0 or row["dataset_version"] != VERSION:
            raise ValueError(f"销量或版本异常：{pid}/{day}")
        if row["split"] != ("train" if day < DAYS[72] else "test"):
            raise ValueError(f"时间切分异常：{pid}/{day}")
        if any(row[k] != dates[day][k] for k in CALENDAR_FIELDS):
            raise ValueError(f"销量表与日历不一致：{pid}/{day}")
        sales[pid][day] = qty

    result = {}
    for pid, quantities in sales.items():
        if len(quantities) != 90:
            raise ValueError(f"商品 {pid} 历史不足 90 天")
        samples = []
        for i in range(7, len(DAYS)):
            day = DAYS[i]
            c = dates[day]
            # 窗口跨越训练/测试边界，但永远不含目标日。周一是星期编码基准。
            history = [quantities[d] for d in DAYS[i - 7:i]]
            weekday = tuple(int(c["weekday_no"] == n) for n in range(2, 8))
            makeup = int(c["is_weekend"] and c["is_workday"])
            x = (*weekday, int(c["is_holiday"]), makeup, history[-1], sum(history) / 7)
            samples.append(Sample(day, x, quantities.get(day)))
        result[pid] = (samples[:65], samples[65:-1], samples[-1])
    return result

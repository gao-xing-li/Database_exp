"""冻结样例上的对账、拟合、指标和数量测试。无需 pyodbc 或数据库。"""
from datetime import date
from decimal import Decimal
from math import sqrt
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "analytics/prediction"))
from features import build_samples
from forecast import check_frozen, decimal8, fit_and_forecast, metrics, suggestion
from test_features import read_rows


class PredictionTests(unittest.TestCase):
    def setUp(self):
        self.daily = read_rows("feature_dataset.csv")
        self.calendar = read_rows("calendar.csv")

    def test_frozen_key_and_value(self):
        expected = check_frozen(self.daily, self.calendar)
        self.daily.reverse()
        self.calendar.reverse()
        for row in self.daily + self.calendar:
            for k in ("is_weekend", "is_workday", "is_holiday"):
                row[k] = bool(row[k])  # SQL Server BIT 经 pyodbc 返回 bool
        self.assertEqual(check_frozen(self.daily, self.calendar), expected)
        a = self.daily[0]
        b = next(r for r in self.daily if r["sales_qty"] != a["sales_qty"])
        self.assertNotEqual(a["sales_qty"], b["sales_qty"])
        a["sales_qty"], b["sales_qty"] = b["sales_qty"], a["sales_qty"]
        with self.assertRaises(ValueError):  # 总件数不变，商品日被交换
            check_frozen(self.daily, self.calendar)

    def test_test_day_label_does_not_change_its_own_prediction(self):
        evaluation, result, train, refit = fit_and_forecast(build_samples(self.daily, self.calendar))
        self.assertEqual((len(evaluation), train, refit), (108, 390, 498))
        self.assertEqual(set(result), set(range(1, 7)))
        row = next(r for r in self.daily if r["product_id"] == 6 and r["sale_date"] == date(2026, 12, 6))
        row["sales_qty"] += 7
        perturbed, _, _, _ = fit_and_forecast(build_samples(self.daily, self.calendar))
        for old, new in zip(evaluation, perturbed):
            if old["product_id"] != 6:
                self.assertEqual(old, new)
            elif old["sale_date"] == date(2026, 12, 6):
                self.assertEqual((new["lag1"], new["baseline_mean7"]), (2, Decimal("1.28571429")))
                self.assertEqual(old["raw"], new["raw"])
            elif old["sale_date"] == date(2026, 12, 7):
                self.assertEqual(new["lag1"], 15)
        scores = metrics(evaluation)
        self.assertEqual(len(scores), 14)
        for s in scores:
            key = "nonnegative" if s["method"] == "LinearRegression" else "baseline_mean7"
            errors = [float(r[key])-r["actual_qty"] for r in evaluation
                      if s["product_id"] in (r["product_id"], "ALL")]
            self.assertEqual(s["n"], 108 if s["product_id"] == "ALL" else 18)
            self.assertAlmostEqual(s["mae"], sum(map(abs, errors))/len(errors))
            self.assertAlmostEqual(s["rmse"], sqrt(sum(e**2 for e in errors)/len(errors)))
        with self.assertRaises(ValueError):
            metrics(evaluation[:-1] + evaluation[:1])

    def test_rounding_and_stock(self):
        def calc(raw, on_hand=7, reserved=2, safety=5):
            return suggestion(raw, dict(on_hand_qty=on_hand, reserved_qty=reserved,
                                        available_qty=max(0, on_hand-reserved), reorder_point=safety))

        self.assertEqual(calc(1.2)["suggested_qty"], 2)
        self.assertEqual(calc(1, 1, 3, 2)["suggested_qty"], 5)
        self.assertEqual(calc(3, 10)["suggested_qty"], 0)
        self.assertEqual(calc(-0.71)["raw"], Decimal("-0.71"))
        self.assertEqual(calc(-0.71)["units"], 0)
        self.assertEqual(calc(1.000000004)["units"], 1)
        self.assertEqual(calc(1.000000005)["units"], 2)
        self.assertEqual(calc(1.00000001)["units"], 2)
        for x in (float("inf"), float("nan"), Decimal("99999999999.999999995")):
            with self.subTest(value=x), self.assertRaises(ValueError):
                decimal8(x)
        for args in ((2**31,), (1, 0, 2**31-1), (1, -1)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                calc(*args)


if __name__ == "__main__":
    unittest.main()

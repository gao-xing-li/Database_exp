"""用第 15 周冻结 CSV 代替查询返回值，不连接数据库。"""
import csv
from datetime import date
from pathlib import Path
import sys
import unittest

WEEK = Path(__file__).resolve().parents[2] / "analytics/prediction"
sys.path.insert(0, str(WEEK))
from features import build_samples


def read_rows(name):
    with (WEEK.parents[1] / "experiments/第四阶段/第15周" / "data" / name).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        row["sale_date"] = date.fromisoformat(row["sale_date"])
        for key in ("product_id", "sales_qty", "weekday_no", "is_weekend", "is_holiday", "is_workday"):
            if key in row:
                row[key] = int(row[key])
    return rows


class FeatureTests(unittest.TestCase):
    def setUp(self):
        self.daily = read_rows("feature_dataset.csv")
        self.calendar = read_rows("calendar.csv")

    def test_windows_and_calendar(self):
        result = build_samples(reversed(self.daily), self.calendar)
        self.assertEqual(set(result), set(range(1, 7)))
        for train, test, tomorrow in result.values():
            self.assertEqual((len(train), len(test)), (65, 18))
            self.assertEqual(train[0].day, date(2026, 10, 2))
            self.assertEqual(train[0].x[6:8], (1, 0))
            self.assertEqual(train[8].x[6:8], (0, 1))  # 10 月 10 日调休
            self.assertEqual(test[0].day, date(2026, 12, 6))
            self.assertEqual(tomorrow.day, date(2026, 12, 24))
            self.assertIsNone(tomorrow.actual)
            self.assertEqual(tomorrow.x[:8], (0, 0, 1, 0, 0, 0, 0, 0))
        self.assertEqual(result[6][1][0].x[-2:], (2, 9/7))
        self.assertEqual(result[6][2].x[-2:], (0, 0))
        self.assertEqual(result[1][2].x[-2:], (4, 19/7))

    def test_change_one_label_only_affects_next_seven_days_of_one_product(self):
        before = build_samples(self.daily, self.calendar)
        row = next(r for r in self.daily if r["product_id"] == 6 and r["sale_date"] == date(2026, 12, 6))
        self.assertEqual(row["sales_qty"], 8)
        row["sales_qty"] += 7
        after = build_samples(self.daily, self.calendar)
        for pid in range(1, 6):
            self.assertEqual(before[pid], after[pid])
        self.assertEqual(before[6][0], after[6][0])
        a, b = before[6][1], after[6][1]
        self.assertEqual([i for i in range(18) if a[i].x != b[i].x], list(range(1, 8)))
        self.assertEqual(b[1].x[-2], 15)

    def test_bad_inputs(self):
        for rows in (self.daily[:-1], self.daily + self.daily[:1]):
            with self.assertRaises(ValueError):
                build_samples(rows, self.calendar)
        for key, bad in (("sales_qty", -1), ("dataset_version", "old"), ("split", "test")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                build_samples([dict(self.daily[0], **{key: bad}), *self.daily[1:]], self.calendar)
        with self.assertRaises(ValueError):
            build_samples(self.daily, self.calendar[:-1])


if __name__ == "__main__":
    unittest.main()

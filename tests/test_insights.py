"""Month pace, category trends and savings goals (pure calculations)."""

import sys
import unittest
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import insights  # noqa: E402


def frame(rows):
    df = pd.DataFrame(rows, columns=["date", "type", "category", "amount"])
    df["date"] = pd.to_datetime(df["date"])
    df["month"] = df["date"].dt.to_period("M")
    return df


class MonthPaceTest(unittest.TestCase):
    def test_only_the_month_in_progress_has_a_pace(self):
        today = date(2026, 12, 10)
        self.assertIsNone(insights.month_pace(pd.Period("2026-11"), today, expenses=1, fixed=0, variable=1, total_budget=100))
        self.assertIsNotNone(insights.month_pace(pd.Period("2026-12"), today, expenses=1, fixed=0, variable=1, total_budget=100))

    def test_daily_allowance_and_projection(self):
        # day 10 of 31: 22 days left (today counts). Fixed 800 stays; variable 200 in 10 days -> 620.
        pace = insights.month_pace(pd.Period("2026-12"), date(2026, 12, 10), expenses=1000, fixed=800,
                                   variable=200, total_budget=1500)
        self.assertEqual(pace["days_left"], 22)
        self.assertEqual(pace["remaining"], 500)
        self.assertEqual(pace["daily_allowance"], round(500 / 22, 2))
        self.assertEqual(pace["projected"], 1420.0)
        self.assertEqual(pace["projected_vs_budget"], -80.0)

    def test_over_budget_has_no_allowance(self):
        pace = insights.month_pace(pd.Period("2026-12"), date(2026, 12, 20), expenses=1600, fixed=800,
                                   variable=800, total_budget=1500)
        self.assertEqual(pace["daily_allowance"], 0.0)
        self.assertLess(pace["remaining"], 0)

    def test_without_budget_there_is_only_a_projection(self):
        pace = insights.month_pace(pd.Period("2026-12"), date(2026, 12, 10), expenses=300, fixed=0, variable=300, total_budget=0)
        self.assertFalse(pace["has_budget"])
        self.assertIsNone(pace["daily_allowance"])
        self.assertEqual(pace["projected"], 930.0)


class TrendsTest(unittest.TestCase):
    def setUp(self):
        self.txns = frame([
            ("2026-08-01", "Income", "Salary", 2000), ("2026-08-05", "Expense", "Food", 300), ("2026-08-06", "Expense", "Rent", 800),
            ("2026-09-01", "Income", "Salary", 2000), ("2026-09-05", "Expense", "Food", 400), ("2026-09-06", "Expense", "Rent", 800),
            ("2026-10-01", "Income", "Salary", 2000), ("2026-10-05", "Expense", "Food", 200), ("2026-10-06", "Expense", "Rent", 800),
            ("2026-11-01", "Income", "Salary", 2000), ("2026-11-05", "Expense", "Food", 450), ("2026-11-06", "Expense", "Rent", 800),
            ("2026-11-07", "Expense", "Gym", 40),
        ])

    def test_compares_with_the_average_of_the_previous_months(self):
        tr = insights.category_trends(self.txns, pd.Period("2026-11"))
        self.assertEqual(tr["months"], 3)
        by = {r["category"]: r for r in tr["rows"]}
        self.assertEqual(by["Food"]["average"], 300.0)
        self.assertEqual(by["Food"]["delta"], 150.0)
        self.assertAlmostEqual(by["Food"]["pct"], 0.5)
        self.assertEqual(by["Rent"]["delta"], 0.0)
        self.assertIsNone(by["Gym"]["pct"])  # new category: no average
        self.assertEqual(tr["rows"][0]["category"], "Food")  # biggest change first

    def test_savings_against_the_average(self):
        tr = insights.category_trends(self.txns, pd.Period("2026-11"))
        self.assertEqual(tr["savings"], 2000 - 450 - 800 - 40)
        self.assertEqual(tr["savings_average"], 2000 - 300 - 800)
        self.assertEqual(tr["savings_delta"], tr["savings"] - tr["savings_average"])

    def test_no_earlier_months_means_no_trends(self):
        self.assertIsNone(insights.category_trends(self.txns, pd.Period("2026-08")))

    def test_skips_months_without_data(self):
        tr = insights.category_trends(self.txns, pd.Period("2026-12"), n=2)
        self.assertEqual(tr["months"], 2)  # Nov and Oct


class GoalsTest(unittest.TestCase):
    def setUp(self):
        self.txns = frame([
            ("2026-09-10", "Transfer", "Trip", 100), ("2026-10-10", "Transfer", "Trip", 100),
            ("2026-11-10", "Transfer", "Trip", 100), ("2026-11-20", "Used savings", "Trip", 50),
            ("2026-11-12", "Transfer", "Other goal", 999),
            ("2026-09-02", "Expense", "Food", 900), ("2026-10-02", "Expense", "Food", 1000), ("2026-11-02", "Expense", "Food", 1100),
        ])
        self.today = date(2026, 12, 15)

    def goal(self, **kw):
        return {"name": "Trip", "target": 1000.0, "saved_before": 200.0, "deadline": "", "emergency": False, **kw}

    def test_saved_is_before_plus_deposits_minus_withdrawals(self):
        g = insights.goal_progress(self.goal(), self.txns, self.today)
        self.assertEqual(g["saved"], 200 + 300 - 50)
        self.assertEqual(g["remaining"], 550)
        self.assertAlmostEqual(g["share"], 0.45)

    def test_pace_and_estimated_month(self):
        g = insights.goal_progress(self.goal(), self.txns, self.today)
        self.assertAlmostEqual(g["monthly_pace"], (300 - 50) / 3, places=2)
        self.assertEqual(g["eta"], pd.Period("2026-12") + 7)  # 550 / 83.33 -> 7 months

    def test_no_recent_deposits_means_no_estimate(self):
        g = insights.goal_progress(self.goal(name="Nothing"), self.txns, self.today)
        self.assertIsNone(g["eta"])
        self.assertEqual(g["saved"], 200)

    def test_needed_per_month_for_a_deadline(self):
        g = insights.goal_progress(self.goal(deadline="2027-06-30"), self.txns, self.today)
        self.assertAlmostEqual(g["needed_per_month"], 550 / 6, places=2)

    def test_reached_goal(self):
        g = insights.goal_progress(self.goal(target=400.0), self.txns, self.today)
        self.assertEqual(g["remaining"], 0)
        self.assertEqual(g["eta"], pd.Period("2026-12"))

    def test_emergency_fund_covers_months_of_expenses(self):
        g = insights.goal_progress(self.goal(emergency=True), self.txns, self.today)
        self.assertAlmostEqual(g["coverage_months"], 450 / 1000)

    def test_saved_in_month(self):
        self.assertEqual(insights.saved_in_month(self.txns, ["Trip"], pd.Period("2026-11")), 100 - 50)
        self.assertEqual(insights.saved_in_month(self.txns, ["Trip", "Other goal"], pd.Period("2026-11")), 100 - 50 + 999)


if __name__ == "__main__":
    unittest.main()

"""Calculations behind the summary insights and the savings goals (no Streamlit, easy to test).

All of them take the transactions table of the app: columns date, type, cost_class, category,
amount and month (a pandas Period).
"""

from __future__ import annotations

import math
from datetime import date

import pandas as pd

import classifier as cl


def month_pace(month: pd.Period, today: date, *, expenses: float, fixed: float, variable: float,
               total_budget: float) -> dict | None:
    """Where the month is heading. Only for the month in progress (None for any other).

    The projection keeps fixed expenses as they are and extends the variable ones at their pace so far.
    """
    if pd.Period(today, "M") != month:
        return None
    days_in_month = month.days_in_month
    day = today.day
    days_left = days_in_month - day + 1  # today counts: it is still to be spent
    projected = fixed + (variable / day * days_in_month if day else 0.0)
    pace = {
        "day": day, "days_in_month": days_in_month, "days_left": days_left,
        "projected": round(projected, 2), "has_budget": total_budget > 0,
        "remaining": round(total_budget - expenses, 2) if total_budget else None,
        "daily_allowance": None, "projected_vs_budget": None,
    }
    if total_budget:
        pace["daily_allowance"] = round(max(total_budget - expenses, 0.0) / days_left, 2)
        pace["projected_vs_budget"] = round(projected - total_budget, 2)
    return pace


def category_trends(txns: pd.DataFrame, month: pd.Period, n: int = 3) -> dict | None:
    """Spending of `month` per category against the average of the previous `n` months with spending.

    Returns None when there are no earlier months. `rows` are sorted by the size of the change.
    """
    expenses = txns[txns["type"] == cl.EXPENSE]
    earlier = sorted({m for m in expenses["month"] if m < month}, reverse=True)[:n]
    if not earlier:
        return None
    base = expenses[expenses["month"].isin(earlier)].groupby("category")["amount"].sum() / len(earlier)
    current = expenses[expenses["month"] == month].groupby("category")["amount"].sum()
    rows = []
    for category in sorted(set(base.index) | set(current.index)):
        now, avg = float(current.get(category, 0.0)), float(base.get(category, 0.0))
        rows.append({
            "category": category, "current": round(now, 2), "average": round(avg, 2),
            "delta": round(now - avg, 2), "pct": (now - avg) / avg if avg else None,
        })
    rows.sort(key=lambda r: -abs(r["delta"]))

    def total(frame: pd.DataFrame, kind: str, months) -> float:
        return float(frame.loc[(frame["type"] == kind) & frame["month"].isin(months), "amount"].sum())

    saved_now = total(txns, cl.INCOME, [month]) - total(txns, cl.EXPENSE, [month])
    saved_avg = (total(txns, cl.INCOME, earlier) - total(txns, cl.EXPENSE, earlier)) / len(earlier)
    return {"months": len(earlier), "rows": rows, "savings": round(saved_now, 2),
            "savings_average": round(saved_avg, 2), "savings_delta": round(saved_now - saved_avg, 2)}


def goal_progress(goal: dict, txns: pd.DataFrame, today: date) -> dict:
    """Progress of a savings goal (a row of the Goals tab as a dict).

    Saved = saved before + deposits (Transfer) - withdrawals (Used savings) in the goal's category.
    The pace is the average net saving of the last three full months.
    """
    mine = txns[txns["category"] == goal["name"]]
    deposits = float(mine.loc[mine["type"] == cl.TRANSFER, "amount"].sum())
    withdrawals = float(mine.loc[mine["type"] == cl.USED_SAVINGS, "amount"].sum())
    saved = float(goal["saved_before"]) + deposits - withdrawals
    target = float(goal["target"])
    remaining = max(target - saved, 0.0)

    this_month = pd.Period(today, "M")
    last_three = [this_month - i for i in (1, 2, 3)]
    net = lambda frame, months: (  # noqa: E731
        float(frame.loc[(frame["type"] == cl.TRANSFER) & frame["month"].isin(months), "amount"].sum())
        - float(frame.loc[(frame["type"] == cl.USED_SAVINGS) & frame["month"].isin(months), "amount"].sum())
    )
    monthly_pace = net(mine, last_three) / 3

    eta = None
    if target and remaining == 0:
        eta = this_month
    elif monthly_pace > 0:
        eta = this_month + math.ceil(remaining / monthly_pace)

    needed_per_month = None
    deadline = goal.get("deadline") or ""
    if deadline and remaining > 0:
        months_left = max((pd.Period(deadline[:7], "M") - this_month).n, 1)
        needed_per_month = remaining / months_left

    coverage = None
    if goal.get("emergency"):
        spent = txns[(txns["type"] == cl.EXPENSE) & txns["month"].isin(last_three)]
        monthly_expenses = float(spent["amount"].sum()) / max(spent["month"].nunique(), 1)
        coverage = saved / monthly_expenses if monthly_expenses else None

    return {
        "name": goal["name"], "target": target, "saved": round(saved, 2), "remaining": round(remaining, 2),
        "share": (saved / target) if target else None, "deposits": round(deposits, 2),
        "withdrawals": round(withdrawals, 2), "monthly_pace": round(monthly_pace, 2), "eta": eta,
        "deadline": deadline, "needed_per_month": None if needed_per_month is None else round(needed_per_month, 2),
        "coverage_months": coverage, "emergency": bool(goal.get("emergency")),
    }


def saved_in_month(txns: pd.DataFrame, goal_names: list[str], month: pd.Period) -> float:
    """Net amount moved into the goals during `month`."""
    sub = txns[txns["category"].isin(goal_names) & (txns["month"] == month)]
    return float(sub.loc[sub["type"] == cl.TRANSFER, "amount"].sum() - sub.loc[sub["type"] == cl.USED_SAVINGS, "amount"].sum())

"""Data layer: Google Sheets as the database.

The spreadsheet has three tabs (created automatically if missing):
  - Transactions: id | date | type | cost_class | category | description | amount | key
  - Rules: pattern | type | cost_class | category  (learned when importing bank statements)
  - Budget: category | amount | since
    Each row says "from month `since` (YYYY-MM) on, this category has this budget".
    An empty `since` = always. The budget of a month is, for each category, the most recent row
    with since <= that month. Amount 0 = no budget.

Sheets created by older versions (Spanish tab names, headers and values) are migrated
automatically the first time the app opens them; every migrated tab is copied first.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

import gspread
import pandas as pd
import streamlit as st

TRANSACTIONS = "Transactions"
BUDGET = "Budget"
RULES = "Rules"
# "key" and "since" were added later: they go last.
# "key" identifies transactions imported from a bank statement (avoids duplicates).
TXN_COLS = ["id", "date", "type", "cost_class", "category", "description", "amount", "key"]
BUDGET_COLS = ["category", "amount", "since"]
RULE_COLS = ["pattern", "type", "cost_class", "category"]

ACCOUNT_FIELDS = ["project_id", "private_key_id", "private_key", "client_email", "client_id"]

# ---------- Migration from the Spanish schema ----------

LEGACY_TABS = {"Movimientos": TRANSACTIONS, "Presupuesto": BUDGET, "Reglas": RULES}
LEGACY_VALUES = {
    "Ingreso": "Income", "Gasto": "Expense", "Ahorro utilizado": "Used savings",
    "Transferencia": "Transfer", "Fijo": "Fixed",
}
# Columns (0-based) whose values are type/class codes, per new tab name.
VALUE_COLUMNS = {TRANSACTIONS: (2, 3), RULES: (1, 2)}
HEADERS = {TRANSACTIONS: TXN_COLS, BUDGET: BUDGET_COLS, RULES: RULE_COLS}


def _col_letter(index: int) -> str:
    return chr(ord("A") + index)


def migrate_legacy_schema(workbook) -> list[str]:
    """Rename Spanish tabs/headers/values to English. Returns the names of the tabs migrated.

    For each old tab: (1) copy it as ``backup_<name>_<date>``, (2) rewrite the header and the
    type/class values, (3) rename it. The rename comes last, so a failure halfway is retried on
    the next open without losing anything.
    """
    sheets = {w.title: w for w in workbook.worksheets()}
    migrated = []
    for old, new in LEGACY_TABS.items():
        if old not in sheets or new in sheets:
            continue
        ws = sheets[old]
        backup = f"backup_{old}_{datetime.now():%Y%m%d}"
        while backup in sheets:
            backup += "_"
        sheets[backup] = workbook.duplicate_sheet(ws.id, new_sheet_name=backup)

        ws.update([HEADERS[new]], "A1", value_input_option="RAW")
        for col in VALUE_COLUMNS.get(new, ()):
            letter = _col_letter(col)
            values = ws.get(f"{letter}2:{letter}")
            if values:
                converted = [[LEGACY_VALUES.get(str(r[0]).strip(), r[0]) if r else ""] for r in values]
                ws.update(converted, f"{letter}2", value_input_option="RAW")
        ws.update_title(new)
        sheets[new] = ws
        migrated.append(old)
    return migrated


# ---------- Connection ----------

def missing_fields() -> list[str]:
    """Fields of secrets.toml that are empty or still hold the example value."""
    try:
        account = st.secrets.get("gcp_service_account", {})
        sheet_id = st.secrets.get("spreadsheet_id", "")
    except Exception:  # there is no .streamlit/secrets.toml
        return ["spreadsheet_id"] + ACCOUNT_FIELDS
    missing = [] if sheet_id and "PASTE_YOUR" not in sheet_id and "PEGA_AQUI" not in sheet_id else ["spreadsheet_id"]
    for field in ACCOUNT_FIELDS:
        value = str(account.get(field, "")).strip()
        if not value or "..." in value:
            missing.append(field)
    return missing


def credentials_configured() -> bool:
    return not missing_fields()


@st.cache_resource
def _workbook() -> gspread.Spreadsheet:
    client = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
    workbook = client.open_by_key(st.secrets["spreadsheet_id"])
    migrate_legacy_schema(workbook)
    _ensure_tab(workbook, TRANSACTIONS, TXN_COLS)
    _ensure_tab(workbook, BUDGET, BUDGET_COLS)
    _ensure_tab(workbook, RULES, RULE_COLS)
    return workbook


def _ensure_tab(workbook: gspread.Spreadsheet, name: str, columns: list[str]) -> None:
    try:
        sheet = workbook.worksheet(name)
    except gspread.WorksheetNotFound:
        sheet = workbook.add_worksheet(title=name, rows=1000, cols=len(columns))
    if sheet.col_count < len(columns):  # tab created before new columns were added
        sheet.add_cols(len(columns) - sheet.col_count)
    if sheet.row_values(1) != columns:
        sheet.update([columns], "A1")


def _sheet(name: str) -> gspread.Worksheet:
    return _workbook().worksheet(name)


# ---------- Reading (cached for 60 s; cleared when writing) ----------

@st.cache_data(ttl=60)
def read_transactions() -> pd.DataFrame:
    rows = _sheet(TRANSACTIONS).get_all_records(expected_headers=TXN_COLS)
    df = pd.DataFrame(rows, columns=TXN_COLS)
    df["id"] = df["id"].astype(str)
    df["key"] = df["key"].astype(str)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0)
    return df.dropna(subset=["date"])


@st.cache_data(ttl=60)
def read_budget() -> pd.DataFrame:
    rows = _sheet(BUDGET).get_all_records(expected_headers=BUDGET_COLS)
    df = pd.DataFrame(rows, columns=BUDGET_COLS)
    df["category"] = df["category"].astype(str).str.strip()
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0)
    df["since"] = df["since"].fillna("").astype(str).str.strip()
    return df[df["category"] != ""]


@st.cache_data(ttl=60)
def read_rules() -> list[dict]:
    """Learned classification rules: [{pattern, type, cost_class, category}]."""
    rows = _sheet(RULES).get_all_records(expected_headers=RULE_COLS)
    rules = [{c: str(r[c]).strip() for c in RULE_COLS} for r in rows]
    return [r for r in rules if r["pattern"] and r["category"]]


def budget_for_month(history: pd.DataFrame, month: pd.Period) -> pd.DataFrame:
    """Budget in force in `month`: [category, amount], only amounts > 0."""
    key = str(month)  # "YYYY-MM"; "" (always) sorts before any month
    in_force = history[history["since"] <= key].sort_values("since")
    latest = in_force.groupby("category", as_index=False).last()
    return latest.loc[latest["amount"] > 0, ["category", "amount"]].reset_index(drop=True)


def _invalidate() -> None:
    read_transactions.clear()
    read_budget.clear()
    read_rules.clear()


# ---------- Writing ----------

def save_rules(new_rules: list[dict]) -> None:
    """Add rules (pattern, type, cost_class, category); a repeated pattern replaces the old one."""
    by_pattern = {r["pattern"].upper(): r for r in read_rules()}
    for r in new_rules:
        by_pattern[r["pattern"].strip().upper()] = {
            "pattern": r["pattern"].strip().upper(), "type": r["type"],
            "cost_class": r["cost_class"], "category": r["category"],
        }
    rows = [[r[c] for c in RULE_COLS] for r in sorted(by_pattern.values(), key=lambda r: r["pattern"])]
    sheet = _sheet(RULES)
    sheet.batch_clear(["A2:D"])
    if rows:
        sheet.update(rows, "A2", value_input_option="RAW")
    _invalidate()


def add_transactions(txns: list[dict]) -> None:
    """txns: dicts with date, type, cost_class, category, description, amount (and key, optional)."""
    rows = [
        [
            uuid.uuid4().hex[:12],
            t["date"].isoformat() if isinstance(t["date"], date) else str(t["date"]),
            t["type"],
            t["cost_class"],
            t["category"],
            t["description"],
            float(t["amount"]),
            t.get("key", ""),
        ]
        for t in txns
    ]
    if rows:
        _sheet(TRANSACTIONS).append_rows(rows, value_input_option="RAW")
        _invalidate()


def update_transactions(changes: list[dict]) -> int:
    """Change type, class and category of existing transactions (by `id`).

    Date, description and amount are never touched. Returns how many were updated.
    """
    assert TXN_COLS[2:5] == ["type", "cost_class", "category"]  # contiguous columns C:E
    sheet = _sheet(TRANSACTIONS)
    row_of = {v: i for i, v in enumerate(sheet.col_values(1), start=1)}
    data = []
    for c in changes:
        row = row_of.get(str(c["id"]))
        if row:
            data.append({"range": f"C{row}:E{row}", "values": [[c["type"], c["cost_class"], c["category"]]]})
    if data:
        sheet.batch_update(data, value_input_option="RAW")
    _invalidate()
    return len(data)


def delete_transaction(txn_id: str) -> None:
    sheet = _sheet(TRANSACTIONS)
    cell = sheet.find(txn_id, in_column=1)
    if cell is not None:
        sheet.delete_rows(cell.row)
    _invalidate()


def save_budget(month: pd.Period, edited: pd.DataFrame, only_this_month: bool = False) -> int:
    """Save the edited budget for `month` (applies from that month on).

    With `only_this_month`, the change holds for `month` only: a row is also added for the next
    month that restores what it already had there (unless that month has its own value).

    Only the categories that differ from the budget in force are recorded; removed ones are saved
    with amount 0. Previous months are never touched. Returns how many categories changed.
    """
    read_budget.clear()
    history = read_budget()
    in_force = budget_for_month(history, month)
    current = dict(zip(in_force["category"], in_force["amount"]))

    edited = edited.dropna(subset=["category"]).copy()
    edited["category"] = edited["category"].astype(str).str.strip()
    edited = edited[edited["category"] != ""]
    new = {c: float(a or 0) for c, a in zip(edited["category"], pd.to_numeric(edited["amount"], errors="coerce").fillna(0))}

    changes = {c: a for c, a in new.items() if round(current.get(c, 0.0), 2) != round(a, 2)}
    changes |= {c: 0.0 for c in current if c not in new}
    if not changes:
        return 0

    key = str(month)
    # If that category already had a change in this same month, it is replaced.
    rest = history[~((history["since"] == key) & history["category"].isin(changes))]
    rows = [[c, float(a), s] for c, a, s in zip(rest["category"], rest["amount"], rest["since"])]
    rows += [[c, a, key] for c, a in changes.items()]
    if only_this_month:
        following = str(month + 1)
        nxt = budget_for_month(history, month + 1)  # what next month would hold without this change
        nxt = dict(zip(nxt["category"], nxt["amount"]))
        already_defined = set(history.loc[history["since"] == following, "category"])
        rows += [
            [c, float(nxt.get(c, 0.0)), following]
            for c, a in changes.items()
            if c not in already_defined and round(nxt.get(c, 0.0), 2) != round(a, 2)
        ]
    rows.sort(key=lambda r: (r[2], r[0]))

    sheet = _sheet(BUDGET)
    sheet.batch_clear(["A2:C"])
    sheet.update(rows, "A2", value_input_option="RAW")
    _invalidate()
    return len(changes)

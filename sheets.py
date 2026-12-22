"""Data layer: Google Sheets as the database.

The spreadsheet has five tabs (created automatically if missing):
  - Transactions: id | date | type | cost_class | category | description | amount | key
  - Rules: pattern | type | cost_class | category  (learned when importing bank statements)
  - Goals: name | target | saved_before | deadline | emergency
    A savings goal. What has been saved is `saved_before` plus the transactions whose category
    is the goal's name (type Transfer adds, type Used savings subtracts).
  - Imports: id | imported_at | file | period | count | keys
    One row per bank statement import, so it can be undone (`keys` are the transaction keys).
  - Budget: category | amount | since
    Each row says "from month `since` (YYYY-MM) on, this category has this budget".
    An empty `since` = always. The budget of a month is, for each category, the most recent row
    with since <= that month. Amount 0 = no budget.

Sheets created by older versions (Spanish tab names, headers and values) are migrated
automatically the first time the app opens them; every migrated tab is copied first.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import gspread
import pandas as pd
import streamlit as st

TRANSACTIONS = "Transactions"
BUDGET = "Budget"
RULES = "Rules"
GOALS = "Goals"
IMPORTS = "Imports"
TRASH = "Trash"
# "key" and "since" were added later: they go last.
# "key" identifies transactions imported from a bank statement (avoids duplicates).
TXN_COLS = ["id", "date", "type", "cost_class", "category", "description", "amount", "key"]
BUDGET_COLS = ["category", "amount", "since"]
RULE_COLS = ["pattern", "type", "cost_class", "category"]
GOAL_COLS = ["name", "target", "saved_before", "deadline", "emergency"]
IMPORT_COLS = ["id", "imported_at", "file", "period", "count", "keys"]
TRASH_COLS = ["batch_id", "deleted_at", "month", *TXN_COLS]  # deleted months wait here to be restored
TRASH_DAYS = 30  # how long a deleted month can be restored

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
    _ensure_tab(workbook, GOALS, GOAL_COLS)
    _ensure_tab(workbook, IMPORTS, IMPORT_COLS)
    _ensure_tab(workbook, TRASH, TRASH_COLS)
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


@st.cache_data(ttl=60)
def read_goals() -> pd.DataFrame:
    """Savings goals: name, target, saved_before, deadline ("YYYY-MM-DD" or ""), emergency (bool)."""
    rows = _sheet(GOALS).get_all_records(expected_headers=GOAL_COLS)
    df = pd.DataFrame(rows, columns=GOAL_COLS)
    df["name"] = df["name"].astype(str).str.strip()
    df["target"] = pd.to_numeric(df["target"], errors="coerce").fillna(0.0)
    df["saved_before"] = pd.to_numeric(df["saved_before"], errors="coerce").fillna(0.0)
    df["deadline"] = df["deadline"].fillna("").astype(str).str.strip()
    df["emergency"] = df["emergency"].astype(str).str.strip().str.lower().isin(["yes", "true", "1", "y", "si", "sí"])
    return df[df["name"] != ""].reset_index(drop=True)


@st.cache_data(ttl=60)
def read_imports() -> pd.DataFrame:
    """Logged imports, newest first: id, imported_at, file, period, count, keys (list)."""
    rows = _sheet(IMPORTS).get_all_records(expected_headers=IMPORT_COLS)
    df = pd.DataFrame(rows, columns=IMPORT_COLS)
    df["id"] = df["id"].astype(str)
    df["count"] = pd.to_numeric(df["count"], errors="coerce").fillna(0).astype(int)
    df["keys"] = df["keys"].astype(str).map(lambda k: [x for x in k.split(",") if x])
    return df[df["id"] != ""].iloc[::-1].reset_index(drop=True)


@st.cache_data(ttl=60)
def read_trash() -> pd.DataFrame:
    """Rows of deleted months still in the trash: batch_id, deleted_at (datetime), month, then TXN_COLS."""
    rows = _sheet(TRASH).get_all_records(expected_headers=TRASH_COLS)
    df = pd.DataFrame(rows, columns=TRASH_COLS)
    df["batch_id"] = df["batch_id"].astype(str)
    df["deleted_at"] = pd.to_datetime(df["deleted_at"], errors="coerce")
    for col in ("month", "id", "key"):
        df[col] = df[col].astype(str)
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0)
    return df[df["batch_id"] != ""].reset_index(drop=True)


def trash_batches(trash: pd.DataFrame, now: datetime | None = None) -> pd.DataFrame:
    """One row per deleted month: batch_id, month, deleted_at, count, expires_at (newest first)."""
    cols = ["batch_id", "month", "deleted_at", "count", "expires_at"]
    if trash.empty:
        return pd.DataFrame(columns=cols)
    out = (trash.groupby("batch_id", as_index=False)
           .agg(month=("month", "first"), deleted_at=("deleted_at", "first"), count=("id", "size")))
    out["expires_at"] = out["deleted_at"] + timedelta(days=TRASH_DAYS)
    return out.sort_values("deleted_at", ascending=False).reset_index(drop=True)[cols]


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
    read_goals.clear()
    read_imports.clear()
    read_trash.clear()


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


def _number(value) -> float:
    """A cell value as a float; empty or invalid becomes 0 (never NaN)."""
    number = pd.to_numeric(value, errors="coerce")
    return 0.0 if pd.isna(number) else float(number)


def save_goals(edited: pd.DataFrame) -> int:
    """Replace all goals with the edited table. Rows without a name are dropped. Returns how many were saved."""
    rows = []
    for r in edited.to_dict("records"):
        name = str(r.get("name") or "").strip()
        if not name:
            continue
        deadline = r.get("deadline")
        deadline = "" if deadline is None or pd.isna(deadline) or deadline == "" else str(pd.to_datetime(deadline).date())
        rows.append([
            name, _number(r.get("target")), _number(r.get("saved_before")),
            deadline, "yes" if r.get("emergency") else "",
        ])
    sheet = _sheet(GOALS)
    sheet.batch_clear(["A2:E"])
    if rows:
        sheet.update(rows, "A2", value_input_option="RAW")
    _invalidate()
    return len(rows)


def log_import(file: str, period: str, keys: list[str]) -> str:
    """Record an import so it can be undone later. Returns its id."""
    import_id = uuid.uuid4().hex[:8]
    _sheet(IMPORTS).append_rows(
        [[import_id, datetime.now().isoformat(timespec="seconds"), file, period, len(keys), ",".join(keys)]],
        value_input_option="RAW",
    )
    _invalidate()
    return import_id


def _contiguous_ranges(rows: list[int]) -> list[tuple[int, int]]:
    """[3, 4, 5, 9] -> [(3, 5), (9, 9)] (1-based, inclusive)."""
    ranges: list[tuple[int, int]] = []
    for r in sorted(rows):
        if ranges and r == ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], r)
        else:
            ranges.append((r, r))
    return ranges


def _delete_rows(sheet, rows: list[int]) -> None:
    """Delete rows (1-based numbers) in one batched request, bottom ranges first so indexes above do not move."""
    requests = [
        {"deleteDimension": {"range": {"sheetId": sheet.id, "dimension": "ROWS",
                                       "startIndex": first - 1, "endIndex": last}}}
        for first, last in reversed(_contiguous_ranges(rows))
    ]
    if requests:
        _workbook().batch_update({"requests": requests})


def undo_import(import_id: str) -> int:
    """Delete the transactions of a logged import and its log row. Returns how many transactions went.

    The rules learned during that import are kept (they only help to classify the next statements).
    """
    log = read_imports()
    entry = log[log["id"] == str(import_id)]
    if entry.empty:
        return 0
    keys = set(entry.iloc[0]["keys"])

    txn_sheet = _sheet(TRANSACTIONS)
    key_col = TXN_COLS.index("key") + 1
    rows = [i for i, k in enumerate(txn_sheet.col_values(key_col), start=1) if i > 1 and k in keys]
    _delete_rows(txn_sheet, rows)

    log_sheet = _sheet(IMPORTS)
    cell = log_sheet.find(str(import_id), in_column=1)
    if cell is not None:
        log_sheet.delete_rows(cell.row)
    _invalidate()
    return len(rows)


def delete_month(month: pd.Period, now: datetime | None = None) -> int:
    """Move every transaction of `month` to the trash and delete it from Transactions.

    The copy is written first: if deleting fails, the copy is removed again so nothing is lost or
    left half done. Returns how many transactions were moved. Budget, rules and goals are untouched.
    """
    txns = read_transactions()
    mine = txns[txns["date"].dt.to_period("M") == month]
    if mine.empty:
        return 0
    now = now or datetime.now()
    batch_id = uuid.uuid4().hex[:8]
    stamp = now.isoformat(timespec="seconds")
    backup = [[batch_id, stamp, str(month), r.id, r.date.date().isoformat(), r.type, r.cost_class,
               r.category, r.description, float(r.amount), r.key] for r in mine.itertuples()]
    trash_sheet = _sheet(TRASH)
    trash_sheet.append_rows(backup, value_input_option="RAW")
    try:
        txn_sheet = _sheet(TRANSACTIONS)
        wanted = set(mine["id"])
        rows = [i for i, v in enumerate(txn_sheet.col_values(TXN_COLS.index("id") + 1), start=1)
                if i > 1 and v in wanted]
        _delete_rows(txn_sheet, rows)
    except Exception:
        _remove_trash_batch(batch_id)  # undo the copy; the transactions are still where they were
        raise
    finally:
        _invalidate()
    return len(backup)


def _remove_trash_batch(batch_id: str) -> None:
    sheet = _sheet(TRASH)
    rows = [i for i, v in enumerate(sheet.col_values(1), start=1) if i > 1 and v == batch_id]
    _delete_rows(sheet, rows)


def restore_batch(batch_id: str) -> tuple[int, int]:
    """Put a deleted month back. Returns (restored, skipped): a transaction is skipped when the
    same id or bank key is already in Transactions (e.g. you re-imported the statement meanwhile)."""
    trash = read_trash()
    batch = trash[trash["batch_id"] == str(batch_id)]
    if batch.empty:
        return 0, 0
    current = read_transactions()
    ids = set(current["id"])
    keys = set(current["key"]) - {""}
    rows = []
    for r in batch.itertuples():
        if r.id in ids or (r.key and r.key in keys):
            continue
        rows.append([r.id, str(r.date), r.type, r.cost_class, r.category, r.description, float(r.amount), r.key])
    if rows:
        _sheet(TRANSACTIONS).append_rows(rows, value_input_option="RAW")
    _remove_trash_batch(str(batch_id))
    _invalidate()
    return len(rows), len(batch) - len(rows)


def purge_trash(now: datetime | None = None) -> int:
    """Permanently drop the trash rows older than TRASH_DAYS. Returns how many went."""
    trash = read_trash()
    if trash.empty:
        return 0
    limit = (now or datetime.now()) - timedelta(days=TRASH_DAYS)
    old = set(trash.loc[trash["deleted_at"] < limit, "batch_id"])
    if not old:
        return 0
    sheet = _sheet(TRASH)
    rows = [i for i, v in enumerate(sheet.col_values(1), start=1) if i > 1 and v in old]
    _delete_rows(sheet, rows)
    _invalidate()
    return len(rows)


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

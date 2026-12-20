"""sheets.py with fake sheets (never touches Google)."""

import copy
import sys
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sheets  # noqa: E402


class FakeSheet:
    def __init__(self, ids):
        self._ids = ids
        self.batches = []

    def col_values(self, col):
        return self._ids

    def batch_update(self, data, value_input_option=None):
        self.batches.append((data, value_input_option))


class UpdateTransactionsTest(unittest.TestCase):
    def test_writes_only_type_class_category_in_the_right_row(self):
        sheet = FakeSheet(["id", "aaa", "bbb", "ccc"])
        with mock.patch.object(sheets, "_sheet", return_value=sheet), mock.patch.object(sheets, "_invalidate"):
            n = sheets.update_transactions([
                {"id": "ccc", "type": "Expense", "cost_class": "Fixed", "category": "Gym"},
                {"id": "zzz", "type": "Expense", "cost_class": "Fixed", "category": "X"},  # does not exist: ignored
            ])
        self.assertEqual(n, 1)
        data, mode = sheet.batches[0]
        self.assertEqual(data, [{"range": "C4:E4", "values": [["Expense", "Fixed", "Gym"]]}])
        self.assertEqual(mode, "RAW")

    def test_no_changes_writes_nothing(self):
        sheet = FakeSheet(["id"])
        with mock.patch.object(sheets, "_sheet", return_value=sheet), mock.patch.object(sheets, "_invalidate"):
            self.assertEqual(sheets.update_transactions([]), 0)
        self.assertEqual(sheet.batches, [])


class BudgetSheet:
    def __init__(self):
        self.rows = None

    def batch_clear(self, ranges):
        pass

    def update(self, rows, cell, value_input_option=None):
        self.rows = rows


class BudgetPerMonthTest(unittest.TestCase):
    def save(self, history, month, edited, only_this_month):
        sheet = BudgetSheet()
        hist = pd.DataFrame(history, columns=["category", "amount", "since"])
        with mock.patch.object(sheets, "_sheet", return_value=sheet), mock.patch.object(sheets, "_invalidate"), \
                mock.patch.object(sheets, "read_budget", return_value=hist) as read:
            read.clear = lambda: None
            n = sheets.save_budget(pd.Period(month, "M"), pd.DataFrame(edited, columns=["category", "amount"]),
                                   only_this_month)
        return n, sheet.rows

    def test_only_this_month_restores_the_value_next_month(self):
        n, rows = self.save([["Food", 100.0, ""]], "2026-12", [["Food", 200.0]], True)
        self.assertEqual(n, 1)
        self.assertEqual(rows, [["Food", 100.0, ""], ["Food", 200.0, "2026-12"], ["Food", 100.0, "2027-01"]])

    def test_from_this_month_does_not_restore(self):
        _, rows = self.save([["Food", 100.0, ""]], "2026-12", [["Food", 200.0]], False)
        self.assertEqual(rows, [["Food", 100.0, ""], ["Food", 200.0, "2026-12"]])

    def test_respects_a_change_already_scheduled_for_next_month(self):
        _, rows = self.save([["Food", 100.0, ""], ["Food", 150.0, "2027-01"]], "2026-12", [["Food", 200.0]], True)
        self.assertEqual(rows, [["Food", 100.0, ""], ["Food", 200.0, "2026-12"], ["Food", 150.0, "2027-01"]])

    def test_new_category_only_this_month_goes_back_to_zero(self):
        _, rows = self.save([["Food", 100.0, ""]], "2026-12", [["Food", 100.0], ["Trip", 300.0]], True)
        self.assertIn(["Trip", 300.0, "2026-12"], rows)
        self.assertIn(["Trip", 0.0, "2027-01"], rows)


class MigrationSheet:
    """A tab with its cells as a list of rows."""

    def __init__(self, title, sheet_id, grid):
        self.title, self.id, self.grid = title, sheet_id, grid

    @staticmethod
    def _split(cell):
        letters = "".join(ch for ch in cell if ch.isalpha())
        digits = "".join(ch for ch in cell if ch.isdigit())
        return ord(letters) - ord("A"), (int(digits) - 1 if digits else 0)

    def update(self, values, cell, value_input_option=None):
        col, row = self._split(cell)
        for i, vals in enumerate(values):
            while len(self.grid) <= row + i:
                self.grid.append([])
            line = self.grid[row + i]
            while len(line) < col + len(vals):
                line.append("")
            line[col:col + len(vals)] = vals

    def get(self, rng):
        start = rng.split(":")[0]
        col, row = self._split(start)
        return [[line[col]] if len(line) > col and line[col] != "" else [] for line in self.grid[row:]]

    def update_title(self, title):
        self.title = title


class MigrationWorkbook:
    def __init__(self, tabs):
        self.tabs = tabs

    def worksheets(self):
        return list(self.tabs)

    def duplicate_sheet(self, sheet_id, new_sheet_name):
        source = next(t for t in self.tabs if t.id == sheet_id)
        copy_ = MigrationSheet(new_sheet_name, 100 + len(self.tabs), copy.deepcopy(source.grid))
        self.tabs.append(copy_)
        return copy_


class MigrationTest(unittest.TestCase):
    def legacy_workbook(self):
        return MigrationWorkbook([
            MigrationSheet("Movimientos", 1, [
                ["id", "fecha", "tipo", "clase", "categoria", "descripcion", "monto", "clave"],
                ["a1", "2026-11-01", "Gasto", "Fijo", "Vivienda", "Alquiler", 1100, ""],
                ["a2", "2026-11-02", "Ahorro utilizado", "—", "Ahorros utilizados", "", 400, "bg_x"],
                ["a3", "2026-11-03", "Ingreso", "—", "Salario", "", 3550, ""],
                ["a4", "2026-11-04", "Transferencia", "—", "Pago de tarjeta", "", 50, ""],
                ["a5", "2026-11-05", "Gasto", "Variable", "Comida", "", 20, ""],
            ]),
            MigrationSheet("Presupuesto", 2, [["categoria", "monto", "desde"], ["Vivienda", 1100, ""]]),
            MigrationSheet("Reglas", 3, [["patron", "tipo", "clase", "categoria"], ["UBER", "Gasto", "Variable", "Transporte"]]),
        ])

    def test_renames_tabs_headers_and_values_and_keeps_backups(self):
        wb = self.legacy_workbook()
        migrated = sheets.migrate_legacy_schema(wb)
        self.assertEqual(migrated, ["Movimientos", "Presupuesto", "Reglas"])
        titles = {t.title for t in wb.tabs}
        self.assertTrue({"Transactions", "Budget", "Rules"} <= titles)
        self.assertEqual(sum(t.startswith("backup_") for t in titles), 3)

        txns = next(t for t in wb.tabs if t.title == "Transactions")
        self.assertEqual(txns.grid[0], sheets.TXN_COLS)
        self.assertEqual([r[2] for r in txns.grid[1:]], ["Expense", "Used savings", "Income", "Transfer", "Expense"])
        self.assertEqual([r[3] for r in txns.grid[1:]], ["Fixed", "—", "—", "—", "Variable"])
        # everything else is untouched
        self.assertEqual(txns.grid[1][1:2] + txns.grid[1][4:], ["2026-11-01", "Vivienda", "Alquiler", 1100, ""])
        rules = next(t for t in wb.tabs if t.title == "Rules")
        self.assertEqual(rules.grid, [sheets.RULE_COLS, ["UBER", "Expense", "Variable", "Transporte"]])
        budget = next(t for t in wb.tabs if t.title == "Budget")
        self.assertEqual(budget.grid[0], sheets.BUDGET_COLS)

    def test_backups_keep_the_original_spanish_data(self):
        wb = self.legacy_workbook()
        sheets.migrate_legacy_schema(wb)
        backup = next(t for t in wb.tabs if t.title.startswith("backup_Movimientos"))
        self.assertEqual(backup.grid[0][1], "fecha")
        self.assertEqual(backup.grid[1][2], "Gasto")

    def test_second_run_does_nothing(self):
        wb = self.legacy_workbook()
        sheets.migrate_legacy_schema(wb)
        n_tabs = len(wb.tabs)
        self.assertEqual(sheets.migrate_legacy_schema(wb), [])
        self.assertEqual(len(wb.tabs), n_tabs)

    def test_new_sheets_are_left_alone(self):
        wb = MigrationWorkbook([MigrationSheet("Transactions", 1, [sheets.TXN_COLS])])
        self.assertEqual(sheets.migrate_legacy_schema(wb), [])
        self.assertEqual(len(wb.tabs), 1)


if __name__ == "__main__":
    unittest.main()

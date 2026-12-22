"""Smoke test of the whole interface with fake data (never touches Google), in both languages."""

import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import parser_bg  # noqa: E402
import sheets  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

TXNS = pd.DataFrame([
    {"id": "1", "date": "2026-12-01", "type": "Income", "cost_class": "—", "category": "Salary",
     "description": "ACH ACME", "amount": 2000.0, "key": "bg_a"},
    {"id": "2", "date": "2026-12-03", "type": "Expense", "cost_class": "Fixed", "category": "Rent",
     "description": "Rent", "amount": 800.0, "key": ""},
    {"id": "3", "date": "2026-12-05", "type": "Expense", "cost_class": "Variable", "category": "Food",
     "description": "Market", "amount": 120.5, "key": ""},
    {"id": "4", "date": "2026-12-06", "type": "Used savings", "cost_class": "—", "category": "Transfer",
     "description": "ENTRE CUENTAS", "amount": 300.0, "key": ""},
]).assign(date=lambda d: pd.to_datetime(d["date"]))
BUDGET = pd.DataFrame([{"category": "Food", "amount": 300.0, "since": ""}])
GOALS = pd.DataFrame([{"name": "Trip", "target": 1000.0, "saved_before": 200.0, "deadline": "2027-06-30", "emergency": False},
                      {"name": "Cushion", "target": 5000.0, "saved_before": 1500.0, "deadline": "", "emergency": True}])
IMPORTS = pd.DataFrame(columns=["id", "imported_at", "file", "period", "count", "keys"])
TRASH = pd.DataFrame(columns=sheets.TRASH_COLS)


class FakeUpload:
    file_id = "fake"

    def getvalue(self):
        return b"%PDF fake"


def fake_statement():
    st_ = parser_bg.Statement(account="00-00-00-000000-0", holder="ANA PEREZ", period=(2026, 12),
                              opening_balance=100.0, closing_balance=70.0)
    st_.transactions = [
        parser_bg.Transaction(date(2026, 12, 2), "SUPERMERCADO EJEMPLO-4111-22XX-XXXX-5678", -30.0, 70.0),
    ]
    return st_


def fake_backend():
    patches = []
    for name, value in (("read_transactions", TXNS), ("read_budget", BUDGET), ("read_rules", []),
                        ("read_goals", GOALS), ("read_imports", IMPORTS),
                        ("read_trash", TRASH), ("purge_trash", 0)):
        fn = mock.MagicMock(return_value=value)
        fn.clear = lambda: None
        patches.append(mock.patch.object(sheets, name, fn))
    patches.append(mock.patch.object(sheets, "credentials_configured", return_value=True))
    return patches


class AppSmokeTest(unittest.TestCase):
    def setUp(self):
        for p in fake_backend():
            p.start()
            self.addCleanup(p.stop)

    def run_app(self, lang=None, **kw):
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
        if lang:
            at.session_state["lang"] = lang
        return at.run()

    def test_english_and_spanish(self):
        for lang, tabs, title in (
            ("en", ["📊 Summary", "➕ Add", "📥 Import", "📋 Transactions", "🎯 Budget", "🏆 Goals"], "💰 Personal finance"),
            ("es", ["📊 Resumen", "➕ Registrar", "📥 Importar", "📋 Movimientos", "🎯 Presupuesto", "🏆 Metas"], "💰 Finanzas personales"),
        ):
            at = self.run_app(lang)
            self.assertEqual([e.value for e in at.exception], [], lang)
            self.assertEqual([t.label for t in at.tabs], tabs)
            self.assertEqual([t.value for t in at.title], [title])
            self.assertTrue(any("pf-grid" in m.value for m in at.markdown), "totals cards are drawn")

    def test_switching_language_in_the_sidebar(self):
        at = self.run_app("en")
        at.sidebar.selectbox(key="lang").select("es").run()
        self.assertEqual([t.value for t in at.title], ["💰 Finanzas personales"])

    def test_both_looks_render(self):
        for look in ("dark", "light"):
            at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
            at.session_state["theme"] = look
            at.run()
            self.assertEqual([e.value for e in at.exception], [], look)
            self.assertTrue(any("--pf-text" in m.value for m in at.markdown))

    def test_browser_language_is_the_default(self):
        with mock.patch("i18n.detect_language", return_value="es"):
            at = self.run_app()
        self.assertEqual([t.value for t in at.title], ["💰 Finanzas personales"])

    def test_delete_month_needs_checkbox_and_typed_month(self):
        at = self.run_app("en")
        month = at.sidebar.selectbox(key="selected_month").value
        label = f"{['January','February','March','April','May','June','July','August','September','October','November','December'][month.month - 1]} {month.year}".lower()
        button = lambda: next(b for b in at.button if b.label == "Delete the whole month")
        self.assertTrue(button().disabled)
        with mock.patch.object(sheets, "delete_month", return_value=3) as delete:
            at.checkbox[-1].check().run()
            self.assertTrue(button().disabled, "the checkbox alone is not enough")
            at.text_input[-1].input("wrong").run()
            self.assertTrue(button().disabled)
            at.text_input[-1].input(label).run()
            self.assertFalse(button().disabled)
            button().click().run()
            delete.assert_called_once_with(month)
        self.assertEqual([e.value for e in at.exception], [])

    def test_trash_lists_deleted_months_and_restores(self):
        trash = pd.DataFrame([{"batch_id": "b1", "deleted_at": pd.Timestamp.now() - pd.Timedelta(days=2), "month": "2026-10",
                               "id": "z", "date": "2026-10-02", "type": "Income", "cost_class": "—", "category": "Salary",
                               "description": "ACH", "amount": 10.0, "key": ""}])
        with mock.patch.object(sheets, "read_trash", return_value=trash), \
             mock.patch.object(sheets, "restore_batch", return_value=(1, 0)) as restore:
            at = self.run_app("en")
            self.assertEqual([e.value for e in at.exception], [])
            next(b for b in at.button if b.label == "Restore").click().run()
            restore.assert_called_once_with("b1")

    def test_import_flow_renders_in_both_languages(self):
        for lang in ("en", "es"):
            with mock.patch("streamlit.file_uploader", return_value=FakeUpload()), \
                 mock.patch.object(parser_bg, "read_pdf", return_value=fake_statement()):
                at = self.run_app(lang)
            self.assertEqual([e.value for e in at.exception], [], lang)
            labels = [m.label for m in at.metric]
            self.assertIn("New transactions" if lang == "en" else "Movimientos nuevos", labels)


if __name__ == "__main__":
    unittest.main()

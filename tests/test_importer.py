"""Tests with made-up data: python -m unittest discover tests"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import classifier as cl  # noqa: E402
import i18n  # noqa: E402
import parser_bg  # noqa: E402


def w(text, x0, top):
    return {"text": text, "x0": x0, "x1": x0 + 5 * len(text), "top": top}


def row(top, day, amount, balance, desc_lines=()):
    """Row with the date/amounts at `top`; `desc_lines`: [(text, top)] of the description."""
    words = [w(day, 30, top), w(amount, 690, top), w(balance, 780, top)]
    for text, t in desc_lines:
        words += [w(p, 120 + i * 40, t) for i, p in enumerate(text.split())]
    return words


def page(rows_, header=True):
    head = [w("Fecha", 30, 100), w("Descripción", 120, 100), w("Monto", 700, 100), w("Saldo", 780, 100)]
    return {"text": TEXT, "words": (head if header else []) + [p for r in rows_ for p in r]}


TEXT = (
    "CUENTA PRINCIPAL\n11-22-33-444444-5 REGULAR\nTitular ANA PEREZ LOPEZ\n"
    "Estado de cuenta noviembre 2026\nSaldo inicial Saldo final\n$100.00 $85.00\n"
)

ROWS = [
    # description on two lines: one above and one below the date
    row(150, "01-nov-2026", "-$10.00", "$90.00",
        [("TRANSFERENCIA A 123 ANA PEREZ LOPEZ", 143), ("ENTRE CUENTAS", 157)]),
    row(180, "02-nov-2026", "-$5.00", "$85.00", [("UBER RIDES-4111-22XX-XXXX-5678", 180)]),
    row(210, "02-dic-2026", "$1.00", "$86.00", [("INTERES", 210)]),
]


class ParserTest(unittest.TestCase):
    def test_reads_rows_header_and_continuations(self):
        s = parser_bg.parse([page(ROWS)])
        self.assertEqual(s.errors, [])
        self.assertEqual(s.holder, "ANA PEREZ LOPEZ")
        self.assertEqual(s.period, (2026, 11))
        self.assertEqual(len(s.transactions), 3)
        self.assertEqual(s.transactions[0].description, "TRANSFERENCIA A 123 ANA PEREZ LOPEZ ENTRE CUENTAS")
        self.assertEqual(s.transactions[0].amount, -10.0)
        self.assertTrue(s.transactions[2].out_of_period)

    def test_balance_that_does_not_add_up_is_an_error(self):
        bad = [row(150, "01-nov-2026", "-$10.00", "$95.00", [("COMPRA", 150)])]
        s = parser_bg.parse([page(bad)])
        self.assertTrue(any("does not add up" in x for x in s.errors))

    def test_different_closing_balance_is_an_error(self):
        s = parser_bg.parse([page(ROWS[:1])])  # ends at $90, the header says $85
        self.assertTrue(any("closing balance" in x for x in s.errors))

    def test_pdf_without_a_table(self):
        s = parser_bg.parse([{"text": "hello", "words": []}])
        self.assertTrue(s.errors)

    def test_key_tells_identical_charges_apart(self):
        a = [row(150, "01-nov-2026", "-$2.00", "$98.00", [("UBER", 150)]),
             row(180, "01-nov-2026", "-$2.00", "$96.00", [("UBER", 180)])]
        s = parser_bg.parse([page(a)])
        keys = {parser_bg.transaction_key(s, t) for t in s.transactions}
        self.assertEqual(len(keys), 2)

    def test_key_format_is_stable(self):
        # Keys already stored in sheets must keep matching: bank|account|date|description|cents|cents
        s = parser_bg.Statement(account="11-22-33-444444-5")
        t = parser_bg.Transaction(parser_bg.date(2026, 11, 2), "UBER", -5.0, 85.0)
        import hashlib
        base = "Banco General|11-22-33-444444-5|2026-11-02|UBER|-500|8500"
        self.assertEqual(parser_bg.transaction_key(s, t), "bg_" + hashlib.sha1(base.encode()).hexdigest()[:16])


class ClassifierTest(unittest.TestCase):
    H = "ANA PEREZ LOPEZ"

    def c(self, desc, amount, rules=(), names=None):
        return cl.classify(desc, amount, self.H, list(rules), names)

    def test_clean_removes_the_card(self):
        self.assertEqual(cl.clean("UBER RIDES-4111-22XX-XXXX-5678"), "UBER RIDES")
        self.assertEqual(cl.clean("SMARTFIT -I--4111-22XX-XXXX-5678"), "SMARTFIT")

    def test_own_transfer_and_card_payment(self):
        r = self.c("BANCA MOVIL TRANSFERENCIA A 1 ANA PEREZ LOPEZ ENTRE CUENTAS", -50)
        self.assertEqual((r.type, r.origin), ("Transfer", "builtin"))
        r = self.c("BANCA MOVIL PAGO VISA 4000-12XX-XXXX-1234 ANA PEREZ", -20)
        self.assertEqual(r.category, "Card payment")

    def test_money_coming_in_from_my_accounts_is_used_savings(self):
        r = self.c("BANCA MOVIL TRANSFERENCIA DE 1 ANA PEREZ LOPEZ ENTRE CUENTAS", 400)
        self.assertEqual((r.type, r.category, r.origin), ("Used savings", "Used savings", "builtin"))
        r = self.c("YAPPY BG DE ANA PEREZ LOPEZ", 100)
        self.assertEqual(r.type, "Used savings")
        self.assertEqual(cl.stored_amount("Used savings", 400), 400)
        self.assertEqual(cl.consistent("Used savings", "Fixed"), ("Used savings", "—"))

    def test_builtin_category_names_follow_the_language(self):
        card = "BANCA MOVIL PAGO VISA 4000-12XX-XXXX-1234 ANA PEREZ"
        for language, expected in (("en", "Card payment"), ("es", "Pago de tarjeta")):
            i18n.set_lang(language)
            self.addCleanup(i18n.set_lang, "en")
            self.assertEqual(self.c(card, -20, names=i18n.builtin_category_names()).category, expected)

    def test_namesake_is_not_an_own_transfer(self):
        r = self.c("YAPPY BG A PEREZ ANA MARIA", -5)  # another person: the full name does not match
        self.assertEqual(r.origin, "unclassified")

    def test_salary_and_interest(self):
        self.assertEqual(self.c("ACH XPRESS - ANA PEREZ LOPEZ", 900).category, "Salary")
        self.assertEqual(self.c("INTERES CUENTA DE AHORROS", 0.28).type, "Income")

    def test_user_rule_wins_the_most_specific(self):
        rules = [
            {"pattern": "UBER", "type": "Expense", "cost_class": "Variable", "category": "Transport"},
            {"pattern": "UBER EATS", "type": "Expense", "cost_class": "Variable", "category": "Restaurants"},
        ]
        self.assertEqual(self.c("UBER EATS-4111-22XX-XXXX-5678", -9, rules).category, "Restaurants")
        self.assertEqual(self.c("UBER RIDES-4111-22XX-XXXX-5678", -9, rules).category, "Transport")

    def test_merchant_refund_is_a_negative_expense(self):
        r = self.c("PedidosYa Market-4111-22XX-XXXX-5678", 47.34)
        self.assertEqual(r.type, "Expense")
        self.assertEqual(cl.stored_amount("Expense", 47.34), -47.34)
        self.assertEqual(cl.stored_amount("Expense", -10), 10)

    def test_credit_without_a_card_is_income(self):
        self.assertEqual(self.c("YAPPY CA DE JUAN", 12.31).type, "Income")


class I18nTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_lang, "en")

    def test_labels_round_trip(self):
        for kind, codes in (("type", cl.TYPES), ("class", cl.CLASSES)):
            for code in codes:
                self.assertEqual(i18n.code(kind, i18n.label(kind, code)), code)

    def test_unknown_codes_come_back_unchanged(self):
        self.assertEqual(i18n.label("type", "Mystery"), "Mystery")

    def test_labels_follow_the_language(self):
        i18n.set_lang("es")
        self.assertEqual(i18n.label("type", "Expense"), "Gasto")
        self.assertEqual(i18n.code("type", "Gasto"), "Expense")
        i18n.set_lang("en")
        self.assertEqual(i18n.label("type", "Expense"), "Expense")

    def test_browser_language_detection(self):
        self.assertEqual(i18n.detect_language("es-PA"), "es")
        self.assertEqual(i18n.detect_language("ES"), "es")
        self.assertEqual(i18n.detect_language("en-US"), "en")
        self.assertEqual(i18n.detect_language("fr-FR"), "en")
        self.assertEqual(i18n.detect_language(None), "en")

    def test_t_translates_and_fills_params(self):
        self.assertEqual(i18n.t("Save"), "Save")
        i18n.set_lang("es")
        self.assertEqual(i18n.t("Save"), "Guardar")
        self.assertEqual(i18n.t("Budget of {month}", month="Dic 2026"), "Presupuesto de Dic 2026")
        self.assertEqual(i18n.t("Not in the catalog"), "Not in the catalog")

    def test_msg_is_english_text_but_shows_in_the_current_language(self):
        m = i18n.msg("{n} already imported", n=3)
        self.assertEqual(str(m), "3 already imported")
        i18n.set_lang("es")
        self.assertEqual(i18n.show(m), "3 ya importados")
        self.assertEqual(i18n.show("plain"), "plain")
        import pickle
        self.assertEqual(i18n.show(pickle.loads(pickle.dumps(m))), "3 ya importados")

    def test_nested_msg_params_are_translated_too(self):
        m = i18n.msg("Could not read the row of {date}: \"{description}\".", date="01/12/2026",
                     description=i18n.msg("no description"))
        i18n.set_lang("es")
        self.assertIn("sin descripción", i18n.show(m))

    def test_every_text_in_the_code_has_a_spanish_translation(self):
        import ast
        root = Path(__file__).resolve().parent.parent
        used = set()
        for name in ("app.py", "import_ui.py", "theme.py", "parser_bg.py", "llm.py"):
            for node in ast.walk(ast.parse((root / name).read_text(encoding="utf-8"))):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                        and node.func.id in ("t", "msg")):
                    self.assertIsInstance(node.args[0], ast.Constant, f"{name}:{node.lineno} must be a literal")
                    used.add(node.args[0].value)
        spanish = i18n.STRINGS["es"]
        self.assertEqual(sorted(used - set(spanish)), [], "missing Spanish translation")
        self.assertEqual(sorted(set(spanish) - used), [], "translation of a text that is no longer used")

    def test_translations_keep_the_same_placeholders(self):
        import string
        fields = lambda text: sorted(f for _, f, _, _ in string.Formatter().parse(text) if f)  # noqa: E731
        for english, spanish in i18n.STRINGS["es"].items():
            self.assertEqual(fields(english), fields(spanish), english)


if __name__ == "__main__":
    unittest.main()

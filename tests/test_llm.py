"""Tests for llm.py with a fake client (never calls the API)."""

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import llm  # noqa: E402

T = "ANA PEREZ LOPEZ"


class FakeClient:
    def __init__(self, results=None, stop="end_turn", text=None):
        self.calls = []
        self._resp = NS(
            stop_reason=stop,
            content=[NS(type="text", text=text if text is not None else json.dumps({"results": results or []}))],
        )
        self.messages = NS(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        return self._resp


GROUPS = [
    {"pattern": "UBER RIDES", "times": 5, "total": -14.0},
    {"pattern": "YAPPY BG A HANLIANG DENG", "times": 3, "total": -6.8},
    {"pattern": "SMARTFIT", "times": 1, "total": -37.44},
]


class MaskTest(unittest.TestCase):
    def test_names_numbers_and_holder(self):
        self.assertEqual(llm.mask("YAPPY BG A HANLIANG DENG", T), "YAPPY BG A [PERSONA]")
        self.assertEqual(
            llm.mask("YAPPY BG A ANA MARIA ESCOBAR POR ABONO RELOJ", T),
            "YAPPY BG A [PERSONA] POR ABONO RELOJ",
        )
        self.assertEqual(
            llm.mask("BANCA MOVIL TRANSFERENCIA A 0123456789012 ANA PEREZ LOPEZ ENTRE CUENTAS", T),
            "BANCA MOVIL TRANSFERENCIA A [NUM] [TITULAR] ENTRE CUENTAS",
        )
        self.assertEqual(llm.mask("BANCA MOVIL PAGO VISA 4000-12XX-XXXX-1234 ANA", T), "BANCA MOVIL PAGO VISA [NUM] ANA")

    def test_ach_to_a_person_keeps_only_the_concept(self):
        s = llm.mask("ACH XPRESS A LUIS ORTEGA RENTA CUARTO NOVIEMBRE 15", T)
        self.assertEqual(s, "ACH XPRESS A [PERSONA] RENTA CUARTO")
        self.assertNotIn("LUIS", s)

    def test_namesake_is_treated_as_a_person(self):
        # same words as the holder in another order: must NOT look like the holder
        self.assertEqual(llm.mask("YAPPY BG A LOPEZ PEREZ ANA", T), "YAPPY BG A [PERSONA]")

    def test_merchant_is_left_alone(self):
        self.assertEqual(llm.mask("UBER RIDES", T), "UBER RIDES")
        self.assertEqual(llm.mask("PAGO YAPPY BG A DULCECAFE", T), "PAGO YAPPY BG A DULCECAFE")

    def test_nothing_private_reaches_the_prompt(self):
        c = FakeClient([])
        llm.suggest(
            GROUPS + [{"pattern": "ACH XPRESS A LUIS ORTEGA RENTA", "times": 2, "total": -310}], T,
            ["Transport"],
            [{"pattern": "YAPPY BG A JUAN PEREZ", "type": "Expense", "cost_class": "Variable", "category": "Food"}],
            client=c,
        )
        sent = json.dumps(c.calls[0]["messages"], ensure_ascii=False)
        for secret in ("HANLIANG", "DENG", "LUIS", "ORTEGA", "JUAN", "ANA PEREZ"):
            self.assertNotIn(secret, sent)


class SendableTest(unittest.TestCase):
    def test_skips_transfers_to_people_without_context(self):
        g = [{"pattern": "YAPPY BG A JUAN PEREZ", "times": 1, "total": -5},
             {"pattern": "YAPPY BG A JUAN PEREZ POR PIZZA", "times": 1, "total": -5},
             {"pattern": "UBER RIDES", "times": 1, "total": -5}]
        self.assertEqual([x["pattern"] for x in llm.sendable(g, T)], [g[1]["pattern"], "UBER RIDES"])


class SuggestTest(unittest.TestCase):
    def test_maps_by_id_and_fixes_the_class(self):
        # ids refer to what was sent: the Yappy to a person is left out, so SMARTFIT is id 1
        c = FakeClient([
            {"id": 0, "type": "Expense", "cost_class": "Variable", "category": "Transport"},
            {"id": 1, "type": "Expense", "cost_class": "—", "category": "Gym"},     # invalid class for an Expense
            {"id": 2, "type": "Expense", "cost_class": "Fixed", "category": "X"},   # id that does not exist
            {"id": 0, "type": "Expense", "cost_class": "Fixed", "category": ""},    # empty: ignored
        ])
        r = llm.suggest(GROUPS, T, ["Transport"], [], client=c)
        self.assertEqual(set(r), {"UBER RIDES", "SMARTFIT"})
        self.assertEqual(r["UBER RIDES"]["category"], "Transport")
        self.assertEqual(r["SMARTFIT"]["cost_class"], "Variable")
        self.assertEqual(c.calls[0]["model"], llm.DEFAULT_MODEL)

    def test_refusal_and_bad_response_are_readable_errors(self):
        with self.assertRaises(llm.AIError):
            llm.suggest(GROUPS, T, [], [], client=FakeClient(stop="refusal"))
        with self.assertRaises(llm.AIError):
            llm.suggest(GROUPS, T, [], [], client=FakeClient(text="not json"))

    def test_batches(self):
        many = [{"pattern": f"MERCHANT {i}", "times": 1, "total": -1.0} for i in range(llm.BATCH_SIZE + 5)]
        c = FakeClient([])
        llm.suggest(many, T, [], [], client=c)
        self.assertEqual(len(c.calls), 2)


if __name__ == "__main__":
    unittest.main()

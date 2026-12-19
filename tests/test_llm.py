"""Pruebas de llm.py con un cliente falso (no llama a la API)."""

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import llm  # noqa: E402

T = "ANA PEREZ LOPEZ"


class FakeCliente:
    def __init__(self, resultados=None, stop="end_turn", texto=None):
        self.llamadas = []
        self._resp = NS(
            stop_reason=stop,
            content=[NS(type="text", text=texto if texto is not None else json.dumps({"resultados": resultados or []}))],
        )
        self.messages = NS(create=self._create)

    def _create(self, **kw):
        self.llamadas.append(kw)
        return self._resp


GRUPOS = [
    {"patron": "UBER RIDES", "veces": 5, "total": -14.0},
    {"patron": "YAPPY BG A HANLIANG DENG", "veces": 3, "total": -6.8},
    {"patron": "SMARTFIT", "veces": 1, "total": -37.44},
]


class EnmascararTest(unittest.TestCase):
    def test_nombres_numeros_y_titular(self):
        self.assertEqual(llm.enmascarar("YAPPY BG A HANLIANG DENG", T), "YAPPY BG A [PERSONA]")
        self.assertEqual(
            llm.enmascarar("YAPPY BG A ANA MARIA ESCOBAR POR ABONO RELOJ", T),
            "YAPPY BG A [PERSONA] POR ABONO RELOJ",
        )
        self.assertEqual(
            llm.enmascarar("BANCA MOVIL TRANSFERENCIA A 0123456789012 ANA PEREZ LOPEZ ENTRE CUENTAS", T),
            "BANCA MOVIL TRANSFERENCIA A [NUM] [TITULAR] ENTRE CUENTAS",
        )
        self.assertEqual(llm.enmascarar("BANCA MOVIL PAGO VISA 4000-12XX-XXXX-1234 ANA", T), "BANCA MOVIL PAGO VISA [NUM] ANA")

    def test_ach_a_persona_conserva_solo_el_concepto(self):
        s = llm.enmascarar("ACH XPRESS A LUIS ORTEGA RENTA CUARTO NOVIEMBRE 15", T)
        self.assertEqual(s, "ACH XPRESS A [PERSONA] RENTA CUARTO")
        self.assertNotIn("LUIS", s)

    def test_homonimo_se_trata_como_persona(self):
        # mismas palabras que el titular en otro orden: NO debe parecer el titular
        self.assertEqual(llm.enmascarar("YAPPY BG A LOPEZ PEREZ ANA", T), "YAPPY BG A [PERSONA]")

    def test_comercio_no_se_toca(self):
        self.assertEqual(llm.enmascarar("UBER RIDES", T), "UBER RIDES")
        self.assertEqual(llm.enmascarar("PAGO YAPPY BG A DULCECAFE", T), "PAGO YAPPY BG A DULCECAFE")

    def test_nada_privado_llega_al_prompt(self):
        c = FakeCliente([])
        llm.sugerir(GRUPOS + [{"patron": "ACH XPRESS A LUIS ORTEGA RENTA", "veces": 2, "total": -310}], T,
                    ["Transporte"], [{"patron": "YAPPY BG A JUAN PEREZ", "tipo": "Gasto", "clase": "Variable", "categoria": "Comida"}],
                    cliente=c)
        enviado = json.dumps(c.llamadas[0]["messages"], ensure_ascii=False)
        for secreto in ("HANLIANG", "DENG", "LUIS", "ORTEGA", "JUAN", "ANA PEREZ"):
            self.assertNotIn(secreto, enviado)


class EnviablesTest(unittest.TestCase):
    def test_omite_transferencias_a_personas_sin_contexto(self):
        g = [{"patron": "YAPPY BG A JUAN PEREZ", "veces": 1, "total": -5},
             {"patron": "YAPPY BG A JUAN PEREZ POR PIZZA", "veces": 1, "total": -5},
             {"patron": "UBER RIDES", "veces": 1, "total": -5}]
        self.assertEqual([x["patron"] for x in llm.enviables(g, T)], [g[1]["patron"], "UBER RIDES"])


class SugerirTest(unittest.TestCase):
    def test_mapea_por_id_y_corrige_clase(self):
        # ids sobre lo enviado: el Yappy a una persona se omite, así que SMARTFIT es el id 1
        c = FakeCliente([
            {"id": 0, "tipo": "Gasto", "clase": "Variable", "categoria": "Transporte"},
            {"id": 1, "tipo": "Gasto", "clase": "—", "categoria": "Gimnasio"},       # clase inválida para Gasto
            {"id": 2, "tipo": "Gasto", "clase": "Fijo", "categoria": "X"},           # id inexistente
            {"id": 0, "tipo": "Gasto", "clase": "Fijo", "categoria": ""},            # vacío: se ignora
        ])
        r = llm.sugerir(GRUPOS, T, ["Transporte"], [], cliente=c)
        self.assertEqual(set(r), {"UBER RIDES", "SMARTFIT"})
        self.assertEqual(r["UBER RIDES"]["categoria"], "Transporte")
        self.assertEqual(r["SMARTFIT"]["clase"], "Variable")
        self.assertEqual(c.llamadas[0]["model"], llm.MODELO_POR_DEFECTO)

    def test_refusal_y_respuesta_mala_son_errores_legibles(self):
        with self.assertRaises(llm.ErrorIA):
            llm.sugerir(GRUPOS, T, [], [], cliente=FakeCliente(stop="refusal"))
        with self.assertRaises(llm.ErrorIA):
            llm.sugerir(GRUPOS, T, [], [], cliente=FakeCliente(texto="no es json"))

    def test_lotes(self):
        muchos = [{"patron": f"COMERCIO {i}", "veces": 1, "total": -1.0} for i in range(llm.LOTE + 5)]
        c = FakeCliente([])
        llm.sugerir(muchos, T, [], [], cliente=c)
        self.assertEqual(len(c.llamadas), 2)


if __name__ == "__main__":
    unittest.main()

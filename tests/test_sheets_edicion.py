"""actualizar_movimientos con una hoja falsa (no toca Google)."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sheets  # noqa: E402


class HojaFalsa:
    def __init__(self, ids):
        self._ids = ids
        self.lotes = []

    def col_values(self, col):
        return self._ids

    def batch_update(self, datos, value_input_option=None):
        self.lotes.append((datos, value_input_option))


class ActualizarTest(unittest.TestCase):
    def test_escribe_solo_tipo_clase_categoria_en_la_fila_correcta(self):
        hoja = HojaFalsa(["id", "aaa", "bbb", "ccc"])
        with mock.patch.object(sheets, "_hoja", return_value=hoja), mock.patch.object(sheets, "_invalidar"):
            n = sheets.actualizar_movimientos([
                {"id": "ccc", "tipo": "Gasto", "clase": "Fijo", "categoria": "Gimnasio"},
                {"id": "zzz", "tipo": "Gasto", "clase": "Fijo", "categoria": "X"},  # no existe: se ignora
            ])
        self.assertEqual(n, 1)
        datos, modo = hoja.lotes[0]
        self.assertEqual(datos, [{"range": "C4:E4", "values": [["Gasto", "Fijo", "Gimnasio"]]}])
        self.assertEqual(modo, "RAW")

    def test_sin_cambios_no_escribe(self):
        hoja = HojaFalsa(["id"])
        with mock.patch.object(sheets, "_hoja", return_value=hoja), mock.patch.object(sheets, "_invalidar"):
            self.assertEqual(sheets.actualizar_movimientos([]), 0)
        self.assertEqual(hoja.lotes, [])


class HojaPresupuesto:
    def __init__(self):
        self.filas = None

    def batch_clear(self, rangos):
        pass

    def update(self, filas, celda, value_input_option=None):
        self.filas = filas


class PresupuestoPorMesTest(unittest.TestCase):
    def guardar(self, historial, mes, editado, solo):
        import pandas as pd
        hoja = HojaPresupuesto()
        hist = pd.DataFrame(historial, columns=["categoria", "monto", "desde"])
        with mock.patch.object(sheets, "_hoja", return_value=hoja), mock.patch.object(sheets, "_invalidar"), \
                mock.patch.object(sheets, "leer_presupuesto", return_value=hist) as lp:
            lp.clear = lambda: None
            n = sheets.guardar_presupuesto(pd.Period(mes, "M"), pd.DataFrame(editado, columns=["categoria", "monto"]), solo)
        return n, hoja.filas

    def test_solo_este_mes_restituye_el_valor_el_mes_siguiente(self):
        n, filas = self.guardar([["Comida", 100.0, ""]], "2026-12", [["Comida", 200.0]], True)
        self.assertEqual(n, 1)
        self.assertEqual(filas, [["Comida", 100.0, ""], ["Comida", 200.0, "2026-12"], ["Comida", 100.0, "2027-01"]])

    def test_desde_este_mes_no_restituye(self):
        _, filas = self.guardar([["Comida", 100.0, ""]], "2026-12", [["Comida", 200.0]], False)
        self.assertEqual(filas, [["Comida", 100.0, ""], ["Comida", 200.0, "2026-12"]])

    def test_respeta_un_cambio_ya_programado_para_el_mes_siguiente(self):
        _, filas = self.guardar([["Comida", 100.0, ""], ["Comida", 150.0, "2027-01"]], "2026-12", [["Comida", 200.0]], True)
        self.assertEqual(filas, [["Comida", 100.0, ""], ["Comida", 200.0, "2026-12"], ["Comida", 150.0, "2027-01"]])

    def test_categoria_nueva_solo_este_mes_vuelve_a_cero(self):
        _, filas = self.guardar([["Comida", 100.0, ""]], "2026-12", [["Comida", 100.0], ["Viaje", 300.0]], True)
        self.assertIn(["Viaje", 300.0, "2026-12"], filas)
        self.assertIn(["Viaje", 0.0, "2027-01"], filas)


if __name__ == "__main__":
    unittest.main()

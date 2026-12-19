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


if __name__ == "__main__":
    unittest.main()

"""Pruebas con datos inventados: python -m unittest discover tests"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import clasificador as cl  # noqa: E402
import parser_bg  # noqa: E402


def w(text, x0, top):
    return {"text": text, "x0": x0, "x1": x0 + 5 * len(text), "top": top}


def fila(top, fecha, monto, saldo, desc_lineas=()):
    """Fila con fecha/montos en `top`; `desc_lineas`: [(texto, top)] de la descripción."""
    palabras = [w(fecha, 30, top), w(monto, 690, top), w(saldo, 780, top)]
    for texto, t in desc_lineas:
        palabras += [w(p, 120 + i * 40, t) for i, p in enumerate(texto.split())]
    return palabras


def pagina(filas_, header=True):
    cab = [w("Fecha", 30, 100), w("Descripción", 120, 100), w("Monto", 700, 100), w("Saldo", 780, 100)]
    return {"texto": TEXTO, "palabras": (cab if header else []) + [p for f in filas_ for p in f]}


TEXTO = (
    "CUENTA PRINCIPAL\n11-22-33-444444-5 REGULAR\nTitular ANA PEREZ LOPEZ\n"
    "Estado de cuenta noviembre 2026\nSaldo inicial Saldo final\n$100.00 $85.00\n"
)

FILAS = [
    # descripción en dos líneas: una arriba y otra abajo de la fecha
    fila(150, "01-nov-2026", "-$10.00", "$90.00",
         [("TRANSFERENCIA A 123 ANA PEREZ LOPEZ", 143), ("ENTRE CUENTAS", 157)]),
    fila(180, "02-nov-2026", "-$5.00", "$85.00", [("UBER RIDES-4111-22XX-XXXX-5678", 180)]),
    fila(210, "02-dic-2026", "$1.00", "$86.00", [("INTERES", 210)]),
]


class ParserTest(unittest.TestCase):
    def test_lee_filas_encabezado_y_continuaciones(self):
        e = parser_bg.parsear([pagina(FILAS)])
        self.assertEqual(e.errores, [])
        self.assertEqual(e.titular, "ANA PEREZ LOPEZ")
        self.assertEqual(e.periodo, (2026, 11))
        self.assertEqual(len(e.movimientos), 3)
        self.assertEqual(e.movimientos[0].descripcion, "TRANSFERENCIA A 123 ANA PEREZ LOPEZ ENTRE CUENTAS")
        self.assertEqual(e.movimientos[0].monto, -10.0)
        self.assertTrue(e.movimientos[2].fuera_periodo)

    def test_saldo_que_no_cuadra_es_error(self):
        malas = [fila(150, "01-nov-2026", "-$10.00", "$95.00", [("COMPRA", 150)])]
        e = parser_bg.parsear([pagina(malas)])
        self.assertTrue(any("no cuadra" in x for x in e.errores))

    def test_saldo_final_distinto_es_error(self):
        e = parser_bg.parsear([pagina(FILAS[:1])])  # termina en $90, el encabezado dice $85
        self.assertTrue(any("saldo final" in x for x in e.errores))

    def test_pdf_sin_tabla(self):
        e = parser_bg.parsear([{"texto": "hola", "palabras": []}])
        self.assertTrue(e.errores)

    def test_clave_distingue_cargos_iguales(self):
        a = [fila(150, "01-nov-2026", "-$2.00", "$98.00", [("UBER", 150)]),
             fila(180, "01-nov-2026", "-$2.00", "$96.00", [("UBER", 180)])]
        e = parser_bg.parsear([pagina(a)])
        claves = {parser_bg.clave_movimiento(e, m) for m in e.movimientos}
        self.assertEqual(len(claves), 2)


class ClasificadorTest(unittest.TestCase):
    T = "ANA PEREZ LOPEZ"

    def c(self, desc, monto, reglas=()):
        return cl.clasificar(desc, monto, self.T, list(reglas))

    def test_limpiar_quita_tarjeta(self):
        self.assertEqual(cl.limpiar("UBER RIDES-4111-22XX-XXXX-5678"), "UBER RIDES")
        self.assertEqual(cl.limpiar("SMARTFIT -I--4111-22XX-XXXX-5678"), "SMARTFIT")

    def test_transferencia_propia_y_pago_tarjeta(self):
        r = self.c("BANCA MOVIL TRANSFERENCIA A 1 ANA PEREZ LOPEZ ENTRE CUENTAS", -50)
        self.assertEqual((r.tipo, r.origen), ("Transferencia", "integrada"))
        r = self.c("BANCA MOVIL PAGO VISA 4000-12XX-XXXX-1234 ANA PEREZ", -20)
        self.assertEqual(r.categoria, "Pago de tarjeta")

    def test_dinero_que_entra_desde_mis_cuentas_es_ahorro_utilizado(self):
        r = self.c("BANCA MOVIL TRANSFERENCIA DE 1 ANA PEREZ LOPEZ ENTRE CUENTAS", 400)
        self.assertEqual((r.tipo, r.categoria, r.origen), ("Ahorro utilizado", "Ahorros utilizados", "integrada"))
        r = self.c("YAPPY BG DE ANA PEREZ LOPEZ", 100)
        self.assertEqual(r.tipo, "Ahorro utilizado")
        self.assertEqual(cl.monto_guardado("Ahorro utilizado", 400), 400)
        self.assertEqual(cl.coherente("Ahorro utilizado", "Fijo"), ("Ahorro utilizado", "—"))

    def test_reclasifica_lo_ya_guardado_por_la_direccion_del_texto(self):
        f = cl.reclasificar_guardado
        self.assertEqual(f("Transferencia", "Transferencia entre cuentas",
                           "BANCA MOVIL TRANSFERENCIA DE 0123 ANA ENTRE CUENTAS")[0], "Ahorro utilizado")
        self.assertEqual(f("Transferencia", "Transferencia entre cuentas",
                           "BANCA MOVIL TRANSFERENCIA A 0123 ANA ENTRE CUENTAS")[2], "Envío a otra cuenta")
        self.assertIsNone(f("Transferencia", "Pago de tarjeta", "BANCA MOVIL PAGO VISA"))
        self.assertIsNone(f("Gasto", "Transferencia entre cuentas", "TRANSFERENCIA A X ENTRE CUENTAS"))

    def test_homonimo_no_es_transferencia_propia(self):
        r = self.c("YAPPY BG A PEREZ ANA MARIA", -5)  # otra persona: no coincide el nombre completo
        self.assertEqual(r.origen, "sin clasificar")

    def test_salario_e_intereses(self):
        self.assertEqual(self.c("ACH XPRESS - ANA PEREZ LOPEZ", 900).categoria, "Salario")
        self.assertEqual(self.c("INTERES CUENTA DE AHORROS", 0.28).tipo, "Ingreso")

    def test_regla_del_usuario_gana_la_mas_especifica(self):
        reglas = [
            {"patron": "UBER", "tipo": "Gasto", "clase": "Variable", "categoria": "Transporte"},
            {"patron": "UBER EATS", "tipo": "Gasto", "clase": "Variable", "categoria": "Restaurantes"},
        ]
        self.assertEqual(self.c("UBER EATS-4111-22XX-XXXX-5678", -9, reglas).categoria, "Restaurantes")
        self.assertEqual(self.c("UBER RIDES-4111-22XX-XXXX-5678", -9, reglas).categoria, "Transporte")

    def test_reembolso_de_comercio_es_gasto_negativo(self):
        r = self.c("PedidosYa Market-4111-22XX-XXXX-5678", 47.34)
        self.assertEqual(r.tipo, "Gasto")
        self.assertEqual(cl.monto_guardado("Gasto", 47.34), -47.34)
        self.assertEqual(cl.monto_guardado("Gasto", -10), 10)

    def test_abono_sin_tarjeta_es_ingreso(self):
        self.assertEqual(self.c("YAPPY CA DE JUAN", 12.31).tipo, "Ingreso")


if __name__ == "__main__":
    unittest.main()

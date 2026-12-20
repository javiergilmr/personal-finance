"""Display text for the app.

The data layer stores stable English codes (``Income``, ``Fixed``...); this module turns them into
text for the user. For now only Spanish is available; English and a language switch come next.
"""

from __future__ import annotations

LANG = "es"

CATALOG = {
    "es": {
        # Display text for the codes stored in the sheet.
        "type": {"Expense": "Gasto", "Income": "Ingreso", "Used savings": "Ahorro utilizado",
                 "Transfer": "Transferencia"},
        "class": {"Variable": "Variable", "Fixed": "Fijo", "—": "—"},
        "origin": {"rule": "regla", "builtin": "integrada", "unclassified": "sin clasificar"},
        # Names given to the categories the classifier assigns on its own.
        "builtin_categories": {
            "salary": "Salario", "interest": "Inversiones", "bank_fees": "Comisiones bancarias",
            "card_payment": "Pago de tarjeta", "transfer_out": "Envío a otra cuenta",
            "used_savings": "Ahorros utilizados",
        },
        "expense_categories": [
            "Vivienda", "Servicios", "Alimentación", "Transporte", "Salud",
            "Educación", "Entretenimiento", "Suscripciones", "Deudas", "Otros",
        ],
        "income_categories": ["Salario", "Freelance", "Inversiones", "Otros"],
        "suggested_categories": ["Supermercado", "Restaurantes y delivery", "Gimnasio"],
        "months_short": ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"],
        "months_long": ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
                        "agosto", "septiembre", "octubre", "noviembre", "diciembre"],
    },
}


def lang() -> str:
    return LANG


def _cat() -> dict:
    return CATALOG[lang()]


def label(kind: str, code: str) -> str:
    """Display text of a stored code (``label("type", "Income")``); unknown codes come back as they are."""
    return _cat()[kind].get(code, code)


def code(kind: str, text: str) -> str:
    """Inverse of :func:`label`."""
    for c, t in _cat()[kind].items():
        if t == text:
            return c
    return text


def labels(kind: str, codes: list[str]) -> list[str]:
    return [label(kind, c) for c in codes]


def builtin_category_names() -> dict[str, str]:
    return dict(_cat()["builtin_categories"])


def expense_categories() -> list[str]:
    return list(_cat()["expense_categories"])


def income_categories() -> list[str]:
    return list(_cat()["income_categories"])


def suggested_categories() -> list[str]:
    """Categories offered in the import screen even if you have never used them."""
    return [*_cat()["suggested_categories"], *builtin_category_names().values()]


def month_short(month: int) -> str:
    return _cat()["months_short"][month - 1]


def month_long(month: int) -> str:
    return _cat()["months_long"][month - 1]

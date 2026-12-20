"""Classification of imported transactions: user rules + built-in rules.

Priority order:
  1. The user's rules (``Rules`` tab): the ``pattern`` is contained in the normalized
     description; the longest (most specific) pattern wins.
  2. Built-in rules: structural Banco General cases (transfers between your own accounts,
     payment of your own card, interest, fees...).
  3. Unclassified: a type is proposed from the sign of the amount and the category is left
     empty for you to choose on the review screen.

The Banco General keywords below (``ENTRE CUENTAS``, ``ACH XPRESS``...) are the literal texts
that appear in the Spanish-language statements, so they stay in Spanish.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

TYPES = ["Expense", "Income", "Used savings", "Transfer"]
EXPENSE, INCOME, USED_SAVINGS, TRANSFER = TYPES
CLASSES = ["Variable", "Fixed", "—"]
FIXED, VARIABLE, NO_CLASS = "Fixed", "Variable", "—"

# Names of the categories the classifier assigns by itself, by key. The caller passes the names
# in the user's language (see i18n.builtin_category_names); these are the defaults.
DEFAULT_NAMES = {
    "salary": "Salary",
    "interest": "Investments",
    "bank_fees": "Bank fees",
    "card_payment": "Card payment",
    "transfer_out": "Transfer to another account",  # money leaving for your other accounts
    "used_savings": "Used savings",  # money coming in from your other accounts
}

# Suffix with the masked card that Banco General appends to purchases:
# "UBER RIDES-4111-22XX-XXXX-5678".
RE_CARD = re.compile(r"-\d{4}-\d{2}[X\d]{2}-[X\d]{4}-\d{4}\s*$", re.I)
RE_BRAND = re.compile(r"\s+-I-*$")  # "SMARTFIT -I--4111-..." leaves a loose "-I"


@dataclass(frozen=True)
class Classification:
    type: str
    cost_class: str
    category: str
    origin: str  # "rule" | "builtin" | "unclassified"


def consistent(kind: str | None, cost_class: str | None) -> tuple[str, str]:
    """Valid type and class together: only an Expense is Fixed/Variable; the rest take "—"."""
    kind = kind if kind in TYPES else EXPENSE
    if kind == EXPENSE:
        return kind, cost_class if cost_class in (FIXED, VARIABLE) else VARIABLE
    return kind, NO_CLASS


def is_card_purchase(description: str) -> bool:
    return bool(RE_CARD.search(description))


def clean(description: str) -> str:
    """Description without the card suffix and with normalized spaces (keeps the case)."""
    s = RE_CARD.sub("", description.strip())
    s = RE_BRAND.sub("", s)
    return re.sub(r"\s+", " ", s).strip(" -")


def normalize(description: str) -> str:
    """Canonical form for comparing: cleaned and upper-cased."""
    return clean(description).upper()


def _default(amount: float, description: str) -> Classification:
    if amount < 0:
        return Classification(EXPENSE, VARIABLE, "", "unclassified")
    if is_card_purchase(description):  # a merchant credit: refund, subtracts from spending
        return Classification(EXPENSE, VARIABLE, "", "unclassified")
    return Classification(INCOME, NO_CLASS, "", "unclassified")


def _builtin(norm: str, amount: float, holder: str, names: dict[str, str]) -> Classification | None:
    name = re.sub(r"\s+", " ", holder.upper()).strip()
    parts = name.split()
    is_mine = bool(name) and name in norm

    if is_mine and ("ENTRE CUENTAS" in norm or "YAPPY" in norm):
        if amount > 0:  # money coming into this account from your other accounts: savings used
            return Classification(USED_SAVINGS, NO_CLASS, names["used_savings"], "builtin")
        return Classification(TRANSFER, NO_CLASS, names["transfer_out"], "builtin")
    # "BANCA MOVIL PAGO VISA 4000-... ANA PEREZ": payment of your own card (abbreviated name)
    if "PAGO VISA" in norm and parts and parts[0] in norm and any(p in norm for p in parts[1:]):
        return Classification(TRANSFER, NO_CLASS, names["card_payment"], "builtin")
    if is_mine and norm.startswith("ACH XPRESS") and amount > 0:
        return Classification(INCOME, NO_CLASS, names["salary"], "builtin")
    if norm.startswith("INTERES CUENTA") and amount > 0:
        return Classification(INCOME, NO_CLASS, names["interest"], "builtin")
    if norm.startswith("COMISION POR"):
        return Classification(EXPENSE, VARIABLE, names["bank_fees"], "builtin")
    if any(norm.startswith(p) for p in (
        "ITBMS CARGO", "COBRO DE MEMBRESIA", "IMPUESTO SEGURO", "SEGURO DE FRAUDE",
    )):
        return Classification(EXPENSE, FIXED, names["bank_fees"], "builtin")
    return None


def classify(
    description: str, amount: float, holder: str, rules: list[dict],
    names: dict[str, str] | None = None,
) -> Classification:
    """`rules`: the user's rules, dicts with pattern, type, class (``cost_class``) and category.

    `names` gives the display name of the built-in categories (see ``DEFAULT_NAMES``).
    """
    norm = normalize(description)
    candidates = [r for r in rules if r["pattern"].strip() and r["pattern"].strip().upper() in norm]
    if candidates:
        r = max(candidates, key=lambda r: len(r["pattern"].strip()))
        return Classification(r["type"], r["cost_class"], r["category"], "rule")
    return _builtin(norm, amount, holder, names or DEFAULT_NAMES) or _default(amount, description)


def stored_amount(kind: str, bank_amount: float) -> float:
    """Positive amount for the sheet. A refund stays negative and subtracts from spending."""
    if kind == EXPENSE:
        return round(-bank_amount, 2)
    if kind in (INCOME, USED_SAVINGS):
        return round(bank_amount, 2)
    return round(abs(bank_amount), 2)

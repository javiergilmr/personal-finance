"""Reader for Banco General (Panama) statements (text PDF, savings/checking account).

Expected format: a header with account, holder, period and balances, and a table
`Fecha | Descripción | Monto | Saldo total` where the amount carries a sign. Long
descriptions take two lines, one above and one below the date, which is why the words are
read with their position instead of the running text.

The literal texts searched for in the PDF (``Estado de cuenta``, ``Titular``, ``Saldo inicial``...)
are the statement's own Spanish wording, so they stay in Spanish.

`read_pdf` is the only function that touches the PDF; `parse` is pure and is tested with
synthetic words (see tests/).
"""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field
from datetime import date

from i18n import msg

SPANISH_MONTHS_ABBR = {
    "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
    "jul": 7, "ago": 8, "sep": 9, "set": 9, "oct": 10, "nov": 11, "dic": 12,
}
SPANISH_MONTHS_FULL = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}

RE_DATE = re.compile(r"^(\d{2})-([a-zA-Z]{3})-(\d{4})$")
RE_AMOUNT = re.compile(r"^(-?)\$([\d,]+\.\d{2})$")
RE_ACCOUNT = re.compile(r"\b\d{2}-\d{2}-\d{2}-\d+-\d\b")
RE_PERIOD = re.compile(r"Estado de cuenta\s+([A-Za-zÁÉÍÓÚáéíóú]+)\s+(\d{4})")
RE_HOLDER = re.compile(r"^Titular\w*\s+(.+)$")

# Vertical tolerance (PDF points) to consider a word on the same line as a row,
# and the maximum distance of a continuation line.
SAME_LINE = 2.0
MAX_CONTINUATION = 8.0


@dataclass
class Transaction:
    date: date
    description: str
    amount: float  # signed: negative = money out
    balance: float
    out_of_period: bool = False


@dataclass
class Statement:
    bank: str = "Banco General"
    account: str = ""
    holder: str = ""
    period: tuple[int, int] | None = None  # (year, month)
    opening_balance: float | None = None
    closing_balance: float | None = None
    transactions: list[Transaction] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)  # prevent importing
    warnings: list[str] = field(default_factory=list)


def _cents(text: str) -> int:
    m = RE_AMOUNT.match(text)
    value = int(m.group(2).replace(",", "").replace(".", ""))
    return -value if m.group(1) else value


def _parse_date(text: str) -> date | None:
    m = RE_DATE.match(text)
    if not m or m.group(2).lower() not in SPANISH_MONTHS_ABBR:
        return None
    try:
        return date(int(m.group(3)), SPANISH_MONTHS_ABBR[m.group(2).lower()], int(m.group(1)))
    except ValueError:
        return None


def _header(text: str, statement: Statement) -> None:
    lines = [ln.strip() for ln in text.splitlines()]
    for i, line in enumerate(lines):
        if not statement.account and (m := RE_ACCOUNT.search(line)):
            statement.account = m.group(0)
        if not statement.holder and (m := RE_HOLDER.match(line)):
            statement.holder = m.group(1).strip()
        if statement.period is None and (m := RE_PERIOD.search(line)):
            month = SPANISH_MONTHS_FULL.get(m.group(1).lower())
            if month:
                statement.period = (int(m.group(2)), month)
        if "Saldo inicial" in line and "Saldo final" in line and i + 1 < len(lines):
            amounts = [t for t in lines[i + 1].split() if RE_AMOUNT.match(t)]
            if len(amounts) == 2:
                statement.opening_balance = _cents(amounts[0]) / 100
                statement.closing_balance = _cents(amounts[1]) / 100


def _lines(words: list[dict]) -> list[list[dict]]:
    """Group words into visual lines (by their vertical position)."""
    lines: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if lines and abs(lines[-1][0]["top"] - w["top"]) <= SAME_LINE:
            lines[-1].append(w)
        else:
            lines.append([w])
    return lines


def _page_rows(words: list[dict]) -> list[dict]:
    """Rows [date, description, amount, balance] of a page, or [] if there is no table."""
    header_date = next((w for w in words if w["text"] == "Fecha"), None)
    if header_date is None:
        return []
    header = [w for w in words if abs(w["top"] - header_date["top"]) <= SAME_LINE]
    if not any(w["text"] == "Monto" for w in header):
        return []
    x_desc = min(w["x0"] for w in header if w["text"].startswith("Descripci"))
    body = [w for w in words if w["top"] > header_date["top"] + SAME_LINE]

    anchors = [w for w in body if w["x0"] < x_desc - 5 and _parse_date(w["text"])]
    rows = []
    used: set[int] = set()
    for a in anchors:
        used.add(id(a))
        amounts = sorted(
            (w for w in body
             if abs(w["top"] - a["top"]) <= SAME_LINE and RE_AMOUNT.match(w["text"])),
            key=lambda w: w["x0"],
        )
        for w in amounts:
            used.add(id(w))
        rows.append({"anchor": a, "amounts": [w["text"] for w in amounts], "desc": []})

    if not rows:
        return []
    for w in body:
        if id(w) in used or w["x0"] < x_desc - 2:
            continue
        nearest = min(rows, key=lambda r: abs(r["anchor"]["top"] - w["top"]))
        if abs(nearest["anchor"]["top"] - w["top"]) <= MAX_CONTINUATION:
            nearest["desc"].append(w)

    for r in rows:
        text = [" ".join(w["text"] for w in line) for line in _lines(r["desc"])]
        r["description"] = " ".join(text).strip()
    return rows


def parse(pages: list[dict]) -> Statement:
    """`pages`: a list of {"text": str, "words": [{text,x0,x1,top}]} per page."""
    statement = Statement()
    if pages:
        _header(pages[0]["text"], statement)

    rows = []
    for page in pages:
        rows += _page_rows(page["words"])
    if not rows:
        statement.errors.append(msg("No transactions were found. Is it a Banco General statement?"))
        return statement

    previous = None if statement.opening_balance is None else round(statement.opening_balance * 100)
    for r in rows:
        day = _parse_date(r["anchor"]["text"])
        if len(r["amounts"]) != 2 or not r["description"]:
            statement.errors.append(msg(
                "Could not read the row of {date}: \"{description}\".",
                date=f"{day:%d/%m/%Y}", description=r["description"] or msg("no description"),
            ))
            continue
        amount, balance = _cents(r["amounts"][0]), _cents(r["amounts"][1])
        if previous is not None and previous + amount != balance:
            statement.errors.append(msg(
                "The balance does not add up at \"{description}\" ({date}): "
                "expected ${expected} but the PDF says ${found}.",
                description=r["description"], date=f"{day:%d/%m/%Y}",
                expected=f"{(previous + amount) / 100:,.2f}", found=f"{balance / 100:,.2f}",
            ))
        previous = balance
        statement.transactions.append(Transaction(
            date=day, description=r["description"], amount=amount / 100, balance=balance / 100,
        ))

    _validate_period(statement)
    return statement


def _validate_period(statement: Statement) -> None:
    if statement.period is None:
        statement.warnings.append(msg("Could not read the statement period; the closing balance was not validated."))
        return
    year, month = statement.period
    inside = [t for t in statement.transactions if (t.date.year, t.date.month) == (year, month)]
    for t in statement.transactions:
        t.out_of_period = (t.date.year, t.date.month) != (year, month)
    outside = len(statement.transactions) - len(inside)
    if outside:
        statement.warnings.append(msg(
            "{n} transaction(s) belong to a month other than the statement period.", n=outside))
    if statement.closing_balance is not None and inside:
        if round(inside[-1].balance * 100) != round(statement.closing_balance * 100):
            statement.errors.append(msg(
                "The balance after the last transaction of the period (${last}) "
                "does not match the closing balance in the header (${closing}).",
                last=f"{inside[-1].balance:,.2f}", closing=f"{statement.closing_balance:,.2f}",
            ))


def read_pdf(content: bytes) -> Statement:
    """Read a Banco General PDF (bytes) and return the already validated statement."""
    import pdfplumber  # lazy import: only needed when importing

    pages = []
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page in pdf.pages:
                pages.append({
                    "text": page.extract_text() or "",
                    "words": page.extract_words(),
                })
    except Exception as e:  # corrupt or protected PDF, etc.
        statement = Statement()
        statement.errors.append(msg("The PDF could not be opened: {error}", error=e))
        return statement
    return parse(pages)


def transaction_key(statement: Statement, t: Transaction) -> str:
    """Stable identifier so the same transaction is never imported twice.

    It includes the running balance: two identical charges on the same day stay distinct.
    """
    base = (f"{statement.bank}|{statement.account}|{t.date.isoformat()}|{t.description}"
            f"|{round(t.amount * 100)}|{round(t.balance * 100)}")
    return "bg_" + hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]

"""Display text for the app, in English and Spanish.

The data layer stores stable English codes (``Income``, ``Fixed``...) and the code uses English
text as the message key: ``t("Save")``. English is the source language; ``STRINGS["es"]`` maps each
English text to its Spanish translation. A missing translation falls back to the English text
(a test makes sure none is missing).
"""

from __future__ import annotations

import threading

LANGUAGES = {"en": "English", "es": "Español"}
DEFAULT_LANGUAGE = "en"

_state = threading.local()  # the language of the script run that is executing (one per session)


def set_lang(code: str) -> None:
    _state.lang = code if code in LANGUAGES else DEFAULT_LANGUAGE


def lang() -> str:
    return getattr(_state, "lang", DEFAULT_LANGUAGE)


def language_name() -> str:
    """English name of the current language (for prompts)."""
    return {"en": "English", "es": "Spanish"}[lang()]


def detect_language(locale: str | None) -> str:
    """Spanish if the browser's language is Spanish; English otherwise (or if unknown)."""
    return "es" if (locale or "").lower().startswith("es") else DEFAULT_LANGUAGE


# ---------------------------------------------------------------------------
# Data that depends on the language
# ---------------------------------------------------------------------------
CATALOG = {
    "en": {
        # Display text for the codes stored in the sheet.
        "type": {"Expense": "Expense", "Income": "Income", "Used savings": "Used savings",
                 "Transfer": "Transfer"},
        "class": {"Variable": "Variable", "Fixed": "Fixed", "—": "—"},
        "origin": {"rule": "rule", "builtin": "built-in", "unclassified": "unclassified"},
        # Names given to the categories the classifier assigns on its own.
        "builtin_categories": {
            "salary": "Salary", "interest": "Investments", "bank_fees": "Bank fees",
            "card_payment": "Card payment", "transfer_out": "Sent to another account",
            "used_savings": "Used savings",
        },
        "expense_categories": [
            "Housing", "Utilities", "Food", "Transportation", "Health",
            "Education", "Entertainment", "Subscriptions", "Debt", "Other",
        ],
        "income_categories": ["Salary", "Freelance", "Investments", "Other"],
        "suggested_categories": ["Groceries", "Restaurants and delivery", "Gym"],
        "months_short": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        "months_long": ["January", "February", "March", "April", "May", "June", "July",
                        "August", "September", "October", "November", "December"],
    },
    "es": {
        "type": {"Expense": "Gasto", "Income": "Ingreso", "Used savings": "Ahorro utilizado",
                 "Transfer": "Transferencia"},
        "class": {"Variable": "Variable", "Fixed": "Fijo", "—": "—"},
        "origin": {"rule": "regla", "builtin": "integrada", "unclassified": "sin clasificar"},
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


def all_builtin_category_names() -> list[dict[str, str]]:
    """The built-in category names of every language (data may have been saved in any of them)."""
    return [dict(c["builtin_categories"]) for c in CATALOG.values()]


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


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------
def t(text: str, **params) -> str:
    """Translate an English text into the current language and fill in its ``{params}``."""
    template = STRINGS.get(lang(), {}).get(text, text)
    if not params:
        return template
    return template.format(**{k: show(v) for k, v in params.items()})


class Msg(str):
    """A message created by code that does not know the user's language (parser, AI).

    It behaves as its English text, but keeps the template and parameters so the interface can
    show it in the current language with :func:`show`.
    """

    template: str
    params: dict

    def __new__(cls, template: str, **params):
        obj = super().__new__(cls, template.format(**params))
        obj.template, obj.params = template, params
        return obj

    def __reduce__(self):  # cached results are pickled
        return (_rebuild_msg, (self.template, self.params))


def _rebuild_msg(template: str, params: dict) -> Msg:
    return Msg(template, **params)


def msg(template: str, **params) -> Msg:
    return Msg(template, **params)


def show(value):
    """Text of a message in the current language (plain values are returned as they are)."""
    return t(value.template, **value.params) if isinstance(value, Msg) else value


STRINGS: dict[str, dict[str, str]] = {
    "es": {
        # --- Parser and AI messages ---
        "No transactions were found. Is it a Banco General statement?":
            "No se encontraron movimientos. ¿Es un estado de cuenta de Banco General?",
        "Could not read the row of {date}: \"{description}\".":
            "No pude leer la fila del {date}: «{description}».",
        "no description": "sin descripción",
        "The balance does not add up at \"{description}\" ({date}): expected ${expected} but the PDF says ${found}.":
            "El saldo no cuadra en «{description}» ({date}): esperaba ${expected} y el PDF dice ${found}.",
        "Could not read the statement period; the closing balance was not validated.":
            "No pude leer el periodo del estado de cuenta; no se validó el saldo final.",
        "{n} transaction(s) belong to a month other than the statement period.":
            "{n} movimiento(s) son de otro mes distinto al periodo del estado de cuenta.",
        "The balance after the last transaction of the period (${last}) does not match the closing balance in the header (${closing}).":
            "El saldo tras el último movimiento del periodo (${last}) no coincide con el saldo final del encabezado (${closing}).",
        "The PDF could not be opened: {error}": "No se pudo abrir el PDF: {error}",
        "No Anthropic API key is configured.": "No hay API key de Anthropic configurada.",
        "The model refused to answer. Classify these merchants by hand.":
            "El modelo se negó a responder. Clasifica estos comercios a mano.",
        "The response was cut off. Try with fewer transactions.":
            "La respuesta se cortó. Inténtalo con menos movimientos.",
        "The AI response did not have the expected format.":
            "La respuesta de la IA no tuvo el formato esperado.",
        "The Anthropic API key is not valid.": "La API key de Anthropic no es válida.",
        "API usage limit reached. Try again in a few minutes.":
            "Límite de uso de la API alcanzado. Inténtalo en unos minutos.",
        "Anthropic API error ({status}): {message}": "Error de la API de Anthropic ({status}): {message}",
        "Could not connect to the Anthropic API. Check your connection.":
            "No se pudo conectar con la API de Anthropic. Revisa tu conexión.",
        # --- app.py ---
        "Personal finance": "Finanzas personales",
        "The Google Sheet is not connected. Fill in `.streamlit/secrets.toml` with the data from the service account JSON (see README.md).":
            "Falta conectar la hoja de Google. Rellena `.streamlit/secrets.toml` con los datos del JSON de la cuenta de servicio (ver README.md).",
        "Empty fields or fields with the example value: ": "Campos vacíos o con el valor de ejemplo: ",
        "Could not read the Google Sheet: {error}": "No se pudo leer la hoja de Google: {error}",
        "Check that you shared the sheet with the service account email (as Editor).":
            "Revisa que compartiste la hoja con el correo de la cuenta de servicio (como Editor).",
        "Month": "Mes",
        "Data stored in Google Sheets.": "Datos guardados en Google Sheets.",
        "🌗 Light / dark: ⋮ menu (top right) → Settings.": "🌗 Día / noche: menú ⋮ (arriba a la derecha) → Settings.",
        "🔄 Reload data": "🔄 Recargar datos",
        "📊 Summary": "📊 Resumen",
        "➕ Add": "➕ Registrar",
        "📥 Import": "📥 Importar",
        "📋 Transactions": "📋 Movimientos",
        "🎯 Budget": "🎯 Presupuesto",
        "(today)": "(hoy)",
        "({n} day ago)": "(hace {n} día)",
        "({n} days ago)": "(hace {n} días)",
        "🏦 Bank data as of **{date}** {ago} · latest transaction imported from a statement.":
            "🏦 Datos del banco al **{date}** {ago} · último movimiento importado de un estado de cuenta.",
        "🏦 You have not imported any bank statement yet.": "🏦 Aún no has importado ningún estado de cuenta.",
        "Income": "Ingresos",
        "Used savings": "Ahorros utilizados",
        "Money you moved from your other accounts to the main one (for big purchases). It does not count as income or change the month's Savings.":
            "Dinero que pasaste de tus otras cuentas a la principal (para compras grandes). No cuenta como ingreso ni cambia el Ahorro del mes.",
        "Total expenses": "Gastos totales",
        "Fixed expenses": "Gastos fijos",
        "Variable expenses": "Gastos variables",
        "{rate} of income": "{rate} de los ingresos",
        "Savings": "Ahorro",
        "Income − Total expenses of the month. It does not add used savings or count transfers between your accounts.":
            "Ingresos − Gastos totales del mes. No suma los ahorros utilizados ni cuenta las transferencias entre tus cuentas.",
        "Budget: {spent} of {total} ({pct})": "Presupuesto: {spent} de {total} ({pct})",
        "⚠️ Exceeded": "⚠️ Excedido",
        "Expenses and savings per month": "Gastos y ahorro por mes",
        "There are no transactions yet. Add the first one in the ➕ Add tab.":
            "Aún no hay movimientos. Registra el primero en la pestaña ➕ Registrar.",
        "Expenses": "Gastos",
        "Series": "Serie",
        "Amount": "Monto",
        "View table": "Ver tabla",
        "Expenses of the month by category": "Gastos del mes por categoría",
        "No expenses or budget for this month.": "Sin gastos ni presupuesto para este mes.",
        "✅ Within": "✅ Dentro",
        "Category": "Categoría",
        "Spent": "Gastado",
        "Budget": "Presupuesto",
        "Left": "Restante",
        "Status": "Estado",
        "Bar = spent this month · Gray mark = the category's budget":
            "Barra = gastado este mes · Marca gris = presupuesto de la categoría",
        "Type": "Tipo",
        "Date": "Fecha",
        "You can type a new category.": "Puedes escribir una categoría nueva.",
        "Class": "Clase",
        "Fixed: repeats every month (rent, internet...). Variable: changes (food, going out...).":
            "Fijo: se repite cada mes (renta, internet...). Variable: cambia (comida, salidas...).",
        "Description (optional)": "Descripción (opcional)",
        "Save": "Guardar",
        "The amount must be greater than 0.": "El monto debe ser mayor que 0.",
        "Choose a category.": "Elige una categoría.",
        "{type} of {amount} saved ✅": "{type} de {amount} guardado ✅",
        "Fixed expenses of {previous} → {month}": "Gastos fijos de {previous} → {month}",
        "There are no fixed expenses in {previous} to copy.": "No hay gastos fijos en {previous} para copiar.",
        "{n} fixed expenses totaling {total}.": "{n} gastos fijos por {total}.",
        "This month already has fixed expenses: check they are not duplicated.":
            "Este mes ya tiene gastos fijos: revisa que no se dupliquen.",
        "Copy fixed expenses": "Copiar gastos fijos",
        "Fixed expenses copied ✅": "Gastos fijos copiados ✅",
        "Transactions of {month}": "Movimientos de {month}",
        "There are no transactions this month.": "No hay movimientos este mes.",
        "You can fix **type, class and category** directly in the table. Date, description and amount cannot be changed.":
            "Puedes corregir **tipo, clase y categoría** directamente en la tabla. La fecha, la descripción y el monto no se pueden cambiar.",
        "➕ New category": "➕ Categoría nueva",
        "Name (appears in the category list)": "Nombre (aparece en la lista de categorías)",
        "Description": "Descripción",
        "{n} transaction(s) with unsaved changes.": "{n} movimiento(s) con cambios sin guardar.",
        "A refund (negative amount) changed to Income or Transfer will stay negative.":
            "Un reembolso (monto negativo) cambiado a Ingreso o Transferencia seguirá siendo negativo.",
        "Remember for the next statements": "Recordar para los próximos estados de cuenta",
        "Updates the learned rule for that merchant (imported transactions only), so the next statement comes already classified.":
            "Actualiza la regla aprendida de ese comercio (solo para movimientos importados), así el próximo estado ya viene bien clasificado.",
        "All transactions need a category.": "Todos los movimientos necesitan categoría.",
        "Save changes": "Guardar cambios",
        "{n} transaction(s) updated ✅": "{n} movimiento(s) actualizado(s) ✅",
        "🗑️ Delete a transaction": "🗑️ Borrar un movimiento",
        "Transaction": "Movimiento",
        "Delete": "Borrar",
        "Transaction deleted": "Movimiento borrado",
        "Budget of {month}": "Presupuesto de {month}",
        "When saving, choose: **from this month on** (until you change it again) or **only for this month** (a one-off extra; next month goes back to its value). Earlier months keep their budget. Add rows with the + below; to remove a category, delete its row.":
            "Elige al guardar: **desde este mes en adelante** (hasta que lo vuelvas a cambiar) o **solo para este mes** (un extra puntual; el mes siguiente vuelve a su valor). Los meses anteriores conservan su presupuesto. Añade filas con el + de abajo; para quitar una categoría, borra su fila.",
        "Monthly amount": "Monto mensual",
        "Total budgeted": "Total presupuestado",
        "Save from {month}": "Guardar desde {month}",
        "Applies to this month and the following ones.": "Aplica a este mes y a los siguientes.",
        "Only for {month}": "Solo para {month}",
        "Applies to this month only; the next one goes back to the value it had.":
            "Aplica solo a este mes; el siguiente vuelve al valor que tenía.",
        "Budget saved: {n} category(ies) changed ✅": "Presupuesto guardado: {n} categoría(s) cambiada(s) ✅",
        "There were no changes": "No había cambios",
        "🕑 Change history": "🕑 Historial de cambios",
        "Always": "Desde siempre",
        "Since": "Desde",
        # --- import_ui.py ---
        "Done: **{n}** transactions of **{month}** were imported and **{rules}** new rule(s) saved.":
            "Listo: se importaron **{n}** movimientos de **{month}** y se guardaron **{rules}** regla(s) nueva(s).",
        "Done: **{n}** transactions of **{month}** were imported.":
            "Listo: se importaron **{n}** movimientos de **{month}**.",
        "Transfers (not counted)": "Transferencias (no cuentan)",
        "📊 View summary of {month}": "📊 Ver resumen de {month}",
        "Import another statement": "Importar otro estado",
        "Import bank statement": "Importar estado de cuenta",
        "Banco General statement (PDF)": "Estado de cuenta de Banco General (PDF)",
        "Upload the PDF and review each transaction before saving it. The categories you choose are remembered for the next statements.":
            "Sube el PDF y revisa cada movimiento antes de guardarlo. Las categorías que elijas se recuerdan para los próximos estados.",
        "Reading the PDF…": "Leyendo el PDF…",
        "**{bank}** · account {account} · {holder}": "**{bank}** · cuenta {account} · {holder}",
        "Period": "Periodo",
        "New transactions": "Movimientos nuevos",
        "{n} already imported": "{n} ya importados",
        "Balances": "Saldos",
        "✅ Match": "✅ Cuadran",
        "Opening balance ${opening} → closing ${closing}": "Saldo inicial ${opening} → final ${closing}",
        "Resolved automatically": "Resueltos solos",
        "{n} of {total}": "{n} de {total}",
        "Classified by your learned rules and the built-in bank rules.":
            "Los clasifican tus reglas aprendidas y las reglas integradas del banco.",
        "They come unchecked in the review.": "Vienen desmarcados en la revisión.",
        "All the transactions in this PDF were already imported.":
            "Todos los movimientos de este PDF ya estaban importados.",
        "➕ Create new categories": "➕ Crear categorías nuevas",
        "Separated by commas": "Separadas por coma",
        "They appear in the lists below. The AI can also propose new categories.":
            "Aparecen en las listas de abajo. La IA también puede proponer categorías nuevas.",
        "1. Classify the new merchants (only once)": "1. Clasifica los comercios nuevos (una sola vez)",
        "Asking Claude…": "Consultando a Claude…",
        "✨ Suggest {n} categories with AI": "✨ Sugerir {n} categorías con IA",
        "Suggest automatically on upload": "Sugerir automáticamente al subir",
        "See what will be sent to Anthropic": "Ver qué se enviará a Anthropic",
        "Only these **masked** descriptions (no account or card numbers, no your name and no third-party names), together with your confirmed rules as examples. Suggestions arrive filled in: review them, nothing is saved until you import.":
            "Solo estas descripciones **enmascaradas** (sin números de cuenta ni tarjeta, sin tu nombre y sin nombres de terceros), junto con tus reglas confirmadas como ejemplos. Las sugerencias llegan rellenadas: revísalas, nada se guarda hasta que importes.",
        "✨ AI suggestions are off (optional): add `anthropic_api_key` to `.streamlit/secrets.toml` to enable them.":
            "✨ Sugerencias con IA desactivadas (opcional): añade `anthropic_api_key` a `.streamlit/secrets.toml` para activarlas.",
        "Advanced options (type, class and pattern)": "Opciones avanzadas (tipo, clase y patrón)",
        "By default, type and class are deduced from the category. Here you can change them and shorten the pattern so one rule covers variants (e.g. `ACH XPRESS A LUIS ORTEGA`).":
            "Por defecto, tipo y clase se deducen de la categoría. Aquí puedes cambiarlos y acortar el patrón para que una regla cubra variantes (p. ej. `ACH XPRESS A LUIS ORTEGA`).",
        "AI": "IA",
        "Merchant": "Comercio",
        "Times": "Veces",
        "Total": "Total",
        "{done} of {total} classified": "{done} de {total} clasificados",
        "the rest are left for the manual review": "los demás quedan para la revisión manual",
        "2. Review and check what you want to save": "2. Revisa y marca lo que quieres guardar",
        "Type **Used savings** = money coming in from your other accounts to cover expenses (not income). Type **Transfer** = money going out to your other accounts (\"{transfer_out}\") or your card payment: it is saved but counts neither as income nor as expense. A merchant credit (refund) is saved as a negative expense. 📅 = transaction from another month.":
            "Tipo **Ahorro utilizado** = dinero que entra desde tus otras cuentas para cubrir gastos (no es ingreso). Tipo **Transferencia** = salida hacia tus otras cuentas («{transfer_out}») o pago de tu tarjeta: se guarda pero no cuenta como ingreso ni gasto. Un abono de comercio (reembolso) se guarda como gasto negativo. 📅 = movimiento de otro mes.",
        "Bank amount": "Monto banco",
        "Origin": "Origen",
        "Selected": "Seleccionados",
        "{n} checked transaction(s) have no category. Choose one or uncheck them.":
            "{n} movimiento(s) marcados no tienen categoría. Elígela o desmárcalos.",
        "Import selected": "Importar seleccionados",
    },
}

"""Personal finance: budget, spending, income and monthly savings.

Run with:  streamlit run app.py
"""

from __future__ import annotations

from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

import classifier as cl
import i18n
import import_ui
import sheets

st.set_page_config(page_title="Finanzas personales", page_icon="💰", layout="wide")


def money(x: float) -> str:
    return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"


def month_name(period: pd.Period) -> str:
    return f"{i18n.month_short(period.month)} {period.year}"


# Medium gray readable in both themes (budget mark, zero line).
# The series colors come from the active theme (chartCategoricalColors in config.toml).
NEUTRAL = "#8a8a8a"


# ---------------------------------------------------------------------------
# No credentials: show instructions and stop
# ---------------------------------------------------------------------------
st.title("💰 Finanzas personales")

if not sheets.credentials_configured():
    st.warning(
        "Falta conectar la hoja de Google. Rellena `.streamlit/secrets.toml` "
        "con los datos del JSON de la cuenta de servicio (ver README.md).\n\n"
        "Campos vacíos o con el valor de ejemplo: "
        + ", ".join(f"`{c}`" for c in sheets.missing_fields())
    )
    st.stop()

try:
    txns = sheets.read_transactions()
    budget_history = sheets.read_budget()
except Exception as e:  # wrong credentials, sheet not shared, no internet...
    st.error(f"No se pudo leer la hoja de Google: {e}")
    st.info("Revisa que compartiste la hoja con el correo de la cuenta de servicio (como Editor).")
    st.stop()

txns["month"] = txns["date"].dt.to_period("M")
today = date.today()
current_month = pd.Period(today, "M")

# ---------------------------------------------------------------------------
# Month selector
# ---------------------------------------------------------------------------
# After an import it jumps to the imported month. Otherwise it opens on the last closed month
# (the one before the current) or, if it has no data, on the latest month with data.
months_with_data = sorted(set(txns["month"]), reverse=True)
if "go_to_month" in st.session_state:
    st.session_state["selected_month"] = st.session_state.pop("go_to_month")
elif "selected_month" not in st.session_state:
    st.session_state["selected_month"] = (
        current_month - 1 if (current_month - 1) in months_with_data
        else (months_with_data[0] if months_with_data else current_month)
    )
available_months = sorted(set(months_with_data) | {current_month, st.session_state["selected_month"]}, reverse=True)
month = st.sidebar.selectbox("Mes", available_months, format_func=month_name, key="selected_month")
st.sidebar.caption("Datos guardados en Google Sheets.")
st.sidebar.caption("🌗 Día / noche: menú ⋮ (arriba a la derecha) → Settings.")
if st.sidebar.button("🔄 Recargar datos"):
    sheets.read_transactions.clear()
    sheets.read_budget.clear()
    sheets.read_rules.clear()
    st.rerun()

imported = txns.loc[txns["key"].astype(str) != "", "date"]  # the ones that come from a PDF
last_bank_date = imported.max().date() if not imported.empty else None
month_txns = txns[txns["month"] == month]
month_expenses = month_txns[month_txns["type"] == cl.EXPENSE]
income = month_txns.loc[month_txns["type"] == cl.INCOME, "amount"].sum()
used_savings = month_txns.loc[month_txns["type"] == cl.USED_SAVINGS, "amount"].sum()
expenses = month_expenses["amount"].sum()
fixed = month_expenses.loc[month_expenses["cost_class"] == cl.FIXED, "amount"].sum()
variable = month_expenses.loc[month_expenses["cost_class"] == cl.VARIABLE, "amount"].sum()
savings = income - expenses
budget = sheets.budget_for_month(budget_history, month)  # in force in the chosen month
total_budget = budget["amount"].sum()

# Changing `default` renews the element: that is how the "Ver resumen" button of Import opens this tab.
tab_summary, tab_add, tab_import, tab_txns, tab_budget = st.tabs(
    ["📊 Resumen", "➕ Registrar", "📥 Importar", "📋 Movimientos", "🎯 Presupuesto"],
    default="📊 Resumen" if st.session_state.pop("open_summary", False) else None,
)

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
with tab_summary:
    st.subheader(month_name(month))
    if last_bank_date is not None:
        days = (today - last_bank_date).days
        st.caption(
            f"🏦 Datos del banco al **{last_bank_date:%d/%m/%Y}** "
            + ("(hoy)" if days == 0 else f"(hace {days} día{'s' if days != 1 else ''})")
            + " · último movimiento importado de un estado de cuenta."
        )
    else:
        st.caption("🏦 Aún no has importado ningún estado de cuenta.")
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Ingresos", money(income))
    c2.metric("Ahorros utilizados", money(used_savings),
              help="Dinero que pasaste de tus otras cuentas a la principal (para compras grandes). "
                   "No cuenta como ingreso ni cambia el Ahorro del mes.")
    c3.metric("Gastos totales", money(expenses))
    c4.metric("Gastos fijos", money(fixed))
    c5.metric("Gastos variables", money(variable))
    savings_rate = f"{savings / income:.0%} de los ingresos" if income else None
    c6.metric("Ahorro", money(savings), delta=savings_rate, delta_color="off",
              help="Ingresos − Gastos totales del mes. No suma los ahorros utilizados "
                   "ni cuenta las transferencias entre tus cuentas.")

    if total_budget:
        used = expenses / total_budget
        st.progress(
            min(used, 1.0),
            text=f"Presupuesto: {money(expenses)} de {money(total_budget)} ({used:.0%})"
            + ("  ⚠️ Excedido" if used > 1 else ""),
        )

    # --- Chart: spending and savings per month (last 12 months) ---
    st.markdown("#### Gastos y ahorro por mes")
    if txns.empty:
        st.info("Aún no hay movimientos. Registra el primero en la pestaña ➕ Registrar.")
    else:
        per_month = (
            txns.pivot_table(index="month", columns="type", values="amount", aggfunc="sum", fill_value=0)
            .reindex(columns=[cl.INCOME, cl.EXPENSE], fill_value=0)
            .sort_index()
            .tail(12)
        )
        per_month["Savings"] = per_month[cl.INCOME] - per_month[cl.EXPENSE]
        table = pd.DataFrame({
            "Mes": [month_name(p) for p in per_month.index],
            "order": range(len(per_month)),
            "Ingresos": per_month[cl.INCOME].values,
            "Gastos": per_month[cl.EXPENSE].values,
            "Ahorro": per_month["Savings"].values,
        })
        long = table.melt(id_vars=["Mes", "order"], value_vars=["Gastos", "Ahorro"],
                          var_name="Serie", value_name="Monto")

        month_order = list(table["Mes"])
        bars = (
            alt.Chart(long)
            .mark_bar(cornerRadiusEnd=4, size=18)
            .encode(
                x=alt.X("Mes:N", sort=month_order, title=None, axis=alt.Axis(labelAngle=0)),
                xOffset=alt.XOffset("Serie:N", sort=["Gastos", "Ahorro"]),
                y=alt.Y("Monto:Q", title=None, axis=alt.Axis(format="$,.0f")),
                color=alt.Color(
                    "Serie:N",
                    sort=["Gastos", "Ahorro"],
                    scale=alt.Scale(domain=["Gastos", "Ahorro"]),
                    legend=alt.Legend(orient="top", title=None),
                ),
                tooltip=[
                    alt.Tooltip("Mes:N"),
                    alt.Tooltip("Serie:N"),
                    alt.Tooltip("Monto:Q", format="$,.2f"),
                ],
            )
        )
        zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color=NEUTRAL).encode(y="y:Q")
        st.altair_chart((bars + zero).properties(height=320), width="stretch")

        with st.expander("Ver tabla"):
            st.dataframe(
                table.drop(columns="order"),
                hide_index=True,
                width="stretch",
                column_config={c: st.column_config.NumberColumn(format="dollar")
                               for c in ["Ingresos", "Gastos", "Ahorro"]},
            )

    # --- Spending of the month by category vs budget ---
    st.markdown("#### Gastos del mes por categoría")
    by_category = month_expenses.groupby("category", as_index=False)["amount"].sum()
    comp = budget.rename(columns={"amount": "Presupuesto"}).merge(
        by_category.rename(columns={"amount": "Gastado"}), on="category", how="outer"
    ).fillna(0)
    if comp.empty:
        st.caption("Sin gastos ni presupuesto para este mes.")
    else:
        comp["Restante"] = comp["Presupuesto"] - comp["Gastado"]
        comp["Estado"] = comp.apply(
            lambda r: "—" if r["Presupuesto"] == 0
            else ("⚠️ Excedido" if r["Gastado"] > r["Presupuesto"] else "✅ Dentro"),
            axis=1,
        )
        comp = comp.sort_values("Gastado", ascending=False).rename(columns={"category": "Categoría"})

        base = alt.Chart(comp).encode(
            y=alt.Y("Categoría:N", sort=list(comp["Categoría"]), title=None),
            tooltip=[
                alt.Tooltip("Categoría:N"),
                alt.Tooltip("Gastado:Q", format="$,.2f"),
                alt.Tooltip("Presupuesto:Q", format="$,.2f"),
                alt.Tooltip("Restante:Q", format="$,.2f"),
            ],
        )
        spent = base.transform_calculate(series="'Gastado'").mark_bar(cornerRadiusEnd=4, size=14).encode(
            x=alt.X("Gastado:Q", title=None, axis=alt.Axis(format="$,.0f")),
            color=alt.Color("series:N", legend=None),
        )
        cap = base.transform_filter("datum.Presupuesto > 0").mark_tick(
            color=NEUTRAL, thickness=2, size=22
        ).encode(x="Presupuesto:Q")
        st.altair_chart(
            (spent + cap).properties(height=max(120, 34 * len(comp))),
            width="stretch",
        )
        st.caption("Barra = gastado este mes · Marca gris = presupuesto de la categoría")
        st.dataframe(
            comp,
            hide_index=True,
            width="stretch",
            column_config={c: st.column_config.NumberColumn(format="dollar")
                           for c in ["Presupuesto", "Gastado", "Restante"]},
        )

# ---------------------------------------------------------------------------
# Add entry
# ---------------------------------------------------------------------------
with tab_add:
    kind = st.radio("Tipo", [cl.EXPENSE, cl.INCOME], horizontal=True,
                    format_func=lambda c: i18n.label("type", c))
    if kind == cl.EXPENSE:
        cats = sorted(set(i18n.expense_categories()) | set(budget_history["category"])
                      | set(txns.loc[txns["type"] == cl.EXPENSE, "category"]))
    else:
        cats = sorted(set(i18n.income_categories()) | set(txns.loc[txns["type"] == cl.INCOME, "category"]))

    with st.form("new_entry", clear_on_submit=True):
        c1, c2 = st.columns(2)
        entry_date = c1.date_input("Fecha", value=today, format="DD/MM/YYYY")
        amount = c2.number_input("Monto", min_value=0.0, step=1.0, format="%.2f")
        c3, c4 = st.columns(2)
        category = c3.selectbox("Categoría", cats, accept_new_options=True,
                                help="Puedes escribir una categoría nueva.")
        cost_class = (c4.radio("Clase", [cl.VARIABLE, cl.FIXED], horizontal=True,
                               format_func=lambda c: i18n.label("class", c),
                               help="Fijo: se repite cada mes (renta, internet...). "
                                    "Variable: cambia (comida, salidas...).")
                      if kind == cl.EXPENSE else cl.NO_CLASS)
        description = st.text_input("Descripción (opcional)")
        if st.form_submit_button("Guardar", type="primary"):
            if amount <= 0:
                st.error("El monto debe ser mayor que 0.")
            elif not category:
                st.error("Elige una categoría.")
            else:
                sheets.add_transactions([{
                    "date": entry_date, "type": kind, "cost_class": cost_class, "category": category,
                    "description": description, "amount": amount,
                }])
                st.toast(f"{i18n.label('type', kind)} de {money(amount)} guardado ✅")
                st.rerun()

    # Copy the fixed expenses of the previous month into the selected month
    st.divider()
    previous = month - 1
    previous_fixed = txns[(txns["month"] == previous) & (txns["type"] == cl.EXPENSE)
                          & (txns["cost_class"] == cl.FIXED)]
    already_has_fixed = not month_expenses[month_expenses["cost_class"] == cl.FIXED].empty
    st.markdown(f"**Gastos fijos de {month_name(previous)} → {month_name(month)}**")
    if previous_fixed.empty:
        st.caption(f"No hay gastos fijos en {month_name(previous)} para copiar.")
    else:
        st.caption(f"{len(previous_fixed)} gastos fijos por {money(previous_fixed['amount'].sum())}."
                   + (" Este mes ya tiene gastos fijos: revisa que no se dupliquen." if already_has_fixed else ""))
        if st.button("Copiar gastos fijos"):
            last_day = month.days_in_month
            sheets.add_transactions([
                {
                    "date": date(month.year, month.month, min(d.day, last_day)),
                    "type": cl.EXPENSE, "cost_class": cl.FIXED, "category": r.category,
                    "description": r.description, "amount": r.amount,
                }
                for r, d in zip(previous_fixed.itertuples(), previous_fixed["date"])
            ])
            st.toast("Gastos fijos copiados ✅")
            st.rerun()

# ---------------------------------------------------------------------------
# Import bank statement
# ---------------------------------------------------------------------------
with tab_import:
    import_ui.import_tab(
        txns,
        sorted(set(i18n.expense_categories()) | set(i18n.income_categories()) | set(budget_history["category"])),
        money,
        month_name,
    )

# ---------------------------------------------------------------------------
# Transactions of the month
# ---------------------------------------------------------------------------
with tab_txns:
    st.subheader(f"Movimientos de {month_name(month)}")
    if month_txns.empty:
        st.caption("No hay movimientos este mes.")
    else:
        view = month_txns.sort_values("date", ascending=False)
        st.caption(
            "Puedes corregir **tipo, clase y categoría** directamente en la tabla. "
            "La fecha, la descripción y el monto no se pueden cambiar."
        )
        editable = ["type", "cost_class", "category"]
        edit_cats = sorted(
            set(i18n.expense_categories()) | set(i18n.income_categories()) | set(i18n.suggested_categories())
            | set(budget_history["category"]) | set(txns["category"].astype(str)) - {""}
        )
        with st.expander("➕ Categoría nueva"):
            new_category = st.text_input("Nombre (aparece en la lista de categorías)", key="txn_new_category")
        if new_category.strip():
            edit_cats = sorted(set(edit_cats) | {new_category.strip()})
        edit_round = st.session_state.get("txn_edit_n", 0)  # bumping it resets the table after saving
        # The table shows type and class in the user's language; they are mapped back below.
        shown = view[["date", *editable, "description", "amount"]].copy()
        shown["type"] = shown["type"].map(lambda c: i18n.label("type", c))
        shown["cost_class"] = shown["cost_class"].map(lambda c: i18n.label("class", c))
        edited = st.data_editor(
            shown,
            key=f"txns_{month}_{edit_round}",
            hide_index=True,
            width="stretch",
            disabled=["date", "description", "amount"],
            column_config={
                "date": st.column_config.DateColumn("Fecha", format="DD/MM/YYYY"),
                "type": st.column_config.SelectboxColumn("Tipo", options=i18n.labels("type", cl.TYPES), required=True),
                "cost_class": st.column_config.SelectboxColumn("Clase", options=i18n.labels("class", cl.CLASSES), required=True),
                "category": st.column_config.SelectboxColumn("Categoría", options=edit_cats, required=True),
                "description": "Descripción",
                "amount": st.column_config.NumberColumn("Monto", format="dollar"),
            },
        )
        changes = []
        for i in edited.index:
            now = edited.loc[i, editable]
            if (now != shown.loc[i, editable]).any():
                kind, cost_class = cl.consistent(i18n.code("type", now["type"]), i18n.code("class", now["cost_class"]))
                changes.append({"id": view.loc[i, "id"], "type": kind, "cost_class": cost_class,
                                "category": str(now["category"] or "").strip(),
                                "description": view.loc[i, "description"], "key": view.loc[i, "key"],
                                "amount": view.loc[i, "amount"]})
        if changes:
            st.info(f"{len(changes)} movimiento(s) con cambios sin guardar.")
            if any(c["type"] != cl.EXPENSE and c["amount"] < 0 for c in changes):
                st.warning("Un reembolso (monto negativo) cambiado a Ingreso o Transferencia seguirá siendo negativo.")
            remember = st.checkbox(
                "Recordar para los próximos estados de cuenta",
                help="Actualiza la regla aprendida de ese comercio (solo para movimientos importados), "
                     "así el próximo estado ya viene bien clasificado.",
            )
            if any(not c["category"] for c in changes):
                st.error("Todos los movimientos necesitan categoría.")
            elif st.button("Guardar cambios", type="primary"):
                sheets.update_transactions(changes)
                if remember:
                    new_rules = [
                        {"pattern": cl.normalize(c["description"]), "type": c["type"],
                         "cost_class": c["cost_class"], "category": c["category"]}
                        for c in changes if c["key"] and len(cl.normalize(c["description"])) >= 3
                    ]
                    if new_rules:
                        sheets.save_rules(new_rules)
                st.session_state["txn_edit_n"] = edit_round + 1
                st.toast(f"{len(changes)} movimiento(s) actualizado(s) ✅")
                st.rerun()
        with st.expander("🗑️ Borrar un movimiento"):
            options = {
                r.id: f"{r.date:%d/%m} · {i18n.label('type', r.type)} · {r.category} · {money(r.amount)}"
                      + (f" · {r.description}" if r.description else "")
                for r in view.itertuples()
            }
            chosen = st.selectbox("Movimiento", list(options), format_func=options.get)
            if st.button("Borrar", type="secondary"):
                sheets.delete_transaction(chosen)
                st.toast("Movimiento borrado")
                st.rerun()

# ---------------------------------------------------------------------------
# Budget
# ---------------------------------------------------------------------------
with tab_budget:
    st.subheader(f"Presupuesto de {month_name(month)}")
    st.caption(
        "Elige al guardar: **desde este mes en adelante** (hasta que lo vuelvas a cambiar) o "
        "**solo para este mes** (un extra puntual; el mes siguiente vuelve a su valor). "
        "Los meses anteriores conservan su presupuesto. Añade filas con el + de abajo; "
        "para quitar una categoría, borra su fila."
    )
    initial = budget if not budget_history.empty else pd.DataFrame(
        {"category": i18n.expense_categories(), "amount": [0.0] * len(i18n.expense_categories())}
    )
    edited_budget = st.data_editor(
        initial,
        key=f"budget_{month}",  # resets when the month changes
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "category": st.column_config.TextColumn("Categoría", required=True),
            "amount": st.column_config.NumberColumn("Monto mensual", min_value=0, format="dollar"),
        },
    )
    st.metric("Total presupuestado", money(pd.to_numeric(edited_budget["amount"], errors="coerce").fillna(0).sum()))
    with st.container(horizontal=True):
        from_here = st.button(f"Guardar desde {month_name(month)}", type="primary",
                              help="Aplica a este mes y a los siguientes.")
        only_month = st.button(f"Solo para {month_name(month)}",
                               help="Aplica solo a este mes; el siguiente vuelve al valor que tenía.")
    if from_here or only_month:
        n = sheets.save_budget(month, edited_budget, only_this_month=only_month)
        st.toast(f"Presupuesto guardado: {n} categoría(s) cambiada(s) ✅" if n else "No había cambios")
        st.rerun()

    if not budget_history.empty:
        with st.expander("🕑 Historial de cambios"):
            history = budget_history.sort_values(["since", "category"], ascending=[False, True]).copy()
            history["since"] = history["since"].map(
                lambda d: "Desde siempre" if not d else month_name(pd.Period(d, "M"))
            )
            st.dataframe(
                history[["since", "category", "amount"]],
                hide_index=True,
                width="stretch",
                column_config={
                    "since": "Desde", "category": "Categoría",
                    "amount": st.column_config.NumberColumn("Monto", format="dollar"),
                },
            )

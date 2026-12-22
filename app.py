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
import insights
import sheets
import theme
from i18n import t

# Language: the browser's the first time, then whatever the sidebar selector says.
if "lang" not in st.session_state:
    st.session_state["lang"] = i18n.detect_language(getattr(st.context, "locale", None))
i18n.set_lang(st.session_state["lang"])

st.set_page_config(page_title=t("Personal finance"), page_icon="💰", layout="wide")
st.sidebar.selectbox("Language / Idioma", list(i18n.LANGUAGES), format_func=i18n.LANGUAGES.get, key="lang")

# Look: the system's light/dark the first time, then the sidebar choice (dark or light glass).
native_theme = getattr(getattr(st.context, "theme", None), "type", None)
if "theme" not in st.session_state:
    st.session_state["theme"] = native_theme if native_theme in theme.THEMES else "dark"
st.sidebar.radio(t("Theme"), theme.THEMES, horizontal=True, key="theme",
                 format_func=lambda n: t("Dark") if n == "dark" else t("Light"))
look = st.session_state["theme"]
st.markdown(f"<style>{theme.css(look, native_theme)}</style>", unsafe_allow_html=True)
st.html(f"<script>{theme.MOTION_JS}</script>", unsafe_allow_javascript=True)


def money(x: float) -> str:
    return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"


def month_name(period: pd.Period) -> str:
    return f"{i18n.month_short(period.month)} {period.year}"


PALETTE = theme.palette(st.session_state.get("theme", "dark"))


# ---------------------------------------------------------------------------
# No credentials: show instructions and stop
# ---------------------------------------------------------------------------
st.title("💰 " + t("Personal finance"))

if not sheets.credentials_configured():
    st.warning(
        t("The Google Sheet is not connected. Fill in `.streamlit/secrets.toml` "
          "with the data from the service account JSON (see README.md).")
        + "\n\n" + t("Empty fields or fields with the example value: ")
        + ", ".join(f"`{c}`" for c in sheets.missing_fields())
    )
    st.stop()

try:
    txns = sheets.read_transactions()
    budget_history = sheets.read_budget()
    goals = sheets.read_goals()
except Exception as e:  # wrong credentials, sheet not shared, no internet...
    st.error(t("Could not read the Google Sheet: {error}", error=e))
    st.info(t("Check that you shared the sheet with the service account email (as Editor)."))
    st.stop()

try:
    if not st.session_state.get("trash_purged"):  # once per visit: deleted months expire after 30 days
        sheets.purge_trash()
        st.session_state["trash_purged"] = True
    trash = sheets.read_trash()
except Exception:  # the trash is a convenience; it must never keep the app from opening
    trash = pd.DataFrame(columns=sheets.TRASH_COLS)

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
month = st.sidebar.selectbox(t("Month"), available_months, format_func=month_name, key="selected_month")
st.sidebar.caption(t("Data stored in Google Sheets."))
st.sidebar.caption(t("🌗 Light / dark: ⋮ menu (top right) → Settings."))
if st.sidebar.button(t("🔄 Reload data")):
    sheets.read_transactions.clear()
    sheets.read_budget.clear()
    sheets.read_rules.clear()
    sheets.read_goals.clear()
    sheets.read_imports.clear()
    sheets.read_trash.clear()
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

# Changing `default` renews the element: that is how the "View summary" button of Import opens this tab.
TAB_NAMES = [t("📊 Summary"), t("➕ Add"), t("📥 Import"), t("📋 Transactions"), t("🎯 Budget"), t("🏆 Goals")]
tab_summary, tab_add, tab_import, tab_txns, tab_budget, tab_goals = st.tabs(
    TAB_NAMES,
    default=TAB_NAMES[0] if st.session_state.pop("open_summary", False) else None,
)

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
with tab_summary:
    st.subheader(month_name(month))
    if last_bank_date is not None:
        days = (today - last_bank_date).days
        ago = (t("(today)") if days == 0 else t("({n} day ago)", n=days) if days == 1
               else t("({n} days ago)", n=days))
        st.caption(t("🏦 Bank data as of **{date}** {ago} · latest transaction imported from a statement.",
                     date=f"{last_bank_date:%d/%m/%Y}", ago=ago))
    else:
        st.caption(t("🏦 You have not imported any bank statement yet."))
    st.markdown(theme.totals(
        look, income=money(income), used_savings=money(used_savings), expenses=money(expenses),
        fixed=money(fixed), variable=money(variable), savings=money(savings),
        savings_share=(savings / income) if income else None,
    ), unsafe_allow_html=True)

    if total_budget:
        used = expenses / total_budget
        st.markdown(theme.budget_bar(
            look,
            t("Budget: {spent} of {total} ({pct})", spent=money(expenses), total=money(total_budget), pct=f"{used:.0%}")
            + ("  " + t("⚠️ Exceeded") if used > 1 else ""),
            used,
        ), unsafe_allow_html=True)

    pace = insights.month_pace(month, today, expenses=expenses, fixed=fixed, variable=variable,
                               total_budget=total_budget)
    if pace:
        st.markdown(theme.pace_card(look, pace, money), unsafe_allow_html=True)

    # --- Chart: spending and savings per month (last 12 months) ---
    st.markdown("#### " + t("Expenses and savings per month"))
    if txns.empty:
        st.info(t("There are no transactions yet. Add the first one in the ➕ Add tab."))
    else:
        per_month = (
            txns.pivot_table(index="month", columns="type", values="amount", aggfunc="sum", fill_value=0)
            .reindex(columns=[cl.INCOME, cl.EXPENSE], fill_value=0)
            .sort_index()
            .tail(12)
        )
        per_month["Savings"] = per_month[cl.INCOME] - per_month[cl.EXPENSE]
        L_EXPENSES, L_SAVINGS = t("Expenses"), t("Savings")
        table = pd.DataFrame({
            "month": [month_name(p) for p in per_month.index],
            "income": per_month[cl.INCOME].values,
            "expenses": per_month[cl.EXPENSE].values,
            "savings": per_month["Savings"].values,
        })
        long = (table.melt(id_vars="month", value_vars=["expenses", "savings"], var_name="series", value_name="amount")
                .assign(series=lambda d: d["series"].map({"expenses": L_EXPENSES, "savings": L_SAVINGS})))

        month_order = list(table["month"])
        series_order = [L_EXPENSES, L_SAVINGS]
        bars = (
            alt.Chart(long)
            .mark_bar(cornerRadiusEnd=4, size=18)
            .encode(
                x=alt.X("month:N", sort=month_order, title=None, axis=alt.Axis(labelAngle=0)),
                xOffset=alt.XOffset("series:N", sort=series_order),
                y=alt.Y("amount:Q", title=None, axis=alt.Axis(format="$,.0f")),
                color=alt.Color(
                    "series:N",
                    sort=series_order,
                    scale=alt.Scale(domain=series_order, range=[PALETTE["exp"], PALETTE["sav"]]),
                    legend=alt.Legend(orient="top", title=None),
                ),
                tooltip=[
                    alt.Tooltip("month:N", title=t("Month")),
                    alt.Tooltip("series:N", title=t("Series")),
                    alt.Tooltip("amount:Q", title=t("Amount"), format="$,.2f"),
                ],
            )
        )
        zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color=PALETTE["grid"]).encode(y="y:Q")
        st.altair_chart(theme.chart_config((bars + zero).properties(height=320), look), width="stretch")

        with st.expander(t("View table")):
            st.dataframe(
                table,
                hide_index=True,
                width="stretch",
                column_config={
                    "month": t("Month"),
                    "income": st.column_config.NumberColumn(t("Income"), format="dollar"),
                    "expenses": st.column_config.NumberColumn(L_EXPENSES, format="dollar"),
                    "savings": st.column_config.NumberColumn(L_SAVINGS, format="dollar"),
                },
            )

    # --- Spending of the month by category vs budget ---
    st.markdown("#### " + t("Expenses of the month by category"))
    by_category = month_expenses.groupby("category", as_index=False)["amount"].sum()
    comp = budget.rename(columns={"amount": "budget"}).merge(
        by_category.rename(columns={"amount": "spent"}), on="category", how="outer"
    ).fillna(0)
    if comp.empty:
        st.caption(t("No expenses or budget for this month."))
    else:
        comp = comp.sort_values("spent", ascending=False)
        st.markdown(theme.category_rows(look, comp.to_dict("records"), money), unsafe_allow_html=True)

    trends = insights.category_trends(txns, month)
    if trends:
        st.markdown("#### " + t("Compared with previous months"))
        st.markdown(theme.trend_rows(look, trends, money, in_progress=month == current_month), unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Add entry
# ---------------------------------------------------------------------------
with tab_add:
    kind = st.radio(t("Type"), [cl.EXPENSE, cl.INCOME], horizontal=True,
                    format_func=lambda c: i18n.label("type", c))
    if kind == cl.EXPENSE:
        cats = sorted(set(i18n.expense_categories()) | set(budget_history["category"])
                      | set(txns.loc[txns["type"] == cl.EXPENSE, "category"]))
    else:
        cats = sorted(set(i18n.income_categories()) | set(txns.loc[txns["type"] == cl.INCOME, "category"]))

    with st.form("new_entry", clear_on_submit=True):
        c1, c2 = st.columns(2)
        entry_date = c1.date_input(t("Date"), value=today, format="DD/MM/YYYY")
        amount = c2.number_input(t("Amount"), min_value=0.0, step=1.0, format="%.2f")
        c3, c4 = st.columns(2)
        category = c3.selectbox(t("Category"), cats, accept_new_options=True,
                                help=t("You can type a new category."))
        cost_class = (c4.radio(t("Class"), [cl.VARIABLE, cl.FIXED], horizontal=True,
                               format_func=lambda c: i18n.label("class", c),
                               help=t("Fixed: repeats every month (rent, internet...). "
                                      "Variable: changes (food, going out...)."))
                      if kind == cl.EXPENSE else cl.NO_CLASS)
        description = st.text_input(t("Description (optional)"))
        if st.form_submit_button(t("Save"), type="primary"):
            if amount <= 0:
                st.error(t("The amount must be greater than 0."))
            elif not category:
                st.error(t("Choose a category."))
            else:
                sheets.add_transactions([{
                    "date": entry_date, "type": kind, "cost_class": cost_class, "category": category,
                    "description": description, "amount": amount,
                }])
                st.toast(t("{type} of {amount} saved ✅", type=i18n.label("type", kind), amount=money(amount)))
                st.rerun()

    # Copy the fixed expenses of the previous month into the selected month
    st.divider()
    previous = month - 1
    previous_fixed = txns[(txns["month"] == previous) & (txns["type"] == cl.EXPENSE)
                          & (txns["cost_class"] == cl.FIXED)]
    already_has_fixed = not month_expenses[month_expenses["cost_class"] == cl.FIXED].empty
    st.markdown("**" + t("Fixed expenses of {previous} → {month}", previous=month_name(previous), month=month_name(month)) + "**")
    if previous_fixed.empty:
        st.caption(t("There are no fixed expenses in {previous} to copy.", previous=month_name(previous)))
    else:
        st.caption(t("{n} fixed expenses totaling {total}.", n=len(previous_fixed), total=money(previous_fixed["amount"].sum()))
                   + (" " + t("This month already has fixed expenses: check they are not duplicated.") if already_has_fixed else ""))
        if st.button(t("Copy fixed expenses")):
            last_day = month.days_in_month
            sheets.add_transactions([
                {
                    "date": date(month.year, month.month, min(d.day, last_day)),
                    "type": cl.EXPENSE, "cost_class": cl.FIXED, "category": r.category,
                    "description": r.description, "amount": r.amount,
                }
                for r, d in zip(previous_fixed.itertuples(), previous_fixed["date"])
            ])
            st.toast(t("Fixed expenses copied ✅"))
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
        list(goals["name"]),
    )

# ---------------------------------------------------------------------------
# Transactions of the month
# ---------------------------------------------------------------------------
with tab_txns:
    st.subheader(t("Transactions of {month}", month=month_name(month)))
    if month_txns.empty:
        st.caption(t("There are no transactions this month."))
    else:
        view = month_txns.sort_values("date", ascending=False)
        st.caption(t("You can fix **type, class and category** directly in the table. "
                     "Date, description and amount cannot be changed."))
        editable = ["type", "cost_class", "category"]
        edit_cats = sorted(
            set(i18n.expense_categories()) | set(i18n.income_categories()) | set(i18n.suggested_categories())
            | set(budget_history["category"]) | set(txns["category"].astype(str)) - {""}
        )
        with st.expander(t("➕ New category")):
            new_category = st.text_input(t("Name (appears in the category list)"), key="txn_new_category")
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
                "date": st.column_config.DateColumn(t("Date"), format="DD/MM/YYYY"),
                "type": st.column_config.SelectboxColumn(t("Type"), options=i18n.labels("type", cl.TYPES), required=True),
                "cost_class": st.column_config.SelectboxColumn(t("Class"), options=i18n.labels("class", cl.CLASSES), required=True),
                "category": st.column_config.SelectboxColumn(t("Category"), options=edit_cats, required=True),
                "description": t("Description"),
                "amount": st.column_config.NumberColumn(t("Amount"), format="dollar"),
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
            st.info(t("{n} transaction(s) with unsaved changes.", n=len(changes)))
            if any(c["type"] != cl.EXPENSE and c["amount"] < 0 for c in changes):
                st.warning(t("A refund (negative amount) changed to Income or Transfer will stay negative."))
            remember = st.checkbox(
                t("Remember for the next statements"),
                help=t("Updates the learned rule for that merchant (imported transactions only), "
                       "so the next statement comes already classified."),
            )
            if any(not c["category"] for c in changes):
                st.error(t("All transactions need a category."))
            elif st.button(t("Save changes"), type="primary"):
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
                st.toast(t("{n} transaction(s) updated ✅", n=len(changes)))
                st.rerun()
        with st.expander(t("🗑️ Delete a transaction")):
            options = {
                r.id: f"{r.date:%d/%m} · {i18n.label('type', r.type)} · {r.category} · {money(r.amount)}"
                      + (f" · {r.description}" if r.description else "")
                for r in view.itertuples()
            }
            chosen = st.selectbox(t("Transaction"), list(options), format_func=options.get)
            if st.button(t("Delete"), type="secondary"):
                sheets.delete_transaction(chosen)
                st.toast(t("Transaction deleted"))
                st.rerun()

    # --- Delete a whole month (with a copy that can be restored) and the trash ---
    month_label = f"{i18n.month_long(month.month)} {month.year}"
    with st.expander(t("⚠️ Danger zone: delete the whole month")):
        if month_txns.empty:
            st.caption(t("There is nothing to delete in this month."))
        else:
            st.warning(t(
                "This removes **all {n} transactions of {month}** (income {income}, expenses {expenses}). "
                "Budget and learned rules stay. Savings goals count their deposits from the transactions, "
                "so their progress will drop if this month had deposits.",
                n=len(month_txns), month=month_label, income=money(income), expenses=money(expenses)))
            st.caption(t("A copy is kept for {days} days so you can restore it (see “Recently deleted months” below). "
                         "After that it is erased for good.", days=sheets.TRASH_DAYS))
            round_ = st.session_state.get("del_month_n", 0)
            understood = st.checkbox(t("I understand that these transactions will be deleted"),
                                     key=f"del_ok_{month}_{round_}")
            typed = st.text_input(t("To confirm, type **{month}**", month=month_label), key=f"del_text_{month}_{round_}")
            ready = understood and typed.strip().casefold() == month_label.casefold()
            if st.button(t("Delete the whole month"), type="primary", disabled=not ready, key=f"del_btn_{month}_{round_}"):
                removed = sheets.delete_month(month)
                st.session_state["del_month_n"] = round_ + 1
                st.toast(t("{n} transactions moved to the trash ✅", n=removed))
                st.rerun()

    batches = sheets.trash_batches(trash)
    with st.expander(t("♻️ Recently deleted months ({n})", n=len(batches))):
        if batches.empty:
            st.caption(t("Nothing here. A deleted month can be restored for {days} days.", days=sheets.TRASH_DAYS))
        for b in batches.itertuples():
            left = max((b.expires_at - pd.Timestamp.now()).days, 0)
            c1, c2 = st.columns([4, 1], vertical_alignment="center")
            c1.markdown(t("**{month}** · {n} transactions · deleted on {date} · expires in {left} day(s)",
                          month=month_name(pd.Period(b.month)), n=b.count, date=f"{b.deleted_at:%d/%m/%Y}", left=left))
            if c2.button(t("Restore"), key=f"restore_{b.batch_id}"):
                restored, skipped = sheets.restore_batch(b.batch_id)
                st.session_state["go_to_month"] = pd.Period(b.month)
                if skipped:
                    st.toast(t("{n} restored ✅ · {skipped} skipped because they already exist", n=restored, skipped=skipped))
                else:
                    st.toast(t("{n} restored ✅", n=restored))
                st.rerun()

# ---------------------------------------------------------------------------
# Budget
# ---------------------------------------------------------------------------
with tab_budget:
    st.subheader(t("Budget of {month}", month=month_name(month)))
    st.caption(t("When saving, choose: **from this month on** (until you change it again) or "
                 "**only for this month** (a one-off extra; next month goes back to its value). "
                 "Earlier months keep their budget. Add rows with the + below; "
                 "to remove a category, delete its row."))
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
            "category": st.column_config.TextColumn(t("Category"), required=True),
            "amount": st.column_config.NumberColumn(t("Monthly amount"), min_value=0, format="dollar"),
        },
    )
    st.metric(t("Total budgeted"), money(pd.to_numeric(edited_budget["amount"], errors="coerce").fillna(0).sum()))
    with st.container(horizontal=True):
        from_here = st.button(t("Save from {month}", month=month_name(month)), type="primary",
                              help=t("Applies to this month and the following ones."))
        only_month = st.button(t("Only for {month}", month=month_name(month)),
                               help=t("Applies to this month only; the next one goes back to the value it had."))
    if from_here or only_month:
        n = sheets.save_budget(month, edited_budget, only_this_month=only_month)
        st.toast(t("Budget saved: {n} category(ies) changed ✅", n=n) if n else t("There were no changes"))
        st.rerun()

    if not budget_history.empty:
        with st.expander(t("🕑 Change history")):
            history = budget_history.sort_values(["since", "category"], ascending=[False, True]).copy()
            history["since"] = history["since"].map(
                lambda d: t("Always") if not d else month_name(pd.Period(d, "M"))
            )
            st.dataframe(
                history[["since", "category", "amount"]],
                hide_index=True,
                width="stretch",
                column_config={
                    "since": t("Since"), "category": t("Category"),
                    "amount": st.column_config.NumberColumn(t("Amount"), format="dollar"),
                },
            )

# ---------------------------------------------------------------------------
# Savings goals
# ---------------------------------------------------------------------------
with tab_goals:
    st.subheader(t("Savings goals"))
    st.caption(t("A deposit counts when its category is the goal's name (type Transfer): choose it when you "
                 "import a statement or edit a transaction. A withdrawal uses type Used savings with the goal as "
                 "category. Use a name that no expense category has."))
    progress = [insights.goal_progress(g, txns, today) for g in goals.to_dict("records")]
    if progress:
        st.markdown(theme.goals_summary(
            look,
            saved=money(sum(g["saved"] for g in progress)),
            target=money(sum(g["target"] for g in progress)),
            this_month=money(insights.saved_in_month(txns, list(goals["name"]), month)),
        ), unsafe_allow_html=True)
        st.markdown(theme.goal_cards(look, progress, money, month_name), unsafe_allow_html=True)
    else:
        st.info(t("You have no goals yet. Add the first one in the table below."))

    st.markdown("#### " + t("Edit goals"))
    goals_round = st.session_state.get("goals_edit_n", 0)
    table = goals.copy()
    table["deadline"] = table["deadline"].map(lambda d: pd.to_datetime(d).date() if d else None)
    edited_goals = st.data_editor(
        table, key=f"goals_{goals_round}", num_rows="dynamic", hide_index=True, width="stretch",
        column_config={
            "name": st.column_config.TextColumn(t("Goal"), required=True),
            "target": st.column_config.NumberColumn(t("Target"), min_value=0, format="dollar"),
            "saved_before": st.column_config.NumberColumn(
                t("Already saved"), min_value=0, format="dollar",
                help=t("What you had saved before using the app. Deposits made from now on are added to it.")),
            "deadline": st.column_config.DateColumn(t("Deadline (optional)"), format="DD/MM/YYYY"),
            "emergency": st.column_config.CheckboxColumn(
                t("Emergency fund"), help=t("Shows how many months of your expenses it covers.")),
        },
    )
    if st.button(t("Save goals"), type="primary"):
        names = [str(n).strip() for n in edited_goals["name"].dropna() if str(n).strip()]
        expense_names = set(txns.loc[txns["type"] == cl.EXPENSE, "category"]) | set(budget_history["category"])
        if len(set(names)) != len(names):
            st.error(t("Two goals have the same name."))
        elif set(names) & expense_names:
            st.error(t("These names are already expense categories: {names}. Choose another name.",
                       names=", ".join(sorted(set(names) & expense_names))))
        else:
            n = sheets.save_goals(edited_goals)
            st.session_state["goals_edit_n"] = goals_round + 1
            st.toast(t("{n} goal(s) saved ✅", n=n))
            st.rerun()

"""Import tab: upload a bank statement, review the classification and save.

Flow:
  1. The PDF is read and validated (the balances must add up). A strip summarizes the result.
  2. Transactions that were already imported (same key) are skipped.
  3. Merchants without a rule are classified once in a grouped table; that creates rules which
     are saved and reused in the next statements.
     Optional: with an Anthropic API key, the AI proposes those categories (with masked data).
  4. You review row by row, tick ✅ the ones you want and they are saved to Transactions.
  5. Success screen with a shortcut to the summary of the imported month.
"""

from __future__ import annotations

from collections import Counter

import pandas as pd
import streamlit as st

import classifier as cl
import i18n
import llm
import parser_bg
import sheets
from i18n import t


def _base_profile(goal_names: list[str]) -> dict[str, tuple[str, str]]:
    """Type and class implied by each well-known category (completed with your history and rules)."""
    profile = {"Freelance": (cl.INCOME, cl.NO_CLASS)}
    for goal in goal_names:  # money sent to a savings goal is a transfer, never an expense
        profile[goal] = (cl.TRANSFER, cl.NO_CLASS)
    for names in i18n.all_builtin_category_names():  # every language: data may have been saved in another one
        profile.update({
            names["transfer_out"]: (cl.TRANSFER, cl.NO_CLASS),
            names["card_payment"]: (cl.TRANSFER, cl.NO_CLASS),
            names["used_savings"]: (cl.USED_SAVINGS, cl.NO_CLASS),
            names["salary"]: (cl.INCOME, cl.NO_CLASS),
            names["interest"]: (cl.INCOME, cl.NO_CLASS),
        })
    return profile


@st.cache_data(show_spinner=False)
def _read(content: bytes) -> parser_bg.Statement:
    return parser_bg.read_pdf(content)


def _category_profile(txns: pd.DataFrame, rules: list[dict], goal_names: list[str]) -> dict[str, tuple[str, str]]:
    """category -> (type, class) from your history; ambiguous ones (e.g. "Others") are left out."""
    profile = _base_profile(goal_names)
    for cat, sub in txns[txns["category"].astype(str) != ""].groupby("category"):
        if sub["type"].nunique() == 1:
            profile[cat] = Counter(zip(sub["type"], sub["cost_class"])).most_common(1)[0][0]
    for r in rules:
        profile[r["category"]] = cl.consistent(r["type"], r["cost_class"])
    return profile


def _period_of(statement: parser_bg.Statement, dates) -> pd.Period:
    if statement.period:
        return pd.Period(f"{statement.period[0]}-{statement.period[1]:02d}", "M")
    return Counter(pd.Period(d, "M") for d in dates).most_common(1)[0][0]


def _recent_imports(month_name) -> None:
    """The latest imports, each one with a button to undo it."""
    log = sheets.read_imports().head(5)
    if log.empty:
        return
    with st.expander(t("🕑 Recent imports")):
        st.caption(t("Undoing an import deletes the transactions it added. The rules it taught are kept."))
        for r in log.itertuples():
            when = str(r.imported_at).replace("T", " ")[:16]
            c1, c2 = st.columns([4, 1], vertical_alignment="center")
            c1.markdown(t("**{file}** · {n} transactions · {when}", file=r.file or "—", n=r.count, when=when))
            confirm = c2.checkbox(t("Sure?"), key=f"undo_ok_{r.id}")
            if c2.button(t("Undo"), key=f"undo_{r.id}", disabled=not confirm):
                removed = sheets.undo_import(r.id)
                st.toast(t("Import undone: {n} transactions deleted", n=removed))
                st.rerun()


def _success_screen(ok: dict, month_name) -> None:
    with st.container(border=True):
        month_text = f"{i18n.month_long(ok['month'].month)} {ok['month'].year}"
        st.success(
            t("Done: **{n}** transactions of **{month}** were imported and **{rules}** new rule(s) saved.",
              n=ok["n"], month=month_text, rules=ok["rules"])
            if ok["rules"] else
            t("Done: **{n}** transactions of **{month}** were imported.", n=ok["n"], month=month_text)
        )
        c1, c2, c3, c4 = st.columns(4)
        c1.metric(t("Expenses"), ok["expenses"])
        c2.metric(t("Income"), ok["income"])
        c3.metric(t("Used savings"), ok["used_savings"])
        c4.metric(t("Transfers (not counted)"), ok["transfers"])
        b1, b2, _ = st.columns([2, 2, 3])
        if b1.button(t("📊 View summary of {month}", month=month_name(ok["month"])), type="primary"):
            st.session_state["go_to_month"] = ok["month"]
            st.session_state["open_summary"] = True
            del st.session_state["imp_ok"]
            st.rerun()
        if b2.button(t("Import another statement")):
            del st.session_state["imp_ok"]
            st.rerun()
        if ok.get("import_id") and st.button(t("↩️ Undo this import"), key="undo_last"):
            sheets.undo_import(ok["import_id"])
            del st.session_state["imp_ok"]
            st.toast(t("Import undone: {n} transactions deleted", n=ok["n"]))
            st.rerun()


def import_tab(txns: pd.DataFrame, base_categories: list[str], money, month_name, goal_names: list[str]) -> None:
    st.subheader(t("Import bank statement"))
    _recent_imports(month_name)
    if "imp_ok" in st.session_state:
        _success_screen(st.session_state["imp_ok"], month_name)
        return

    n = st.session_state.get("imp_n", 0)  # changing the uploader key empties it
    uploaded = st.file_uploader(t("Banco General statement (PDF)"), type="pdf", key=f"imp_pdf_{n}")
    if uploaded is None:
        st.caption(t("Upload the PDF and review each transaction before saving it. "
                     "The categories you choose are remembered for the next statements."))
        return

    with st.spinner(t("Reading the PDF…")):
        statement = _read(uploaded.getvalue())
    for e in statement.errors:
        st.error(i18n.show(e))
    if statement.errors:
        st.stop()

    # --- New transactions (without the ones already imported) ---
    existing = set(txns["key"]) - {""}
    rows, repeated = [], 0
    for txn in statement.transactions:
        key = parser_bg.transaction_key(statement, txn)
        if key in existing:
            repeated += 1
            continue
        rows.append({
            "key": key, "date": txn.date, "original": txn.description,
            "description": cl.clean(txn.description), "bank_amount": txn.amount, "out_of_period": txn.out_of_period,
        })

    rules = sheets.read_rules()
    names = i18n.builtin_category_names()
    profile = _category_profile(txns, rules, goal_names)
    base = pd.DataFrame(rows)
    first_pass = [cl.classify(r.original, r.bank_amount, statement.holder, rules, names) for r in base.itertuples()]
    resolved = sum(c.origin != "unclassified" for c in first_pass)

    # --- Summary ---
    with st.container(border=True):
        st.markdown(t("**{bank}** · account {account} · {holder}", bank=statement.bank, account=statement.account, holder=statement.holder))
        c1, c2, c3, c4 = st.columns(4)
        if statement.period:
            c1.metric(t("Period"), f"{i18n.month_long(statement.period[1]).capitalize()} {statement.period[0]}")
        c2.metric(t("New transactions"), len(rows),
                  delta=t("{n} already imported", n=repeated) if repeated else None, delta_color="off")
        c3.metric(t("Balances"), t("✅ Match"),
                  help=t("Opening balance ${opening} → closing ${closing}",
                         opening=f"{statement.opening_balance:,.2f}", closing=f"{statement.closing_balance:,.2f}")
                  if statement.opening_balance is not None and statement.closing_balance is not None else None)
        c4.metric(t("Resolved automatically"), t("{n} of {total}", n=resolved, total=len(rows)) if rows else "—",
                  help=t("Classified by your learned rules and the built-in bank rules."))
    for w in statement.warnings:
        st.caption("ℹ️ " + i18n.show(w) + " " + t("They come unchecked in the review."))
    if not rows:
        st.info(t("All the transactions in this PDF were already imported."))
        return

    categories = sorted(
        set(base_categories) | set(goal_names) | set(i18n.suggested_categories()) | {r["category"] for r in rules}
        | set(txns["category"].astype(str)) - {""}
    )
    with st.expander(t("➕ Create new categories")):
        extra = st.text_input(
            t("Separated by commas"), key=f"imp_extra_{uploaded.file_id}",
            help=t("They appear in the lists below. The AI can also propose new categories."),
        )
    categories = sorted(set(categories) | {c.strip() for c in extra.split(",") if c.strip()})

    # --- Step 1: merchants without a rule, grouped ---
    unruled = base.assign(
        pattern=[cl.normalize(o) for o in base["original"]],
        type=[c.type for c in first_pass],
        pending=[c.origin == "unclassified" for c in first_pass],
    ).query("pending")
    new_rules: list[dict] = []
    if not unruled.empty:
        st.markdown("#### " + t("1. Classify the new merchants (only once)"))
        groups = (
            unruled.groupby("pattern", as_index=False)
            .agg(times=("key", "size"), total=("bank_amount", "sum"), type=("type", "first"))
        )
        groups["cost_class"] = groups["type"].map(lambda t: cl.VARIABLE if t == cl.EXPENSE else cl.NO_CLASS)
        groups["category"] = None
        groups["ai"] = ""

        # --- Optional AI suggestions ---
        ai_key = f"imp_ai_{uploaded.file_id}_{len(rules)}"
        to_send = llm.sendable(groups[["pattern", "times", "total"]].to_dict("records"), statement.holder)
        if llm.available():
            def ask_ai() -> None:
                try:
                    with st.spinner(t("Asking Claude…")):
                        st.session_state[ai_key] = llm.suggest(to_send, statement.holder, categories, rules)
                    st.rerun()
                except llm.AIError as e:
                    st.error(i18n.show(e.args[0]))

            b1, b2 = st.columns([2, 3], vertical_alignment="center")
            if b1.button(t("✨ Suggest {n} categories with AI", n=len(to_send)), type="primary",
                         disabled=not to_send, key=f"btn_{ai_key}"):
                ask_ai()
            auto = b2.checkbox(t("Suggest automatically on upload"), key="imp_auto_ai")
            attempts = st.session_state.setdefault("imp_ai_attempts", set())
            if auto and to_send and ai_key not in st.session_state and ai_key not in attempts:
                attempts.add(ai_key)  # a single automatic attempt per file, even if it fails
                ask_ai()
            with st.expander(t("See what will be sent to Anthropic")):
                st.caption(t("Only these **masked** descriptions (no account or card numbers, no your "
                             "name and no third-party names), together with your confirmed rules as examples. "
                             "Suggestions arrive filled in: review them, nothing is saved until you import."))
                st.dataframe(
                    pd.DataFrame(llm.prepare(to_send, statement.holder)).drop(columns="id"),
                    hide_index=True, width="stretch", height=200,
                )
        else:
            st.caption(t("✨ AI suggestions are off (optional): add `anthropic_api_key` to "
                         "`.streamlit/secrets.toml` to enable them."))
        suggested: dict = st.session_state.get(ai_key, {})
        for i, pattern in groups["pattern"].items():
            if pattern in suggested:
                sg = suggested[pattern]
                groups.loc[i, ["type", "cost_class", "category", "ai"]] = [sg["type"], sg["cost_class"], sg["category"], "✨"]
        categories = sorted(set(categories) | {sg["category"] for sg in suggested.values()})
        # Pending first (the already suggested ones last), and within each group the most frequent.
        groups = groups.assign(_done=groups["category"].notna()).sort_values(
            ["_done", "times", "total"], ascending=[True, False, True]
        )
        # The editor shows the type and class in the user's language.
        shown = groups[["ai", "pattern", "times", "total", "type", "cost_class", "category"]].copy()
        shown["type"] = shown["type"].map(lambda c: i18n.label("type", c))
        shown["cost_class"] = shown["cost_class"].map(lambda c: i18n.label("class", c))

        advanced = st.toggle(
            t("Advanced options (type, class and pattern)"), key="imp_advanced",
            help=t("By default, type and class are deduced from the category. Here you can change them and "
                   "shorten the pattern so one rule covers variants "
                   "(e.g. `ACH XPRESS A LUIS ORTEGA`)."),
        )
        progress = st.empty()
        edited = st.data_editor(
            shown,
            key=f"imp_groups_{uploaded.file_id}_{len(rules)}_{len(suggested)}",
            hide_index=True, width="stretch",
            column_order=None if advanced else ["ai", "pattern", "times", "total", "category"],
            disabled=["ai", "times", "total"] if advanced else ["ai", "pattern", "times", "total", "type", "cost_class"],
            column_config={
                "ai": st.column_config.TextColumn(t("AI"), width="small"),
                "pattern": st.column_config.TextColumn(t("Merchant"), required=True),
                "times": st.column_config.NumberColumn(t("Times")),
                "total": st.column_config.NumberColumn(t("Total"), format="dollar"),
                "type": st.column_config.SelectboxColumn(t("Type"), options=i18n.labels("type", cl.TYPES), required=True),
                "cost_class": st.column_config.SelectboxColumn(t("Class"), options=i18n.labels("class", cl.CLASSES), required=True),
                "category": st.column_config.SelectboxColumn(t("Category"), options=categories),
            },
        )
        for idx, r in edited.iterrows():
            pattern = str(r["pattern"] or "").strip().upper()
            if r["category"] and len(pattern) >= 3:
                if advanced:
                    kind, cost_class = cl.consistent(i18n.code("type", r["type"]), i18n.code("class", r["cost_class"]))
                else:
                    kind, cost_class = profile.get(r["category"]) or cl.consistent(groups.at[idx, "type"], groups.at[idx, "cost_class"])
                new_rules.append({"pattern": pattern, "type": kind, "cost_class": cost_class, "category": r["category"]})
        done = int(edited["category"].fillna("").astype(bool).sum())
        progress.progress(
            done / len(edited), text=t("{done} of {total} classified", done=done, total=len(edited))
            + ("" if done == len(edited) else " · " + t("the rest are left for the manual review")),
        )

    # --- Step 2: row-by-row review ---
    all_rules = rules + new_rules
    classified = [cl.classify(r.original, r.bank_amount, statement.holder, all_rules, names) for r in base.itertuples()]
    review = pd.DataFrame({
        "import": [bool(c.category) and not f for c, f in zip(classified, base["out_of_period"])],
        "date": base["date"],
        "description": [("📅 " if f else "") + d for d, f in zip(base["description"], base["out_of_period"])],
        "bank_amount": base["bank_amount"],
        "type": [i18n.label("type", c.type) for c in classified],
        "cost_class": [i18n.label("class", c.cost_class) for c in classified],
        "category": [c.category or None for c in classified],
        "origin": [i18n.label("origin", c.origin) for c in classified],
    })
    st.markdown("#### " + t("2. Review and check what you want to save"))
    st.caption(t("Type **Used savings** = money coming in from your other accounts to cover expenses "
                 "(not income). Type **Transfer** = money going out to your other accounts (\"{transfer_out}\") "
                 "or your card payment: it is saved but counts neither as income nor as expense. A merchant "
                 "credit (refund) is saved as a negative expense. 📅 = transaction from another month.",
                 transfer_out=names["transfer_out"]))
    if goal_names:
        st.caption(t("Savings goals ({goals}): choose one as the category to record the transfer as a deposit to that goal.",
                     goals=", ".join(goal_names)))
    ed = st.data_editor(
        review,
        key=f"imp_rev_{uploaded.file_id}_{len(rules)}",
        hide_index=True, width="stretch", height=480,
        disabled=["date", "description", "bank_amount", "origin"],
        column_config={
            "import": st.column_config.CheckboxColumn("✅"),
            "date": st.column_config.DateColumn(t("Date"), format="DD/MM/YYYY"),
            "description": t("Description"),
            "bank_amount": st.column_config.NumberColumn(t("Bank amount"), format="dollar"),
            "type": st.column_config.SelectboxColumn(t("Type"), options=i18n.labels("type", cl.TYPES), required=True),
            "cost_class": st.column_config.SelectboxColumn(t("Class"), options=i18n.labels("class", cl.CLASSES), required=True),
            "category": st.column_config.SelectboxColumn(t("Category"), options=categories),
            "origin": t("Origin"),
        },
    )

    chosen = ed[ed["import"]].assign(type=lambda d: d["type"].map(lambda t: i18n.code("type", t)),
                                      cost_class=lambda d: d["cost_class"].map(lambda c: i18n.code("class", c)))
    no_category = chosen[chosen["category"].isna() | (chosen["category"] == "")]
    stored = [cl.stored_amount(r.type, r.bank_amount) for r in chosen.itertuples()]
    expenses = sum(a for a, t in zip(stored, chosen["type"]) if t == cl.EXPENSE)
    income = sum(a for a, t in zip(stored, chosen["type"]) if t == cl.INCOME)
    used_savings = sum(a for a, t in zip(stored, chosen["type"]) if t == cl.USED_SAVINGS)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(t("Selected"), t("{n} of {total}", n=len(chosen), total=len(ed)))
    c2.metric(t("Expenses"), money(expenses))
    c3.metric(t("Income"), money(income))
    c4.metric(t("Used savings"), money(used_savings))
    if not no_category.empty:
        st.warning(t("{n} checked transaction(s) have no category. Choose one or uncheck them.", n=len(no_category)))

    if st.button(t("Import selected"), type="primary", disabled=chosen.empty or not no_category.empty):
        to_save = []
        for idx, r in chosen.iterrows():
            kind, cost_class = cl.consistent(r["type"], r["cost_class"])
            to_save.append({
                "date": base.at[idx, "date"], "type": kind, "cost_class": cost_class,
                "category": r["category"], "description": base.at[idx, "description"],
                "amount": cl.stored_amount(kind, float(r["bank_amount"])), "key": base.at[idx, "key"],
            })
        sheets.add_transactions(to_save)
        if new_rules:
            sheets.save_rules(new_rules)
        period = _period_of(statement, [t_["date"] for t_ in to_save])
        import_id = sheets.log_import(uploaded.name, str(period), [t_["key"] for t_ in to_save if t_["key"]])
        by_type = Counter(t["type"] for t in to_save)
        st.session_state["imp_ok"] = {
            "n": len(to_save), "rules": len(new_rules), "import_id": import_id,
            "month": period,
            "expenses": money(sum(t["amount"] for t in to_save if t["type"] == cl.EXPENSE)),
            "income": money(sum(t["amount"] for t in to_save if t["type"] == cl.INCOME)),
            "used_savings": money(sum(t["amount"] for t in to_save if t["type"] == cl.USED_SAVINGS)),
            "transfers": by_type[cl.TRANSFER],
        }
        st.session_state["imp_n"] = n + 1
        st.rerun()

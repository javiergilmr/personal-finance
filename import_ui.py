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


def _base_profile() -> dict[str, tuple[str, str]]:
    """Type and class implied by each well-known category (completed with your history and rules)."""
    names = i18n.builtin_category_names()
    return {
        names["transfer_out"]: (cl.TRANSFER, cl.NO_CLASS),
        names["card_payment"]: (cl.TRANSFER, cl.NO_CLASS),
        names["used_savings"]: (cl.USED_SAVINGS, cl.NO_CLASS),
        names["salary"]: (cl.INCOME, cl.NO_CLASS),
        "Freelance": (cl.INCOME, cl.NO_CLASS),
        names["interest"]: (cl.INCOME, cl.NO_CLASS),
    }


@st.cache_data(show_spinner="Leyendo el PDF…")
def _read(content: bytes) -> parser_bg.Statement:
    return parser_bg.read_pdf(content)


def _category_profile(txns: pd.DataFrame, rules: list[dict]) -> dict[str, tuple[str, str]]:
    """category -> (type, class) from your history; ambiguous ones (e.g. "Others") are left out."""
    profile = _base_profile()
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


def _success_screen(ok: dict, month_name) -> None:
    with st.container(border=True):
        st.success(
            f"Listo: se importaron **{ok['n']}** movimientos de "
            f"**{i18n.month_long(ok['month'].month)} {ok['month'].year}**"
            + (f" y se guardaron **{ok['rules']}** regla(s) nueva(s)." if ok["rules"] else ".")
        )
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Gastos", ok["expenses"])
        c2.metric("Ingresos", ok["income"])
        c3.metric("Ahorros utilizados", ok["used_savings"])
        c4.metric("Transferencias (no cuentan)", ok["transfers"])
        b1, b2, _ = st.columns([2, 2, 3])
        if b1.button(f"📊 Ver resumen de {month_name(ok['month'])}", type="primary"):
            st.session_state["go_to_month"] = ok["month"]
            st.session_state["open_summary"] = True
            del st.session_state["imp_ok"]
            st.rerun()
        if b2.button("Importar otro estado"):
            del st.session_state["imp_ok"]
            st.rerun()


def import_tab(txns: pd.DataFrame, base_categories: list[str], money, month_name) -> None:
    st.subheader("Importar estado de cuenta")
    if "imp_ok" in st.session_state:
        _success_screen(st.session_state["imp_ok"], month_name)
        return

    n = st.session_state.get("imp_n", 0)  # changing the uploader key empties it
    uploaded = st.file_uploader("Estado de cuenta de Banco General (PDF)", type="pdf", key=f"imp_pdf_{n}")
    if uploaded is None:
        st.caption(
            "Sube el PDF y revisa cada movimiento antes de guardarlo. "
            "Las categorías que elijas se recuerdan para los próximos estados."
        )
        return

    statement = _read(uploaded.getvalue())
    for e in statement.errors:
        st.error(e)
    if statement.errors:
        st.stop()

    # --- New transactions (without the ones already imported) ---
    existing = set(txns["key"]) - {""}
    rows, repeated = [], 0
    for t in statement.transactions:
        key = parser_bg.transaction_key(statement, t)
        if key in existing:
            repeated += 1
            continue
        rows.append({
            "key": key, "date": t.date, "original": t.description,
            "description": cl.clean(t.description), "bank_amount": t.amount, "out_of_period": t.out_of_period,
        })

    rules = sheets.read_rules()
    names = i18n.builtin_category_names()
    profile = _category_profile(txns, rules)
    base = pd.DataFrame(rows)
    first_pass = [cl.classify(r.original, r.bank_amount, statement.holder, rules, names) for r in base.itertuples()]
    resolved = sum(c.origin != "unclassified" for c in first_pass)

    # --- Summary ---
    with st.container(border=True):
        st.markdown(f"**{statement.bank}** · cuenta {statement.account} · {statement.holder}")
        c1, c2, c3, c4 = st.columns(4)
        if statement.period:
            c1.metric("Periodo", f"{i18n.month_long(statement.period[1]).capitalize()} {statement.period[0]}")
        c2.metric("Movimientos nuevos", len(rows),
                  delta=f"{repeated} ya importados" if repeated else None, delta_color="off")
        c3.metric("Saldos", "✅ Cuadran",
                  help=f"Saldo inicial ${statement.opening_balance:,.2f} → final ${statement.closing_balance:,.2f}"
                  if statement.opening_balance is not None and statement.closing_balance is not None else None)
        c4.metric("Resueltos solos", f"{resolved} de {len(rows)}" if rows else "—",
                  help="Los clasifican tus reglas aprendidas y las reglas integradas del banco.")
    for w in statement.warnings:
        st.caption(f"ℹ️ {w} Vienen desmarcados en la revisión.")
    if not rows:
        st.info("Todos los movimientos de este PDF ya estaban importados.")
        return

    categories = sorted(
        set(base_categories) | set(i18n.suggested_categories()) | {r["category"] for r in rules}
        | set(txns["category"].astype(str)) - {""}
    )
    with st.expander("➕ Crear categorías nuevas"):
        extra = st.text_input(
            "Separadas por coma", key=f"imp_extra_{uploaded.file_id}",
            help="Aparecen en las listas de abajo. La IA también puede proponer categorías nuevas.",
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
        st.markdown("#### 1. Clasifica los comercios nuevos (una sola vez)")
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
                    with st.spinner("Consultando a Claude…"):
                        st.session_state[ai_key] = llm.suggest(to_send, statement.holder, categories, rules)
                    st.rerun()
                except llm.AIError as e:
                    st.error(str(e))

            b1, b2 = st.columns([2, 3], vertical_alignment="center")
            if b1.button(f"✨ Sugerir {len(to_send)} categorías con IA", type="primary",
                         disabled=not to_send, key=f"btn_{ai_key}"):
                ask_ai()
            auto = b2.checkbox("Sugerir automáticamente al subir", key="imp_auto_ai")
            attempts = st.session_state.setdefault("imp_ai_attempts", set())
            if auto and to_send and ai_key not in st.session_state and ai_key not in attempts:
                attempts.add(ai_key)  # a single automatic attempt per file, even if it fails
                ask_ai()
            with st.expander("Ver qué se enviará a Anthropic"):
                st.caption(
                    "Solo estas descripciones **enmascaradas** (sin números de cuenta ni tarjeta, sin tu "
                    "nombre y sin nombres de terceros), junto con tus reglas confirmadas como ejemplos. "
                    "Las sugerencias llegan rellenadas: revísalas, nada se guarda hasta que importes."
                )
                st.dataframe(
                    pd.DataFrame(llm.prepare(to_send, statement.holder)).drop(columns="id"),
                    hide_index=True, width="stretch", height=200,
                )
        else:
            st.caption(
                "✨ Sugerencias con IA desactivadas (opcional): añade `anthropic_api_key` a "
                "`.streamlit/secrets.toml` para activarlas."
            )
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
            "Opciones avanzadas (tipo, clase y patrón)", key="imp_advanced",
            help="Por defecto, tipo y clase se deducen de la categoría. Aquí puedes cambiarlos y "
                 "acortar el patrón para que una regla cubra variantes "
                 "(p. ej. `ACH XPRESS A LUIS ORTEGA`).",
        )
        progress = st.empty()
        edited = st.data_editor(
            shown,
            key=f"imp_groups_{uploaded.file_id}_{len(rules)}_{len(suggested)}",
            hide_index=True, width="stretch",
            column_order=None if advanced else ["ai", "pattern", "times", "total", "category"],
            disabled=["ai", "times", "total"] if advanced else ["ai", "pattern", "times", "total", "type", "cost_class"],
            column_config={
                "ai": st.column_config.TextColumn("IA", width="small"),
                "pattern": st.column_config.TextColumn("Comercio", required=True),
                "times": st.column_config.NumberColumn("Veces"),
                "total": st.column_config.NumberColumn("Total", format="dollar"),
                "type": st.column_config.SelectboxColumn("Tipo", options=i18n.labels("type", cl.TYPES), required=True),
                "cost_class": st.column_config.SelectboxColumn("Clase", options=i18n.labels("class", cl.CLASSES), required=True),
                "category": st.column_config.SelectboxColumn("Categoría", options=categories),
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
            done / len(edited), text=f"{done} de {len(edited)} clasificados"
            + ("" if done == len(edited) else " · los demás quedan para la revisión manual"),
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
    st.markdown("#### 2. Revisa y marca lo que quieres guardar")
    st.caption(
        "Tipo **Ahorro utilizado** = dinero que entra desde tus otras cuentas para cubrir gastos "
        "(no es ingreso). Tipo **Transferencia** = salida hacia tus otras cuentas («Envío a otra cuenta») "
        "o pago de tu tarjeta: se guarda pero no cuenta como ingreso ni gasto. Un abono de comercio "
        "(reembolso) se guarda como gasto negativo. 📅 = movimiento de otro mes."
    )
    ed = st.data_editor(
        review,
        key=f"imp_rev_{uploaded.file_id}_{len(rules)}",
        hide_index=True, width="stretch", height=480,
        disabled=["date", "description", "bank_amount", "origin"],
        column_config={
            "import": st.column_config.CheckboxColumn("✅"),
            "date": st.column_config.DateColumn("Fecha", format="DD/MM/YYYY"),
            "description": "Descripción",
            "bank_amount": st.column_config.NumberColumn("Monto banco", format="dollar"),
            "type": st.column_config.SelectboxColumn("Tipo", options=i18n.labels("type", cl.TYPES), required=True),
            "cost_class": st.column_config.SelectboxColumn("Clase", options=i18n.labels("class", cl.CLASSES), required=True),
            "category": st.column_config.SelectboxColumn("Categoría", options=categories),
            "origin": "Origen",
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
    c1.metric("Seleccionados", f"{len(chosen)} de {len(ed)}")
    c2.metric("Gastos", money(expenses))
    c3.metric("Ingresos", money(income))
    c4.metric("Ahorros utilizados", money(used_savings))
    if not no_category.empty:
        st.warning(f"{len(no_category)} movimiento(s) marcados no tienen categoría. Elígela o desmárcalos.")

    if st.button("Importar seleccionados", type="primary", disabled=chosen.empty or not no_category.empty):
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
        by_type = Counter(t["type"] for t in to_save)
        st.session_state["imp_ok"] = {
            "n": len(to_save), "rules": len(new_rules),
            "month": _period_of(statement, [t["date"] for t in to_save]),
            "expenses": money(sum(t["amount"] for t in to_save if t["type"] == cl.EXPENSE)),
            "income": money(sum(t["amount"] for t in to_save if t["type"] == cl.INCOME)),
            "used_savings": money(sum(t["amount"] for t in to_save if t["type"] == cl.USED_SAVINGS)),
            "transfers": by_type[cl.TRANSFER],
        }
        st.session_state["imp_n"] = n + 1
        st.rerun()

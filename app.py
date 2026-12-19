"""Finanzas personales: presupuesto, gastos, ingresos y ahorro mensual.

Ejecutar con:  streamlit run app.py
"""

from __future__ import annotations

from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

import clasificador as cl
import importar_ui
import sheets

st.set_page_config(page_title="Finanzas personales", page_icon="💰", layout="wide")

CATEGORIAS_GASTO = [
    "Vivienda", "Servicios", "Alimentación", "Transporte", "Salud",
    "Educación", "Entretenimiento", "Suscripciones", "Deudas", "Otros",
]
CATEGORIAS_INGRESO = ["Salario", "Freelance", "Inversiones", "Otros"]
MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


def dinero(x: float) -> str:
    return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"


def nombre_mes(periodo: pd.Period) -> str:
    return f"{MESES[periodo.month - 1]} {periodo.year}"


# Gris medio legible en ambos temas (marca de presupuesto, línea del cero).
# Los colores de las series los pone el tema activo (chartCategoricalColors en config.toml).
NEUTRO = "#8a8a8a"


# ---------------------------------------------------------------------------
# Sin credenciales: mostrar instrucciones y parar
# ---------------------------------------------------------------------------
st.title("💰 Finanzas personales")

if not sheets.credenciales_configuradas():
    st.warning(
        "Falta conectar la hoja de Google. Rellena `.streamlit/secrets.toml` "
        "con los datos del JSON de la cuenta de servicio (ver README.md).\n\n"
        "Campos vacíos o con el valor de ejemplo: "
        + ", ".join(f"`{c}`" for c in sheets.campos_faltantes())
    )
    st.stop()

try:
    movs = sheets.leer_movimientos()
    historial_pres = sheets.leer_presupuesto()
except Exception as e:  # credenciales mal, hoja no compartida, sin internet...
    st.error(f"No se pudo leer la hoja de Google: {e}")
    st.info("Revisa que compartiste la hoja con el correo de la cuenta de servicio (como Editor).")
    st.stop()

movs["mes"] = movs["fecha"].dt.to_period("M")
hoy = date.today()
mes_actual = pd.Period(hoy, "M")

# ---------------------------------------------------------------------------
# Selector de mes
# ---------------------------------------------------------------------------
# Tras importar se salta al mes importado. Si no, se abre en el último mes cerrado
# (el anterior al actual) o, si no tiene datos, en el último mes con datos.
con_datos = sorted(set(movs["mes"]), reverse=True)
if "ir_a_mes" in st.session_state:
    st.session_state["mes_sel"] = st.session_state.pop("ir_a_mes")
elif "mes_sel" not in st.session_state:
    st.session_state["mes_sel"] = (
        mes_actual - 1 if (mes_actual - 1) in con_datos else (con_datos[0] if con_datos else mes_actual)
    )
meses_disponibles = sorted(set(con_datos) | {mes_actual, st.session_state["mes_sel"]}, reverse=True)
mes = st.sidebar.selectbox("Mes", meses_disponibles, format_func=nombre_mes, key="mes_sel")
st.sidebar.caption("Datos guardados en Google Sheets.")
st.sidebar.caption("🌗 Día / noche: menú ⋮ (arriba a la derecha) → Settings.")
if st.sidebar.button("🔄 Recargar datos"):
    sheets.leer_movimientos.clear()
    sheets.leer_presupuesto.clear()
    sheets.leer_reglas.clear()
    st.rerun()

importados = movs.loc[movs["clave"].astype(str) != "", "fecha"]  # los que vienen de un PDF
ultimo_banco = importados.max().date() if not importados.empty else None
del_mes = movs[movs["mes"] == mes]
gastos_mes = del_mes[del_mes["tipo"] == "Gasto"]
ingresos = del_mes.loc[del_mes["tipo"] == "Ingreso", "monto"].sum()
ahorros_usados = del_mes.loc[del_mes["tipo"] == "Ahorro utilizado", "monto"].sum()
enviado = del_mes.loc[(del_mes["tipo"] == "Transferencia") & (del_mes["categoria"] == cl.CATEGORIA_ENVIO),
                      "monto"].sum()
gastos = gastos_mes["monto"].sum()
fijos = gastos_mes.loc[gastos_mes["clase"] == "Fijo", "monto"].sum()
variables = gastos_mes.loc[gastos_mes["clase"] == "Variable", "monto"].sum()
ahorro = ingresos - gastos
presupuesto = sheets.presupuesto_del_mes(historial_pres, mes)  # vigente en el mes elegido
total_presupuesto = presupuesto["monto"].sum()

# Cambiar `default` renueva el elemento: así el botón «Ver resumen» de Importar abre esa pestaña.
tab_resumen, tab_registrar, tab_importar, tab_movs, tab_pres = st.tabs(
    ["📊 Resumen", "➕ Registrar", "📥 Importar", "📋 Movimientos", "🎯 Presupuesto"],
    default="📊 Resumen" if st.session_state.pop("abrir_resumen", False) else None,
)

# ---------------------------------------------------------------------------
# Resumen
# ---------------------------------------------------------------------------
with tab_resumen:
    st.subheader(nombre_mes(mes))
    if ultimo_banco is not None:
        dias = (hoy - ultimo_banco).days
        st.caption(
            f"🏦 Datos del banco al **{ultimo_banco:%d/%m/%Y}** "
            + ("(hoy)" if dias == 0 else f"(hace {dias} día{'s' if dias != 1 else ''})")
            + " · último movimiento importado de un estado de cuenta."
        )
    else:
        st.caption("🏦 Aún no has importado ningún estado de cuenta.")
    c1, c2, c4, c5, c6, c7 = st.columns(6)
    c1.metric("Ingresos", dinero(ingresos))
    c2.metric("Ahorros utilizados", dinero(ahorros_usados),
              help="Dinero que pasaste de tus otras cuentas a la principal (para compras grandes). "
                   "No cuenta como ingreso ni cambia el Ahorro del mes.")
    # «Enviado a otras cuentas» (`enviado`) está calculado pero oculto; para mostrarlo: añadir una
    # columna más y c3.metric("Enviado a otras cuentas", dinero(enviado)).
    c4.metric("Gastos totales", dinero(gastos))
    c5.metric("Gastos fijos", dinero(fijos))
    c6.metric("Gastos variables", dinero(variables))
    tasa = f"{ahorro / ingresos:.0%} de los ingresos" if ingresos else None
    c7.metric("Ahorro", dinero(ahorro), delta=tasa, delta_color="off",
              help="Ingresos − Gastos totales del mes. No suma los ahorros utilizados "
                   "ni cuenta las transferencias entre tus cuentas.")

    if total_presupuesto:
        usado = gastos / total_presupuesto
        st.progress(
            min(usado, 1.0),
            text=f"Presupuesto: {dinero(gastos)} de {dinero(total_presupuesto)} ({usado:.0%})"
            + ("  ⚠️ Excedido" if usado > 1 else ""),
        )

    # --- Gráfica: gastos y ahorro por mes (últimos 12 meses) ---
    st.markdown("#### Gastos y ahorro por mes")
    if movs.empty:
        st.info("Aún no hay movimientos. Registra el primero en la pestaña ➕ Registrar.")
    else:
        por_mes = (
            movs.pivot_table(index="mes", columns="tipo", values="monto", aggfunc="sum", fill_value=0)
            .reindex(columns=["Ingreso", "Gasto"], fill_value=0)
            .sort_index()
            .tail(12)
        )
        por_mes["Ahorro"] = por_mes["Ingreso"] - por_mes["Gasto"]
        tabla = pd.DataFrame({
            "Mes": [nombre_mes(p) for p in por_mes.index],
            "orden": range(len(por_mes)),
            "Ingresos": por_mes["Ingreso"].values,
            "Gastos": por_mes["Gasto"].values,
            "Ahorro": por_mes["Ahorro"].values,
        })
        largo = tabla.melt(id_vars=["Mes", "orden"], value_vars=["Gastos", "Ahorro"],
                           var_name="Serie", value_name="Monto")

        orden_meses = list(tabla["Mes"])
        barras = (
            alt.Chart(largo)
            .mark_bar(cornerRadiusEnd=4, size=18)
            .encode(
                x=alt.X("Mes:N", sort=orden_meses, title=None, axis=alt.Axis(labelAngle=0)),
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
        cero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color=NEUTRO).encode(y="y:Q")
        st.altair_chart((barras + cero).properties(height=320), width="stretch")

        with st.expander("Ver tabla"):
            st.dataframe(
                tabla.drop(columns="orden"),
                hide_index=True,
                width="stretch",
                column_config={c: st.column_config.NumberColumn(format="dollar")
                               for c in ["Ingresos", "Gastos", "Ahorro"]},
            )

    # --- Gastos del mes por categoría vs presupuesto ---
    st.markdown("#### Gastos del mes por categoría")
    por_cat = gastos_mes.groupby("categoria", as_index=False)["monto"].sum()
    comp = presupuesto.rename(columns={"monto": "Presupuesto"}).merge(
        por_cat.rename(columns={"monto": "Gastado"}), on="categoria", how="outer"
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
        comp = comp.sort_values("Gastado", ascending=False).rename(columns={"categoria": "Categoría"})

        base = alt.Chart(comp).encode(
            y=alt.Y("Categoría:N", sort=list(comp["Categoría"]), title=None),
            tooltip=[
                alt.Tooltip("Categoría:N"),
                alt.Tooltip("Gastado:Q", format="$,.2f"),
                alt.Tooltip("Presupuesto:Q", format="$,.2f"),
                alt.Tooltip("Restante:Q", format="$,.2f"),
            ],
        )
        gastado = base.transform_calculate(serie="'Gastado'").mark_bar(cornerRadiusEnd=4, size=14).encode(
            x=alt.X("Gastado:Q", title=None, axis=alt.Axis(format="$,.0f")),
            color=alt.Color("serie:N", legend=None),
        )
        tope = base.transform_filter("datum.Presupuesto > 0").mark_tick(
            color=NEUTRO, thickness=2, size=22
        ).encode(x="Presupuesto:Q")
        st.altair_chart(
            (gastado + tope).properties(height=max(120, 34 * len(comp))),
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
# Registrar
# ---------------------------------------------------------------------------
with tab_registrar:
    tipo = st.radio("Tipo", ["Gasto", "Ingreso"], horizontal=True)
    if tipo == "Gasto":
        cats = sorted(set(CATEGORIAS_GASTO) | set(historial_pres["categoria"])
                      | set(movs.loc[movs["tipo"] == "Gasto", "categoria"]))
    else:
        cats = sorted(set(CATEGORIAS_INGRESO) | set(movs.loc[movs["tipo"] == "Ingreso", "categoria"]))

    with st.form("nuevo", clear_on_submit=True):
        c1, c2 = st.columns(2)
        fecha = c1.date_input("Fecha", value=hoy, format="DD/MM/YYYY")
        monto = c2.number_input("Monto", min_value=0.0, step=1.0, format="%.2f")
        c3, c4 = st.columns(2)
        categoria = c3.selectbox("Categoría", cats, accept_new_options=True,
                                 help="Puedes escribir una categoría nueva.")
        clase = (c4.radio("Clase", ["Variable", "Fijo"], horizontal=True,
                          help="Fijo: se repite cada mes (renta, internet...). "
                               "Variable: cambia (comida, salidas...).")
                 if tipo == "Gasto" else "—")
        descripcion = st.text_input("Descripción (opcional)")
        if st.form_submit_button("Guardar", type="primary"):
            if monto <= 0:
                st.error("El monto debe ser mayor que 0.")
            elif not categoria:
                st.error("Elige una categoría.")
            else:
                sheets.agregar_movimientos([{
                    "fecha": fecha, "tipo": tipo, "clase": clase, "categoria": categoria,
                    "descripcion": descripcion, "monto": monto,
                }])
                st.toast(f"{tipo} de {dinero(monto)} guardado ✅")
                st.rerun()

    # Copiar gastos fijos del mes anterior al mes seleccionado
    st.divider()
    anterior = mes - 1
    fijos_ant = movs[(movs["mes"] == anterior) & (movs["tipo"] == "Gasto") & (movs["clase"] == "Fijo")]
    ya_hay_fijos = not gastos_mes[gastos_mes["clase"] == "Fijo"].empty
    st.markdown(f"**Gastos fijos de {nombre_mes(anterior)} → {nombre_mes(mes)}**")
    if fijos_ant.empty:
        st.caption(f"No hay gastos fijos en {nombre_mes(anterior)} para copiar.")
    else:
        st.caption(f"{len(fijos_ant)} gastos fijos por {dinero(fijos_ant['monto'].sum())}."
                   + (" Este mes ya tiene gastos fijos: revisa que no se dupliquen." if ya_hay_fijos else ""))
        if st.button("Copiar gastos fijos"):
            ultimo_dia = mes.days_in_month
            sheets.agregar_movimientos([
                {
                    "fecha": date(mes.year, mes.month, min(f.day, ultimo_dia)),
                    "tipo": "Gasto", "clase": "Fijo", "categoria": r.categoria,
                    "descripcion": r.descripcion, "monto": r.monto,
                }
                for r, f in zip(fijos_ant.itertuples(), fijos_ant["fecha"])
            ])
            st.toast("Gastos fijos copiados ✅")
            st.rerun()

# ---------------------------------------------------------------------------
# Importar estado de cuenta
# ---------------------------------------------------------------------------
with tab_importar:
    importar_ui.pestana_importar(
        movs,
        sorted(set(CATEGORIAS_GASTO) | set(CATEGORIAS_INGRESO) | set(historial_pres["categoria"])),
        dinero,
        nombre_mes,
    )

# ---------------------------------------------------------------------------
# Movimientos del mes
# ---------------------------------------------------------------------------
with tab_movs:
    st.subheader(f"Movimientos de {nombre_mes(mes)}")
    if del_mes.empty:
        st.caption("No hay movimientos este mes.")
    else:
        vista = del_mes.sort_values("fecha", ascending=False)
        st.caption(
            "Puedes corregir **tipo, clase y categoría** directamente en la tabla. "
            "La fecha, la descripción y el monto no se pueden cambiar."
        )
        cols_ed = ["tipo", "clase", "categoria"]
        cats_ed = sorted(
            set(CATEGORIAS_GASTO) | set(CATEGORIAS_INGRESO) | set(importar_ui.CATEGORIAS_SUGERIDAS)
            | set(historial_pres["categoria"]) | set(movs["categoria"].astype(str)) - {""}
        )
        with st.expander("➕ Categoría nueva"):
            nueva_cat = st.text_input("Nombre (aparece en la lista de categorías)", key="mov_cat_nueva")
        if nueva_cat.strip():
            cats_ed = sorted(set(cats_ed) | {nueva_cat.strip()})
        n_ed = st.session_state.get("mov_edit_n", 0)  # subirlo reinicia la tabla tras guardar
        editado = st.data_editor(
            vista[["fecha", *cols_ed, "descripcion", "monto"]],
            key=f"movs_{mes}_{n_ed}",
            hide_index=True,
            width="stretch",
            disabled=["fecha", "descripcion", "monto"],
            column_config={
                "fecha": st.column_config.DateColumn("Fecha", format="DD/MM/YYYY"),
                "tipo": st.column_config.SelectboxColumn("Tipo", options=cl.TIPOS, required=True),
                "clase": st.column_config.SelectboxColumn("Clase", options=cl.CLASES, required=True),
                "categoria": st.column_config.SelectboxColumn("Categoría", options=cats_ed, required=True),
                "descripcion": "Descripción",
                "monto": st.column_config.NumberColumn("Monto", format="dollar"),
            },
        )
        cambios = []
        for i in editado.index:
            ahora = editado.loc[i, cols_ed]
            if (ahora != vista.loc[i, cols_ed]).any():
                tipo, clase = cl.coherente(ahora["tipo"], ahora["clase"])
                cambios.append({"id": vista.loc[i, "id"], "tipo": tipo, "clase": clase,
                                "categoria": str(ahora["categoria"] or "").strip(),
                                "descripcion": vista.loc[i, "descripcion"], "clave": vista.loc[i, "clave"],
                                "monto": vista.loc[i, "monto"]})
        if cambios:
            st.info(f"{len(cambios)} movimiento(s) con cambios sin guardar.")
            if any(c["tipo"] != "Gasto" and c["monto"] < 0 for c in cambios):
                st.warning("Un reembolso (monto negativo) cambiado a Ingreso o Transferencia seguirá siendo negativo.")
            recordar = st.checkbox(
                "Recordar para los próximos estados de cuenta",
                help="Actualiza la regla aprendida de ese comercio (solo para movimientos importados), "
                     "así el próximo estado ya viene bien clasificado.",
            )
            if any(not c["categoria"] for c in cambios):
                st.error("Todos los movimientos necesitan categoría.")
            elif st.button("Guardar cambios", type="primary"):
                sheets.actualizar_movimientos(cambios)
                if recordar:
                    reglas_nuevas = [
                        {"patron": cl.normalizar(c["descripcion"]), "tipo": c["tipo"],
                         "clase": c["clase"], "categoria": c["categoria"]}
                        for c in cambios if c["clave"] and len(cl.normalizar(c["descripcion"])) >= 3
                    ]
                    if reglas_nuevas:
                        sheets.guardar_reglas(reglas_nuevas)
                st.session_state["mov_edit_n"] = n_ed + 1
                st.toast(f"{len(cambios)} movimiento(s) actualizado(s) ✅")
                st.rerun()
        with st.expander("🗑️ Borrar un movimiento"):
            opciones = {
                r.id: f"{r.fecha:%d/%m} · {r.tipo} · {r.categoria} · {dinero(r.monto)}"
                      + (f" · {r.descripcion}" if r.descripcion else "")
                for r in vista.itertuples()
            }
            elegido = st.selectbox("Movimiento", list(opciones), format_func=opciones.get)
            if st.button("Borrar", type="secondary"):
                sheets.borrar_movimiento(elegido)
                st.toast("Movimiento borrado")
                st.rerun()

# ---------------------------------------------------------------------------
# Presupuesto
# ---------------------------------------------------------------------------
with tab_pres:
    st.subheader(f"Presupuesto de {nombre_mes(mes)}")
    st.caption(
        "Elige al guardar: **desde este mes en adelante** (hasta que lo vuelvas a cambiar) o "
        "**solo para este mes** (un extra puntual; el mes siguiente vuelve a su valor). "
        "Los meses anteriores conservan su presupuesto. Añade filas con el + de abajo; "
        "para quitar una categoría, borra su fila."
    )
    inicial = presupuesto if not historial_pres.empty else pd.DataFrame(
        {"categoria": CATEGORIAS_GASTO, "monto": [0.0] * len(CATEGORIAS_GASTO)}
    )
    editado = st.data_editor(
        inicial,
        key=f"presupuesto_{mes}",  # se reinicia al cambiar de mes
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "categoria": st.column_config.TextColumn("Categoría", required=True),
            "monto": st.column_config.NumberColumn("Monto mensual", min_value=0, format="dollar"),
        },
    )
    st.metric("Total presupuestado", dinero(pd.to_numeric(editado["monto"], errors="coerce").fillna(0).sum()))
    with st.container(horizontal=True):
        desde_aqui = st.button(f"Guardar desde {nombre_mes(mes)}", type="primary",
                               help="Aplica a este mes y a los siguientes.")
        solo_mes = st.button(f"Solo para {nombre_mes(mes)}",
                             help="Aplica solo a este mes; el siguiente vuelve al valor que tenía.")
    if desde_aqui or solo_mes:
        n = sheets.guardar_presupuesto(mes, editado, solo_este_mes=solo_mes)
        st.toast(f"Presupuesto guardado: {n} categoría(s) cambiada(s) ✅" if n else "No había cambios")
        st.rerun()

    if not historial_pres.empty:
        with st.expander("🕑 Historial de cambios"):
            hist = historial_pres.sort_values(["desde", "categoria"], ascending=[False, True]).copy()
            hist["desde"] = hist["desde"].map(
                lambda d: "Desde siempre" if not d else nombre_mes(pd.Period(d, "M"))
            )
            st.dataframe(
                hist[["desde", "categoria", "monto"]],
                hide_index=True,
                width="stretch",
                column_config={
                    "desde": "Desde", "categoria": "Categoría",
                    "monto": st.column_config.NumberColumn("Monto", format="dollar"),
                },
            )

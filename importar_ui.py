"""Pestaña «Importar»: sube un estado de cuenta, revisa la clasificación y guarda.

Flujo:
  1. Se lee el PDF y se valida (los saldos deben cuadrar).
  2. Se omiten los movimientos ya importados (misma clave).
  3. Los comercios sin regla se clasifican una sola vez en una tabla agrupada;
     eso crea reglas que se guardan y se reutilizan en los próximos estados.
     Opcional: con una API key de Anthropic, la IA propone esas categorías (con datos enmascarados).
4. Revisas fila por fila, marcas ✅ las que quieres y se guardan en Movimientos.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

import clasificador as cl
import llm
import parser_bg
import sheets

CATEGORIAS_SUGERIDAS = [
    "Supermercado", "Restaurantes y delivery", "Gimnasio", "Comisiones bancarias",
    "Transferencia entre cuentas", "Pago de tarjeta", "Salario", "Inversiones",
]


@st.cache_data(show_spinner="Leyendo el PDF…")
def _leer(contenido: bytes) -> parser_bg.Estado:
    return parser_bg.leer_pdf(contenido)


def _coherente(tipo: str | None, clase: str | None) -> tuple[str, str]:
    tipo = tipo if tipo in cl.TIPOS else "Gasto"
    if tipo == "Gasto":
        return tipo, clase if clase in ("Fijo", "Variable") else "Variable"
    return tipo, "—"


def pestana_importar(movs: pd.DataFrame, categorias_base: list[str], dinero) -> None:
    st.subheader("Importar estado de cuenta")
    n = st.session_state.get("imp_n", 0)  # cambiar la clave del uploader lo vacía
    archivo = st.file_uploader("Estado de cuenta de Banco General (PDF)", type="pdf", key=f"imp_pdf_{n}")
    if archivo is None:
        st.caption(
            "Sube el PDF y revisa cada movimiento antes de guardarlo. "
            "Las categorías que elijas se recuerdan para los próximos estados."
        )
        return

    estado = _leer(archivo.getvalue())
    if estado.cuenta or estado.titular:
        st.caption(f"{estado.banco} · cuenta {estado.cuenta} · {estado.titular}")
    for e in estado.errores:
        st.error(e)
    if estado.errores:
        st.stop()
    for a in estado.avisos:
        st.info(a)

    # --- Movimientos nuevos (sin los ya importados) ---
    existentes = set(movs["clave"]) - {""}
    filas, repetidos = [], 0
    for m in estado.movimientos:
        clave = parser_bg.clave_movimiento(estado, m)
        if clave in existentes:
            repetidos += 1
            continue
        filas.append({
            "clave": clave, "fecha": m.fecha, "original": m.descripcion,
            "descripcion": cl.limpiar(m.descripcion), "monto_banco": m.monto,
        })
    st.write(f"**{len(filas)}** movimientos nuevos" + (f" · {repetidos} ya importados (omitidos)" if repetidos else ""))
    if not filas:
        return
    base = pd.DataFrame(filas)

    reglas = sheets.leer_reglas()
    categorias = sorted(
        set(categorias_base) | set(CATEGORIAS_SUGERIDAS) | {r["categoria"] for r in reglas}
        | set(movs["categoria"].astype(str)) - {""}
    )
    extra = st.text_input(
        "Categorías nuevas (separadas por coma)", key=f"imp_extra_{archivo.file_id}",
        help="Aparecen en las listas de abajo.",
    )
    categorias = sorted(set(categorias) | {c.strip() for c in extra.split(",") if c.strip()})

    # --- Paso 1: comercios sin regla, agrupados ---
    clasif0 = [cl.clasificar(r.original, r.monto_banco, estado.titular, reglas) for r in base.itertuples()]
    sin_regla = base.assign(
        patron=[cl.normalizar(o) for o in base["original"]],
        tipo=[c.tipo for c in clasif0],
        pendiente=[c.origen == "sin clasificar" for c in clasif0],
    ).query("pendiente")
    nuevas: list[dict] = []
    if not sin_regla.empty:
        st.markdown("#### 1. Clasifica los comercios nuevos (una vez)")
        st.caption(
            "Cada fila agrupa movimientos iguales. Elige la categoría y se aplicará a todos; "
            "además se guarda como regla. Puedes **acortar el patrón** para que cubra variantes "
            "(p. ej. `ACH XPRESS A LUIS ORTEGA`). Las filas sin categoría quedan para la revisión manual."
        )
        grupos = (
            sin_regla.groupby("patron", as_index=False)
            .agg(veces=("clave", "size"), total=("monto_banco", "sum"), tipo=("tipo", "first"))
            .sort_values(["veces", "total"], ascending=[False, True])
        )
        grupos["clase"] = grupos["tipo"].map(lambda t: "Variable" if t == "Gasto" else "—")
        grupos["categoria"] = None
        grupos["ia"] = ""

        # --- Sugerencias opcionales de la IA ---
        clave_ia = f"imp_ia_{archivo.file_id}_{len(reglas)}"
        sugeridas: dict = st.session_state.get(clave_ia, {})
        lista = llm.enviables(grupos[["patron", "veces", "total"]].to_dict("records"), estado.titular)
        if llm.disponible():
            with st.expander("✨ Sugerir categorías con IA"):
                st.caption(
                    "Se envían a Anthropic solo las descripciones **enmascaradas** (sin números de "
                    "cuenta ni tarjeta, sin tu nombre y sin nombres de terceros), con tus reglas "
                    "confirmadas como ejemplos. Las sugerencias llegan rellenadas: revísalas, "
                    "nada se guarda hasta que importes."
                )
                st.dataframe(
                    pd.DataFrame(llm.preparar(lista, estado.titular)).drop(columns="id"),
                    hide_index=True, width="stretch", height=200,
                )
                if st.button(f"Sugerir {len(lista)} comercio(s) con IA", key=f"btn_{clave_ia}"):
                    try:
                        with st.spinner("Consultando a Claude…"):
                            st.session_state[clave_ia] = llm.sugerir(lista, estado.titular, categorias, reglas)
                        st.rerun()
                    except llm.ErrorIA as e:
                        st.error(str(e))
        else:
            st.caption(
                "✨ Sugerencias con IA desactivadas (opcional): añade `anthropic_api_key` a "
                "`.streamlit/secrets.toml` para activarlas."
            )
        for i, patron in grupos["patron"].items():
            if patron in sugeridas:
                sg = sugeridas[patron]
                grupos.loc[i, ["tipo", "clase", "categoria", "ia"]] = [sg["tipo"], sg["clase"], sg["categoria"], "✨"]
        categorias = sorted(set(categorias) | {sg["categoria"] for sg in sugeridas.values()})

        editado = st.data_editor(
            grupos[["ia", "patron", "veces", "total", "tipo", "clase", "categoria"]],
            key=f"imp_grupos_{archivo.file_id}_{len(reglas)}_{len(sugeridas)}",
            hide_index=True, width="stretch",
            disabled=["ia", "veces", "total"],
            column_config={
                "ia": st.column_config.TextColumn("IA", width="small"),
                "patron": st.column_config.TextColumn("Patrón", required=True),
                "veces": st.column_config.NumberColumn("Veces"),
                "total": st.column_config.NumberColumn("Total", format="dollar"),
                "tipo": st.column_config.SelectboxColumn("Tipo", options=cl.TIPOS, required=True),
                "clase": st.column_config.SelectboxColumn("Clase", options=cl.CLASES, required=True),
                "categoria": st.column_config.SelectboxColumn("Categoría", options=categorias),
            },
        )
        for r in editado.itertuples():
            patron = str(r.patron or "").strip().upper()
            if r.categoria and len(patron) >= 3:
                tipo, clase = _coherente(r.tipo, r.clase)
                nuevas.append({"patron": patron, "tipo": tipo, "clase": clase, "categoria": r.categoria})
        if nuevas:
            st.caption(f"{len(nuevas)} regla(s) nueva(s) se guardarán al importar.")

    # --- Paso 2: revisión fila por fila ---
    todas = reglas + nuevas
    clasif = [cl.clasificar(r.original, r.monto_banco, estado.titular, todas) for r in base.itertuples()]
    revision = pd.DataFrame({
        "Importar": [bool(c.categoria) for c in clasif],
        "Fecha": base["fecha"],
        "Descripción": base["descripcion"],
        "Monto": base["monto_banco"],
        "Tipo": [c.tipo for c in clasif],
        "Clase": [c.clase for c in clasif],
        "Categoría": [c.categoria or None for c in clasif],
        "Origen": [c.origen for c in clasif],
    })
    st.markdown("#### 2. Revisa y marca lo que quieres guardar")
    st.caption(
        "Tipo **Transferencia** = movimiento entre tus cuentas o pago de tu tarjeta: se guarda pero "
        "no cuenta como ingreso ni gasto. Un abono de comercio (reembolso) se guarda como gasto negativo."
    )
    ed = st.data_editor(
        revision,
        key=f"imp_rev_{archivo.file_id}_{len(reglas)}",
        hide_index=True, width="stretch", height=480,
        disabled=["Fecha", "Descripción", "Monto", "Origen"],
        column_config={
            "Importar": st.column_config.CheckboxColumn("✅"),
            "Fecha": st.column_config.DateColumn("Fecha", format="DD/MM/YYYY"),
            "Monto": st.column_config.NumberColumn("Monto banco", format="dollar"),
            "Tipo": st.column_config.SelectboxColumn("Tipo", options=cl.TIPOS, required=True),
            "Clase": st.column_config.SelectboxColumn("Clase", options=cl.CLASES, required=True),
            "Categoría": st.column_config.SelectboxColumn("Categoría", options=categorias),
        },
    )

    elegidos = ed[ed["Importar"]]
    sin_cat = elegidos[elegidos["Categoría"].isna() | (elegidos["Categoría"] == "")]
    guardados = [
        cl.monto_guardado(r.Tipo, r.Monto) for r in elegidos.itertuples()
    ]
    gasto = sum(m for m, t in zip(guardados, elegidos["Tipo"]) if t == "Gasto")
    ingreso = sum(m for m, t in zip(guardados, elegidos["Tipo"]) if t == "Ingreso")
    c1, c2, c3 = st.columns(3)
    c1.metric("Seleccionados", f"{len(elegidos)} de {len(ed)}")
    c2.metric("Gastos", dinero(gasto))
    c3.metric("Ingresos", dinero(ingreso))
    if not sin_cat.empty:
        st.warning(f"{len(sin_cat)} movimiento(s) marcados no tienen categoría. Elígela o desmárcalos.")

    if st.button("Importar seleccionados", type="primary", disabled=elegidos.empty or not sin_cat.empty):
        a_guardar = []
        for idx, r in elegidos.iterrows():
            tipo, clase = _coherente(r["Tipo"], r["Clase"])
            a_guardar.append({
                "fecha": base.at[idx, "fecha"], "tipo": tipo, "clase": clase,
                "categoria": r["Categoría"], "descripcion": base.at[idx, "descripcion"],
                "monto": cl.monto_guardado(tipo, float(r["Monto"])), "clave": base.at[idx, "clave"],
            })
        sheets.agregar_movimientos(a_guardar)
        if nuevas:
            sheets.guardar_reglas(nuevas)
        st.session_state["imp_n"] = n + 1
        st.toast(f"{len(a_guardar)} movimientos importados ✅")
        st.rerun()

"""Pestaña «Importar»: sube un estado de cuenta, revisa la clasificación y guarda.

Flujo:
  1. Se lee el PDF y se valida (los saldos deben cuadrar). Una franja resume el resultado.
  2. Se omiten los movimientos ya importados (misma clave).
  3. Los comercios sin regla se clasifican una sola vez en una tabla agrupada;
     eso crea reglas que se guardan y se reutilizan en los próximos estados.
     Opcional: con una API key de Anthropic, la IA propone esas categorías (con datos enmascarados).
  4. Revisas fila por fila, marcas ✅ las que quieres y se guardan en Movimientos.
  5. Pantalla de éxito con acceso directo al resumen del mes importado.
"""

from __future__ import annotations

from collections import Counter

import pandas as pd
import streamlit as st

import clasificador as cl
import llm
import parser_bg
import sheets

CATEGORIAS_SUGERIDAS = [
    "Supermercado", "Restaurantes y delivery", "Gimnasio", "Comisiones bancarias",
    cl.CATEGORIA_ENVIO, "Pago de tarjeta", "Salario", "Inversiones", cl.CATEGORIA_AHORRO,
]
# Tipo y clase que implica cada categoría conocida (se completa con tu historial y tus reglas).
PERFIL_BASE = {
    "Transferencia entre cuentas": ("Transferencia", "—"),
    cl.CATEGORIA_ENVIO: ("Transferencia", "—"),
    "Pago de tarjeta": ("Transferencia", "—"),
    cl.CATEGORIA_AHORRO: ("Ahorro utilizado", "—"),
    "Salario": ("Ingreso", "—"),
    "Freelance": ("Ingreso", "—"),
    "Inversiones": ("Ingreso", "—"),
}
MESES_LARGOS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
                "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


@st.cache_data(show_spinner="Leyendo el PDF…")
def _leer(contenido: bytes) -> parser_bg.Estado:
    return parser_bg.leer_pdf(contenido)


_coherente = cl.coherente


def _perfil_categorias(movs: pd.DataFrame, reglas: list[dict]) -> dict[str, tuple[str, str]]:
    """categoría -> (tipo, clase) según tu historial; las ambiguas (p. ej. «Otros») se omiten."""
    perfil = dict(PERFIL_BASE)
    for cat, sub in movs[movs["categoria"].astype(str) != ""].groupby("categoria"):
        if sub["tipo"].nunique() == 1:
            perfil[cat] = Counter(zip(sub["tipo"], sub["clase"])).most_common(1)[0][0]
    for r in reglas:
        perfil[r["categoria"]] = _coherente(r["tipo"], r["clase"])
    return perfil


def _periodo_de(estado: parser_bg.Estado, fechas) -> pd.Period:
    if estado.periodo:
        return pd.Period(f"{estado.periodo[0]}-{estado.periodo[1]:02d}", "M")
    return Counter(pd.Period(f, "M") for f in fechas).most_common(1)[0][0]


def _pantalla_exito(ok: dict, nombre_mes) -> None:
    with st.container(border=True):
        st.success(
            f"Listo: se importaron **{ok['n']}** movimientos de **{MESES_LARGOS[ok['mes'].month - 1]} {ok['mes'].year}**"
            + (f" y se guardaron **{ok['reglas']}** regla(s) nueva(s)." if ok["reglas"] else ".")
        )
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Gastos", ok["gastos"])
        c2.metric("Ingresos", ok["ingresos"])
        c3.metric("Ahorros utilizados", ok["ahorros"])
        c4.metric("Transferencias (no cuentan)", ok["transferencias"])
        b1, b2, _ = st.columns([2, 2, 3])
        if b1.button(f"📊 Ver resumen de {nombre_mes(ok['mes'])}", type="primary"):
            st.session_state["ir_a_mes"] = ok["mes"]
            st.session_state["abrir_resumen"] = True
            del st.session_state["imp_ok"]
            st.rerun()
        if b2.button("Importar otro estado"):
            del st.session_state["imp_ok"]
            st.rerun()


def pestana_importar(movs: pd.DataFrame, categorias_base: list[str], dinero, nombre_mes) -> None:
    st.subheader("Importar estado de cuenta")
    if "imp_ok" in st.session_state:
        _pantalla_exito(st.session_state["imp_ok"], nombre_mes)
        return

    n = st.session_state.get("imp_n", 0)  # cambiar la clave del uploader lo vacía
    archivo = st.file_uploader("Estado de cuenta de Banco General (PDF)", type="pdf", key=f"imp_pdf_{n}")
    if archivo is None:
        st.caption(
            "Sube el PDF y revisa cada movimiento antes de guardarlo. "
            "Las categorías que elijas se recuerdan para los próximos estados."
        )
        return

    estado = _leer(archivo.getvalue())
    for e in estado.errores:
        st.error(e)
    if estado.errores:
        st.stop()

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
            "descripcion": cl.limpiar(m.descripcion), "monto_banco": m.monto, "fuera": m.fuera_periodo,
        })

    reglas = sheets.leer_reglas()
    perfil = _perfil_categorias(movs, reglas)
    base = pd.DataFrame(filas)
    clasif0 = [cl.clasificar(r.original, r.monto_banco, estado.titular, reglas) for r in base.itertuples()]
    resueltos = sum(c.origen != "sin clasificar" for c in clasif0)

    # --- Resumen ---
    with st.container(border=True):
        st.markdown(f"**{estado.banco}** · cuenta {estado.cuenta} · {estado.titular}")
        c1, c2, c3, c4 = st.columns(4)
        if estado.periodo:
            c1.metric("Periodo", f"{MESES_LARGOS[estado.periodo[1] - 1].capitalize()} {estado.periodo[0]}")
        c2.metric("Movimientos nuevos", len(filas),
                  delta=f"{repetidos} ya importados" if repetidos else None, delta_color="off")
        c3.metric("Saldos", "✅ Cuadran",
                  help=f"Saldo inicial ${estado.saldo_inicial:,.2f} → final ${estado.saldo_final:,.2f}"
                  if estado.saldo_inicial is not None and estado.saldo_final is not None else None)
        c4.metric("Resueltos solos", f"{resueltos} de {len(filas)}" if filas else "—",
                  help="Los clasifican tus reglas aprendidas y las reglas integradas del banco.")
    for a in estado.avisos:
        st.caption(f"ℹ️ {a} Vienen desmarcados en la revisión.")
    if not filas:
        st.info("Todos los movimientos de este PDF ya estaban importados.")
        return

    categorias = sorted(
        set(categorias_base) | set(CATEGORIAS_SUGERIDAS) | {r["categoria"] for r in reglas}
        | set(movs["categoria"].astype(str)) - {""}
    )
    with st.expander("➕ Crear categorías nuevas"):
        extra = st.text_input(
            "Separadas por coma", key=f"imp_extra_{archivo.file_id}",
            help="Aparecen en las listas de abajo. La IA también puede proponer categorías nuevas.",
        )
    categorias = sorted(set(categorias) | {c.strip() for c in extra.split(",") if c.strip()})

    # --- Paso 1: comercios sin regla, agrupados ---
    sin_regla = base.assign(
        patron=[cl.normalizar(o) for o in base["original"]],
        tipo=[c.tipo for c in clasif0],
        pendiente=[c.origen == "sin clasificar" for c in clasif0],
    ).query("pendiente")
    nuevas: list[dict] = []
    if not sin_regla.empty:
        st.markdown("#### 1. Clasifica los comercios nuevos (una sola vez)")
        grupos = (
            sin_regla.groupby("patron", as_index=False)
            .agg(veces=("clave", "size"), total=("monto_banco", "sum"), tipo=("tipo", "first"))
        )
        grupos["clase"] = grupos["tipo"].map(lambda t: "Variable" if t == "Gasto" else "—")
        grupos["categoria"] = None
        grupos["ia"] = ""

        # --- Sugerencias opcionales de la IA ---
        clave_ia = f"imp_ia_{archivo.file_id}_{len(reglas)}"
        lista = llm.enviables(grupos[["patron", "veces", "total"]].to_dict("records"), estado.titular)
        if llm.disponible():
            def pedir_ia() -> None:
                try:
                    with st.spinner("Consultando a Claude…"):
                        st.session_state[clave_ia] = llm.sugerir(lista, estado.titular, categorias, reglas)
                    st.rerun()
                except llm.ErrorIA as e:
                    st.error(str(e))

            b1, b2 = st.columns([2, 3], vertical_alignment="center")
            if b1.button(f"✨ Sugerir {len(lista)} categorías con IA", type="primary",
                         disabled=not lista, key=f"btn_{clave_ia}"):
                pedir_ia()
            auto = b2.checkbox("Sugerir automáticamente al subir", key="imp_auto_ia")
            intentos = st.session_state.setdefault("imp_ia_intentos", set())
            if auto and lista and clave_ia not in st.session_state and clave_ia not in intentos:
                intentos.add(clave_ia)  # un solo intento automático por archivo, aunque falle
                pedir_ia()
            with st.expander("Ver qué se enviará a Anthropic"):
                st.caption(
                    "Solo estas descripciones **enmascaradas** (sin números de cuenta ni tarjeta, sin tu "
                    "nombre y sin nombres de terceros), junto con tus reglas confirmadas como ejemplos. "
                    "Las sugerencias llegan rellenadas: revísalas, nada se guarda hasta que importes."
                )
                st.dataframe(
                    pd.DataFrame(llm.preparar(lista, estado.titular)).drop(columns="id"),
                    hide_index=True, width="stretch", height=200,
                )
        else:
            st.caption(
                "✨ Sugerencias con IA desactivadas (opcional): añade `anthropic_api_key` a "
                "`.streamlit/secrets.toml` para activarlas."
            )
        sugeridas: dict = st.session_state.get(clave_ia, {})
        for i, patron in grupos["patron"].items():
            if patron in sugeridas:
                sg = sugeridas[patron]
                grupos.loc[i, ["tipo", "clase", "categoria", "ia"]] = [sg["tipo"], sg["clase"], sg["categoria"], "✨"]
        categorias = sorted(set(categorias) | {sg["categoria"] for sg in sugeridas.values()})
        # Pendientes primero (los ya sugeridos al final), y dentro de cada grupo los más frecuentes.
        grupos = grupos.assign(_hecho=grupos["categoria"].notna()).sort_values(
            ["_hecho", "veces", "total"], ascending=[True, False, True]
        )

        avanzado = st.toggle(
            "Opciones avanzadas (tipo, clase y patrón)", key="imp_avanzado",
            help="Por defecto, tipo y clase se deducen de la categoría. Aquí puedes cambiarlos y "
                 "acortar el patrón para que una regla cubra variantes "
                 "(p. ej. `ACH XPRESS A LUIS ORTEGA`).",
        )
        progreso = st.empty()
        editado = st.data_editor(
            grupos[["ia", "patron", "veces", "total", "tipo", "clase", "categoria"]],
            key=f"imp_grupos_{archivo.file_id}_{len(reglas)}_{len(sugeridas)}",
            hide_index=True, width="stretch",
            column_order=None if avanzado else ["ia", "patron", "veces", "total", "categoria"],
            disabled=["ia", "veces", "total"] if avanzado else ["ia", "patron", "veces", "total", "tipo", "clase"],
            column_config={
                "ia": st.column_config.TextColumn("IA", width="small"),
                "patron": st.column_config.TextColumn("Comercio", required=True),
                "veces": st.column_config.NumberColumn("Veces"),
                "total": st.column_config.NumberColumn("Total", format="dollar"),
                "tipo": st.column_config.SelectboxColumn("Tipo", options=cl.TIPOS, required=True),
                "clase": st.column_config.SelectboxColumn("Clase", options=cl.CLASES, required=True),
                "categoria": st.column_config.SelectboxColumn("Categoría", options=categorias),
            },
        )
        for idx, r in editado.iterrows():
            patron = str(r["patron"] or "").strip().upper()
            if r["categoria"] and len(patron) >= 3:
                if avanzado:
                    tipo, clase = _coherente(r["tipo"], r["clase"])
                else:
                    tipo, clase = perfil.get(r["categoria"]) or _coherente(grupos.at[idx, "tipo"], grupos.at[idx, "clase"])
                nuevas.append({"patron": patron, "tipo": tipo, "clase": clase, "categoria": r["categoria"]})
        hechos = int(editado["categoria"].fillna("").astype(bool).sum())
        progreso.progress(
            hechos / len(editado), text=f"{hechos} de {len(editado)} clasificados"
            + ("" if hechos == len(editado) else " · los demás quedan para la revisión manual"),
        )

    # --- Paso 2: revisión fila por fila ---
    todas = reglas + nuevas
    clasif = [cl.clasificar(r.original, r.monto_banco, estado.titular, todas) for r in base.itertuples()]
    revision = pd.DataFrame({
        "Importar": [bool(c.categoria) and not f for c, f in zip(clasif, base["fuera"])],
        "Fecha": base["fecha"],
        "Descripción": [("📅 " if f else "") + d for d, f in zip(base["descripcion"], base["fuera"])],
        "Monto": base["monto_banco"],
        "Tipo": [c.tipo for c in clasif],
        "Clase": [c.clase for c in clasif],
        "Categoría": [c.categoria or None for c in clasif],
        "Origen": [c.origen for c in clasif],
    })
    st.markdown("#### 2. Revisa y marca lo que quieres guardar")
    st.caption(
        "Tipo **Ahorro utilizado** = dinero que entra desde tus otras cuentas para cubrir gastos "
        "(no es ingreso). Tipo **Transferencia** = salida hacia tus otras cuentas («Envío a otra cuenta») o pago de tu tarjeta: se guarda pero "
        "no cuenta como ingreso ni gasto. Un abono de comercio (reembolso) se guarda como gasto negativo. "
        "📅 = movimiento de otro mes."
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
    guardados = [cl.monto_guardado(r.Tipo, r.Monto) for r in elegidos.itertuples()]
    gasto = sum(m for m, t in zip(guardados, elegidos["Tipo"]) if t == "Gasto")
    ingreso = sum(m for m, t in zip(guardados, elegidos["Tipo"]) if t == "Ingreso")
    ahorro_usado = sum(m for m, t in zip(guardados, elegidos["Tipo"]) if t == "Ahorro utilizado")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Seleccionados", f"{len(elegidos)} de {len(ed)}")
    c2.metric("Gastos", dinero(gasto))
    c3.metric("Ingresos", dinero(ingreso))
    c4.metric("Ahorros utilizados", dinero(ahorro_usado))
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
        por_tipo = Counter(m["tipo"] for m in a_guardar)
        st.session_state["imp_ok"] = {
            "n": len(a_guardar), "reglas": len(nuevas),
            "mes": _periodo_de(estado, [m["fecha"] for m in a_guardar]),
            "gastos": dinero(sum(m["monto"] for m in a_guardar if m["tipo"] == "Gasto")),
            "ingresos": dinero(sum(m["monto"] for m in a_guardar if m["tipo"] == "Ingreso")),
            "ahorros": dinero(sum(m["monto"] for m in a_guardar if m["tipo"] == "Ahorro utilizado")),
            "transferencias": por_tipo["Transferencia"],
        }
        st.session_state["imp_n"] = n + 1
        st.rerun()

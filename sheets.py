"""Capa de datos: Google Sheets como base de datos.

La hoja de cálculo tiene tres pestañas (se crean solas si no existen):
  - Movimientos: id | fecha | tipo | clase | categoria | descripcion | monto | clave
  - Reglas: patron | tipo | clase | categoria  (aprendidas al importar estados de cuenta)
  - Presupuesto: categoria | monto | desde
    Cada fila dice "a partir del mes `desde` (AAAA-MM), esta categoría tiene este
    presupuesto". `desde` vacío = desde siempre. El presupuesto de un mes es, para
    cada categoría, la fila más reciente con desde <= ese mes. Monto 0 = sin presupuesto.
"""

from __future__ import annotations

import uuid
from datetime import date

import gspread
import pandas as pd
import streamlit as st

MOVIMIENTOS = "Movimientos"
PRESUPUESTO = "Presupuesto"
REGLAS = "Reglas"
# "clave" y "desde" se añadieron después: van al final.
# "clave" identifica movimientos importados de un estado de cuenta (evita duplicados).
COLS_MOV = ["id", "fecha", "tipo", "clase", "categoria", "descripcion", "monto", "clave"]
COLS_PRES = ["categoria", "monto", "desde"]
COLS_REGLAS = ["patron", "tipo", "clase", "categoria"]


CAMPOS_CUENTA = ["project_id", "private_key_id", "private_key", "client_email", "client_id"]


def campos_faltantes() -> list[str]:
    """Campos de secrets.toml vacíos o con el valor de ejemplo."""
    try:
        cuenta = st.secrets.get("gcp_service_account", {})
        hoja = st.secrets.get("spreadsheet_id", "")
    except Exception:  # no existe .streamlit/secrets.toml
        return ["spreadsheet_id"] + CAMPOS_CUENTA
    faltan = [] if hoja and "PEGA_AQUI" not in hoja else ["spreadsheet_id"]
    for campo in CAMPOS_CUENTA:
        valor = str(cuenta.get(campo, "")).strip()
        if not valor or "..." in valor:
            faltan.append(campo)
    return faltan


def credenciales_configuradas() -> bool:
    return not campos_faltantes()


@st.cache_resource
def _libro() -> gspread.Spreadsheet:
    cliente = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
    libro = cliente.open_by_key(st.secrets["spreadsheet_id"])
    _asegurar_pestana(libro, MOVIMIENTOS, COLS_MOV)
    _asegurar_pestana(libro, PRESUPUESTO, COLS_PRES)
    _asegurar_pestana(libro, REGLAS, COLS_REGLAS)
    return libro


def _asegurar_pestana(libro: gspread.Spreadsheet, nombre: str, columnas: list[str]) -> None:
    try:
        hoja = libro.worksheet(nombre)
    except gspread.WorksheetNotFound:
        hoja = libro.add_worksheet(title=nombre, rows=1000, cols=len(columnas))
    if hoja.col_count < len(columnas):  # pestaña creada antes de añadir columnas nuevas
        hoja.add_cols(len(columnas) - hoja.col_count)
    if hoja.row_values(1) != columnas:
        hoja.update([columnas], "A1")


def _hoja(nombre: str) -> gspread.Worksheet:
    return _libro().worksheet(nombre)


# ---------- Lectura (con caché de 60 s; se limpia al escribir) ----------

@st.cache_data(ttl=60)
def leer_movimientos() -> pd.DataFrame:
    filas = _hoja(MOVIMIENTOS).get_all_records(expected_headers=COLS_MOV)
    df = pd.DataFrame(filas, columns=COLS_MOV)
    df["id"] = df["id"].astype(str)
    df["clave"] = df["clave"].astype(str)
    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    df["monto"] = pd.to_numeric(df["monto"], errors="coerce").fillna(0.0)
    return df.dropna(subset=["fecha"])


@st.cache_data(ttl=60)
def leer_presupuesto() -> pd.DataFrame:
    filas = _hoja(PRESUPUESTO).get_all_records(expected_headers=COLS_PRES)
    df = pd.DataFrame(filas, columns=COLS_PRES)
    df["categoria"] = df["categoria"].astype(str).str.strip()
    df["monto"] = pd.to_numeric(df["monto"], errors="coerce").fillna(0.0)
    df["desde"] = df["desde"].fillna("").astype(str).str.strip()
    return df[df["categoria"] != ""]


@st.cache_data(ttl=60)
def leer_reglas() -> list[dict]:
    """Reglas de clasificación aprendidas: [{patron, tipo, clase, categoria}]."""
    filas = _hoja(REGLAS).get_all_records(expected_headers=COLS_REGLAS)
    reglas = [{c: str(f[c]).strip() for c in COLS_REGLAS} for f in filas]
    return [r for r in reglas if r["patron"] and r["categoria"]]


def presupuesto_del_mes(historial: pd.DataFrame, mes: pd.Period) -> pd.DataFrame:
    """Presupuesto vigente en `mes`: [categoria, monto], solo montos > 0."""
    clave = str(mes)  # "AAAA-MM"; "" (desde siempre) ordena antes que cualquier mes
    vigentes = historial[historial["desde"] <= clave].sort_values("desde")
    ultimo = vigentes.groupby("categoria", as_index=False).last()
    return ultimo.loc[ultimo["monto"] > 0, ["categoria", "monto"]].reset_index(drop=True)


def _invalidar() -> None:
    leer_movimientos.clear()
    leer_presupuesto.clear()
    leer_reglas.clear()


# ---------- Escritura ----------

def guardar_reglas(nuevas: list[dict]) -> None:
    """Añade reglas (patron, tipo, clase, categoria); un patrón repetido reemplaza al anterior."""
    por_patron = {r["patron"].upper(): r for r in leer_reglas()}
    for r in nuevas:
        por_patron[r["patron"].strip().upper()] = {
            "patron": r["patron"].strip().upper(), "tipo": r["tipo"],
            "clase": r["clase"], "categoria": r["categoria"],
        }
    filas = [[r[c] for c in COLS_REGLAS] for r in sorted(por_patron.values(), key=lambda r: r["patron"])]
    hoja = _hoja(REGLAS)
    hoja.batch_clear(["A2:D"])
    if filas:
        hoja.update(filas, "A2", value_input_option="RAW")
    _invalidar()


def agregar_movimientos(movs: list[dict]) -> None:
    """movs: dicts con fecha (date), tipo, clase, categoria, descripcion, monto (y clave, opcional)."""
    filas = [
        [
            uuid.uuid4().hex[:12],
            m["fecha"].isoformat() if isinstance(m["fecha"], date) else str(m["fecha"]),
            m["tipo"],
            m["clase"],
            m["categoria"],
            m["descripcion"],
            float(m["monto"]),
            m.get("clave", ""),
        ]
        for m in movs
    ]
    if filas:
        _hoja(MOVIMIENTOS).append_rows(filas, value_input_option="RAW")
        _invalidar()


def actualizar_movimientos(cambios: list[dict]) -> int:
    """Cambia tipo, clase y categoría de movimientos existentes (por `id`).

    No toca fecha, descripción ni monto. Devuelve cuántos se actualizaron.
    """
    assert COLS_MOV[2:5] == ["tipo", "clase", "categoria"]  # columnas contiguas C:E
    hoja = _hoja(MOVIMIENTOS)
    fila_de = {v: i for i, v in enumerate(hoja.col_values(1), start=1)}
    datos = []
    for c in cambios:
        fila = fila_de.get(str(c["id"]))
        if fila:
            datos.append({"range": f"C{fila}:E{fila}", "values": [[c["tipo"], c["clase"], c["categoria"]]]})
    if datos:
        hoja.batch_update(datos, value_input_option="RAW")
    _invalidar()
    return len(datos)


def borrar_movimiento(mov_id: str) -> None:
    hoja = _hoja(MOVIMIENTOS)
    celda = hoja.find(mov_id, in_column=1)
    if celda is not None:
        hoja.delete_rows(celda.row)
    _invalidar()


def guardar_presupuesto(mes: pd.Period, editado: pd.DataFrame, solo_este_mes: bool = False) -> int:
    """Guarda el presupuesto editado para `mes` (aplica desde ese mes en adelante).

    Con `solo_este_mes`, el cambio rige únicamente en `mes`: se añade además una fila en el mes
    siguiente que restituye lo que ya valía allí (salvo que ese mes ya tenga su propio valor).

    Solo registra las categorías que cambian respecto al presupuesto vigente;
    las quitadas se guardan con monto 0. Los meses anteriores no se tocan.
    Devuelve cuántas categorías cambiaron.
    """
    leer_presupuesto.clear()
    historial = leer_presupuesto()
    vigente = presupuesto_del_mes(historial, mes)
    actual = dict(zip(vigente["categoria"], vigente["monto"]))

    editado = editado.dropna(subset=["categoria"]).copy()
    editado["categoria"] = editado["categoria"].astype(str).str.strip()
    editado = editado[editado["categoria"] != ""]
    nuevo = {c: float(m or 0) for c, m in zip(editado["categoria"], pd.to_numeric(editado["monto"], errors="coerce").fillna(0))}

    cambios = {c: m for c, m in nuevo.items() if round(actual.get(c, 0.0), 2) != round(m, 2)}
    cambios |= {c: 0.0 for c in actual if c not in nuevo}
    if not cambios:
        return 0

    clave = str(mes)
    # Si ya había un cambio para esa categoría en este mismo mes, se reemplaza.
    resto = historial[~((historial["desde"] == clave) & historial["categoria"].isin(cambios))]
    filas = [[c, float(m), d] for c, m, d in zip(resto["categoria"], resto["monto"], resto["desde"])]
    filas += [[c, m, clave] for c, m in cambios.items()]
    if solo_este_mes:
        siguiente = str(mes + 1)
        sig = presupuesto_del_mes(historial, mes + 1)  # lo que valdría el mes siguiente sin este cambio
        sig = dict(zip(sig["categoria"], sig["monto"]))
        ya_definidas = set(historial.loc[historial["desde"] == siguiente, "categoria"])
        filas += [
            [c, float(sig.get(c, 0.0)), siguiente]
            for c, m in cambios.items()
            if c not in ya_definidas and round(sig.get(c, 0.0), 2) != round(m, 2)
        ]
    filas.sort(key=lambda f: (f[2], f[0]))

    hoja = _hoja(PRESUPUESTO)
    hoja.batch_clear(["A2:C"])
    hoja.update(filas, "A2", value_input_option="RAW")
    _invalidar()
    return len(cambios)

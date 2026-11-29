"""Capa de datos: Google Sheets como base de datos.

La hoja de cálculo tiene dos pestañas (se crean solas si no existen):
  - Movimientos: id | fecha | tipo | clase | categoria | descripcion | monto
  - Presupuesto: categoria | monto
"""

from __future__ import annotations

import uuid
from datetime import date

import gspread
import pandas as pd
import streamlit as st

MOVIMIENTOS = "Movimientos"
PRESUPUESTO = "Presupuesto"
COLS_MOV = ["id", "fecha", "tipo", "clase", "categoria", "descripcion", "monto"]
COLS_PRES = ["categoria", "monto"]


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
    return libro


def _asegurar_pestana(libro: gspread.Spreadsheet, nombre: str, columnas: list[str]) -> None:
    try:
        hoja = libro.worksheet(nombre)
    except gspread.WorksheetNotFound:
        hoja = libro.add_worksheet(title=nombre, rows=1000, cols=len(columnas))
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
    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    df["monto"] = pd.to_numeric(df["monto"], errors="coerce").fillna(0.0)
    return df.dropna(subset=["fecha"])


@st.cache_data(ttl=60)
def leer_presupuesto() -> pd.DataFrame:
    filas = _hoja(PRESUPUESTO).get_all_records(expected_headers=COLS_PRES)
    df = pd.DataFrame(filas, columns=COLS_PRES)
    df["monto"] = pd.to_numeric(df["monto"], errors="coerce").fillna(0.0)
    return df


def _invalidar() -> None:
    leer_movimientos.clear()
    leer_presupuesto.clear()


# ---------- Escritura ----------

def agregar_movimientos(movs: list[dict]) -> None:
    """movs: dicts con fecha (date), tipo, clase, categoria, descripcion, monto."""
    filas = [
        [
            uuid.uuid4().hex[:12],
            m["fecha"].isoformat() if isinstance(m["fecha"], date) else str(m["fecha"]),
            m["tipo"],
            m["clase"],
            m["categoria"],
            m["descripcion"],
            float(m["monto"]),
        ]
        for m in movs
    ]
    if filas:
        _hoja(MOVIMIENTOS).append_rows(filas, value_input_option="RAW")
        _invalidar()


def borrar_movimiento(mov_id: str) -> None:
    hoja = _hoja(MOVIMIENTOS)
    celda = hoja.find(mov_id, in_column=1)
    if celda is not None:
        hoja.delete_rows(celda.row)
    _invalidar()


def guardar_presupuesto(df: pd.DataFrame) -> None:
    """Reemplaza toda la pestaña Presupuesto con el contenido de df."""
    df = df.dropna(subset=["categoria"])
    df = df[df["categoria"].astype(str).str.strip() != ""]
    filas = [[str(c).strip(), float(m or 0)] for c, m in zip(df["categoria"], df["monto"])]
    hoja = _hoja(PRESUPUESTO)
    hoja.batch_clear(["A2:B"])
    if filas:
        hoja.update(filas, "A2", value_input_option="RAW")
    _invalidar()

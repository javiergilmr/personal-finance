"""Lector de estados de cuenta de Banco General (PDF de texto, cuenta de ahorros/corriente).

Formato esperado: encabezado con cuenta, titular, periodo y saldos, y una tabla
`Fecha | Descripción | Monto | Saldo total` donde el monto lleva signo. Las
descripciones largas ocupan dos líneas, una arriba y otra abajo de la fecha,
por eso se leen las palabras con su posición y no el texto corrido.

`leer_pdf` es la única función que toca el PDF; `parsear` es pura y se prueba
con palabras sintéticas (ver tests/).
"""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field
from datetime import date

MESES = {
    "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
    "jul": 7, "ago": 8, "sep": 9, "set": 9, "oct": 10, "nov": 11, "dic": 12,
}
MESES_LARGOS = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}

RE_FECHA = re.compile(r"^(\d{2})-([a-zA-Z]{3})-(\d{4})$")
RE_MONTO = re.compile(r"^(-?)\$([\d,]+\.\d{2})$")
RE_CUENTA = re.compile(r"\b\d{2}-\d{2}-\d{2}-\d+-\d\b")
RE_PERIODO = re.compile(r"Estado de cuenta\s+([A-Za-zÁÉÍÓÚáéíóú]+)\s+(\d{4})")
RE_TITULAR = re.compile(r"^Titular\w*\s+(.+)$")

# Tolerancia vertical (puntos PDF) para considerar que una palabra está en la
# misma línea de una fila, y distancia máxima de una línea de continuación.
MISMA_LINEA = 2.0
MAX_CONTINUACION = 8.0


@dataclass
class Movimiento:
    fecha: date
    descripcion: str
    monto: float  # con signo: negativo = salida
    saldo: float
    fuera_periodo: bool = False


@dataclass
class Estado:
    banco: str = "Banco General"
    cuenta: str = ""
    titular: str = ""
    periodo: tuple[int, int] | None = None  # (año, mes)
    saldo_inicial: float | None = None
    saldo_final: float | None = None
    movimientos: list[Movimiento] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)  # impiden importar
    avisos: list[str] = field(default_factory=list)


def _centavos(texto: str) -> int:
    m = RE_MONTO.match(texto)
    valor = int(m.group(2).replace(",", "").replace(".", ""))
    return -valor if m.group(1) else valor


def _parsear_fecha(texto: str) -> date | None:
    m = RE_FECHA.match(texto)
    if not m or m.group(2).lower() not in MESES:
        return None
    try:
        return date(int(m.group(3)), MESES[m.group(2).lower()], int(m.group(1)))
    except ValueError:
        return None


def _encabezado(texto: str, estado: Estado) -> None:
    lineas = [l.strip() for l in texto.splitlines()]
    for i, linea in enumerate(lineas):
        if not estado.cuenta and (m := RE_CUENTA.search(linea)):
            estado.cuenta = m.group(0)
        if not estado.titular and (m := RE_TITULAR.match(linea)):
            estado.titular = m.group(1).strip()
        if estado.periodo is None and (m := RE_PERIODO.search(linea)):
            mes = MESES_LARGOS.get(m.group(1).lower())
            if mes:
                estado.periodo = (int(m.group(2)), mes)
        if "Saldo inicial" in linea and "Saldo final" in linea and i + 1 < len(lineas):
            montos = [t for t in lineas[i + 1].split() if RE_MONTO.match(t)]
            if len(montos) == 2:
                estado.saldo_inicial = _centavos(montos[0]) / 100
                estado.saldo_final = _centavos(montos[1]) / 100


def _lineas(palabras: list[dict]) -> list[list[dict]]:
    """Agrupa palabras en líneas visuales (por su posición vertical)."""
    lineas: list[list[dict]] = []
    for p in sorted(palabras, key=lambda p: (p["top"], p["x0"])):
        if lineas and abs(lineas[-1][0]["top"] - p["top"]) <= MISMA_LINEA:
            lineas[-1].append(p)
        else:
            lineas.append([p])
    return lineas


def _filas_de_pagina(palabras: list[dict]) -> list[dict]:
    """Filas [fecha, descripcion, monto, saldo] de una página, o [] si no hay tabla."""
    cab_fecha = next((p for p in palabras if p["text"] == "Fecha"), None)
    if cab_fecha is None:
        return []
    cab = [p for p in palabras if abs(p["top"] - cab_fecha["top"]) <= MISMA_LINEA]
    if not any(p["text"] == "Monto" for p in cab):
        return []
    x_desc = min(p["x0"] for p in cab if p["text"].startswith("Descripci"))
    cuerpo = [p for p in palabras if p["top"] > cab_fecha["top"] + MISMA_LINEA]

    anclas = [p for p in cuerpo if p["x0"] < x_desc - 5 and _parsear_fecha(p["text"])]
    filas = []
    usadas: set[int] = set()
    for a in anclas:
        usadas.add(id(a))
        montos = sorted(
            (p for p in cuerpo
             if abs(p["top"] - a["top"]) <= MISMA_LINEA and RE_MONTO.match(p["text"])),
            key=lambda p: p["x0"],
        )
        for p in montos:
            usadas.add(id(p))
        filas.append({"ancla": a, "montos": [p["text"] for p in montos], "desc": []})

    if not filas:
        return []
    for p in cuerpo:
        if id(p) in usadas or p["x0"] < x_desc - 2:
            continue
        cercana = min(filas, key=lambda f: abs(f["ancla"]["top"] - p["top"]))
        if abs(cercana["ancla"]["top"] - p["top"]) <= MAX_CONTINUACION:
            cercana["desc"].append(p)

    for f in filas:
        texto = [" ".join(w["text"] for w in l) for l in _lineas(f["desc"])]
        f["descripcion"] = " ".join(texto).strip()
    return filas


def parsear(paginas: list[dict]) -> Estado:
    """`paginas`: lista de {"texto": str, "palabras": [{text,x0,x1,top}]} por página."""
    estado = Estado()
    if paginas:
        _encabezado(paginas[0]["texto"], estado)

    filas = []
    for pag in paginas:
        filas += _filas_de_pagina(pag["palabras"])
    if not filas:
        estado.errores.append("No se encontraron movimientos. ¿Es un estado de cuenta de Banco General?")
        return estado

    previo = None if estado.saldo_inicial is None else round(estado.saldo_inicial * 100)
    for f in filas:
        fecha = _parsear_fecha(f["ancla"]["text"])
        if len(f["montos"]) != 2 or not f["descripcion"]:
            estado.errores.append(
                f"No pude leer la fila del {fecha:%d/%m/%Y}: «{f['descripcion'] or 'sin descripción'}»."
            )
            continue
        monto, saldo = _centavos(f["montos"][0]), _centavos(f["montos"][1])
        if previo is not None and previo + monto != saldo:
            estado.errores.append(
                f"El saldo no cuadra en «{f['descripcion']}» ({fecha:%d/%m/%Y}): "
                f"esperaba ${(previo + monto) / 100:,.2f} y el PDF dice ${saldo / 100:,.2f}."
            )
        previo = saldo
        estado.movimientos.append(Movimiento(
            fecha=fecha, descripcion=f["descripcion"], monto=monto / 100, saldo=saldo / 100,
        ))

    _validar_periodo(estado)
    return estado


def _validar_periodo(estado: Estado) -> None:
    if estado.periodo is None:
        estado.avisos.append("No pude leer el periodo del estado de cuenta; no se validó el saldo final.")
        return
    anio, mes = estado.periodo
    dentro = [m for m in estado.movimientos if (m.fecha.year, m.fecha.month) == (anio, mes)]
    for m in estado.movimientos:
        m.fuera_periodo = (m.fecha.year, m.fecha.month) != (anio, mes)
    fuera = len(estado.movimientos) - len(dentro)
    if fuera:
        estado.avisos.append(
            f"{fuera} movimiento(s) son de otro mes distinto al periodo del estado de cuenta."
        )
    if estado.saldo_final is not None and dentro:
        if round(dentro[-1].saldo * 100) != round(estado.saldo_final * 100):
            estado.errores.append(
                f"El saldo tras el último movimiento del periodo (${dentro[-1].saldo:,.2f}) "
                f"no coincide con el saldo final del encabezado (${estado.saldo_final:,.2f})."
            )


def leer_pdf(contenido: bytes) -> Estado:
    """Lee un PDF (bytes) de Banco General y devuelve el estado ya validado."""
    import pdfplumber  # import perezoso: solo hace falta al importar

    paginas = []
    try:
        with pdfplumber.open(io.BytesIO(contenido)) as pdf:
            for pag in pdf.pages:
                paginas.append({
                    "texto": pag.extract_text() or "",
                    "palabras": pag.extract_words(),
                })
    except Exception as e:  # PDF corrupto, protegido, etc.
        estado = Estado()
        estado.errores.append(f"No se pudo abrir el PDF: {e}")
        return estado
    return parsear(paginas)


def clave_movimiento(estado: Estado, m: Movimiento) -> str:
    """Identificador estable para no importar dos veces el mismo movimiento.

    Incluye el saldo corrido: así dos cargos iguales el mismo día siguen siendo distintos.
    """
    base = f"{estado.banco}|{estado.cuenta}|{m.fecha.isoformat()}|{m.descripcion}|{round(m.monto * 100)}|{round(m.saldo * 100)}"
    return "bg_" + hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]

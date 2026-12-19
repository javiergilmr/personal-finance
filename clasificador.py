"""Clasificación de movimientos importados: reglas del usuario + reglas integradas.

Orden de prioridad:
  1. Reglas del usuario (pestaña `Reglas`): `patron` contenido en la descripción
     normalizada; gana el patrón más largo (el más específico).
  2. Reglas integradas: casos estructurales de Banco General (transferencias
     entre tus cuentas, pago de tu tarjeta, intereses, comisiones...).
  3. Sin clasificar: se propone tipo según el signo y la categoría queda vacía
     para que la elijas en la pantalla de revisión.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

TIPOS = ["Gasto", "Ingreso", "Ahorro utilizado", "Transferencia"]
CATEGORIA_AHORRO = "Ahorros utilizados"  # entra desde tus otras cuentas
CATEGORIA_ENVIO = "Envío a otra cuenta"  # sale hacia tus otras cuentas
CLASES = ["Variable", "Fijo", "—"]

# Sufijo con la tarjeta enmascarada que Banco General añade a las compras:
# "UBER RIDES-4111-22XX-XXXX-5678".
RE_TARJETA = re.compile(r"-\d{4}-\d{2}[X\d]{2}-[X\d]{4}-\d{4}\s*$", re.I)
RE_MARCA = re.compile(r"\s+-I-*$")  # "SMARTFIT -I--4111-..." deja un "-I" suelto


@dataclass(frozen=True)
class Clasificacion:
    tipo: str
    clase: str
    categoria: str
    origen: str  # "regla" | "integrada" | "sin clasificar"


def coherente(tipo: str | None, clase: str | None) -> tuple[str, str]:
    """Combina tipo y clase válidos: solo el Gasto es Fijo/Variable; lo demás va con «—»."""
    tipo = tipo if tipo in TIPOS else "Gasto"
    if tipo == "Gasto":
        return tipo, clase if clase in ("Fijo", "Variable") else "Variable"
    return tipo, "—"


def es_compra_con_tarjeta(descripcion: str) -> bool:
    return bool(RE_TARJETA.search(descripcion))


def limpiar(descripcion: str) -> str:
    """Descripción sin el sufijo de tarjeta y con espacios normalizados (conserva mayúsculas)."""
    s = RE_TARJETA.sub("", descripcion.strip())
    s = RE_MARCA.sub("", s)
    return re.sub(r"\s+", " ", s).strip(" -")


def normalizar(descripcion: str) -> str:
    """Forma canónica para comparar: limpia y en mayúsculas."""
    return limpiar(descripcion).upper()


def _por_defecto(monto: float, descripcion: str) -> Clasificacion:
    if monto < 0:
        return Clasificacion("Gasto", "Variable", "", "sin clasificar")
    if es_compra_con_tarjeta(descripcion):  # abono de un comercio: reembolso, resta del gasto
        return Clasificacion("Gasto", "Variable", "", "sin clasificar")
    return Clasificacion("Ingreso", "—", "", "sin clasificar")


def _integrada(norm: str, monto: float, titular: str) -> Clasificacion | None:
    nombre = re.sub(r"\s+", " ", titular.upper()).strip()
    partes = nombre.split()
    es_mio = bool(nombre) and nombre in norm

    if es_mio and ("ENTRE CUENTAS" in norm or "YAPPY" in norm):
        if monto > 0:  # dinero que entra a esta cuenta desde tus otras cuentas: ahorro usado
            return Clasificacion("Ahorro utilizado", "—", CATEGORIA_AHORRO, "integrada")
        return Clasificacion("Transferencia", "—", CATEGORIA_ENVIO, "integrada")
    # "BANCA MOVIL PAGO VISA 4000-... ANA PEREZ": pago de tu propia tarjeta (nombre abreviado)
    if "PAGO VISA" in norm and partes and partes[0] in norm and any(p in norm for p in partes[1:]):
        return Clasificacion("Transferencia", "—", "Pago de tarjeta", "integrada")
    if es_mio and norm.startswith("ACH XPRESS") and monto > 0:
        return Clasificacion("Ingreso", "—", "Salario", "integrada")
    if norm.startswith("INTERES CUENTA") and monto > 0:
        return Clasificacion("Ingreso", "—", "Inversiones", "integrada")
    if norm.startswith("COMISION POR"):
        return Clasificacion("Gasto", "Variable", "Comisiones bancarias", "integrada")
    if any(norm.startswith(p) for p in (
        "ITBMS CARGO", "COBRO DE MEMBRESIA", "IMPUESTO SEGURO", "SEGURO DE FRAUDE",
    )):
        return Clasificacion("Gasto", "Fijo", "Comisiones bancarias", "integrada")
    return None


def clasificar(descripcion: str, monto: float, titular: str, reglas: list[dict]) -> Clasificacion:
    """`reglas`: dicts con patron, tipo, clase, categoria (las del usuario)."""
    norm = normalizar(descripcion)
    candidatas = [r for r in reglas if r["patron"].strip() and r["patron"].strip().upper() in norm]
    if candidatas:
        r = max(candidatas, key=lambda r: len(r["patron"].strip()))
        return Clasificacion(r["tipo"], r["clase"], r["categoria"], "regla")
    return _integrada(norm, monto, titular) or _por_defecto(monto, descripcion)


def monto_guardado(tipo: str, monto_banco: float) -> float:
    """Monto positivo para la hoja. Un reembolso queda negativo y resta del gasto."""
    if tipo == "Gasto":
        return round(-monto_banco, 2)
    if tipo in ("Ingreso", "Ahorro utilizado"):
        return round(monto_banco, 2)
    return round(abs(monto_banco), 2)


def reclasificar_guardado(tipo: str, categoria: str, descripcion: str) -> tuple[str, str, str] | None:
    """Para movimientos ya guardados como «Transferencia entre cuentas» (sin dirección en la hoja):
    la descripción del banco dice «TRANSFERENCIA DE …» (entra) o «TRANSFERENCIA A …» (sale).
    Devuelve (tipo, clase, categoria) nuevos, o None si no aplica o no se puede saber."""
    if tipo != "Transferencia" or categoria != "Transferencia entre cuentas":
        return None
    norm = normalizar(descripcion)
    if "ENTRE CUENTAS" not in norm:
        return None
    if re.search(r"\bTRANSFERENCIA DE\b", norm):
        return "Ahorro utilizado", "—", CATEGORIA_AHORRO
    if re.search(r"\bTRANSFERENCIA A\b", norm):
        return "Transferencia", "—", CATEGORIA_ENVIO
    return None

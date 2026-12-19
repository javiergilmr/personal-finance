"""Sugerencias de categoría con Claude (opcional).

Solo se usa si hay una API key configurada (`anthropic_api_key` en secrets.toml o
la variable ANTHROPIC_API_KEY). Sin ella, la app funciona igual con reglas y a mano.

Privacidad: antes de enviar nada, las descripciones se enmascaran (`enmascarar`):
sin números de cuenta/tarjeta, sin tu nombre y sin nombres de terceros.
El «aprendizaje» no entrena el modelo: se le muestran tus reglas ya confirmadas
como ejemplos, y lo que apruebes se guarda como reglas nuevas.
"""

from __future__ import annotations

import json
import os
import re

import clasificador as cl

MODELO_POR_DEFECTO = "claude-opus-5-5"
LOTE = 60  # comercios por petición

# Palabras de concepto que se conservan al enmascarar un ACH a una persona
# («ACH XPRESS A <nombre> RENTA CUARTO»): ayudan a clasificar y no identifican a nadie.
CONCEPTOS = {
    "RENTA", "ALQUILER", "CUARTO", "CUOTA", "PRESTAMO", "ABONO", "PAGO", "COMIDA",
    "ALMUERZO", "CENA", "REGALO", "DEUDA", "MATRICULA", "MENSUALIDAD", "SERVICIO",
}

RE_NUMEROS = re.compile(r"\d{4}-\d{2}[X\d]{2}-[X\d]{4}-\d{4}|\d{6,}", re.I)
RE_YAPPY_PERSONA = re.compile(r"^(YAPPY (?:BG|CA) (?:A|DE))\s+(.+)$")
RE_ACH_PERSONA = re.compile(r"^((?:COMISION POR )?ACH XPRESS A)\s+(.+)$")


class ErrorIA(Exception):
    """Fallo esperable al pedir sugerencias; el mensaje es apto para mostrar."""


def _secreto(nombre: str) -> str:
    try:
        import streamlit as st

        return str(st.secrets.get(nombre, "") or "").strip()
    except Exception:  # sin secrets.toml
        return ""


def _api_key() -> str:
    return _secreto("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY", "").strip()


def disponible() -> bool:
    return bool(_api_key())


def modelo() -> str:
    return _secreto("anthropic_model") or MODELO_POR_DEFECTO


def enmascarar(descripcion: str, titular: str = "") -> str:
    """Quita datos personales de una descripción ya normalizada (mayúsculas)."""
    s = descripcion
    nombre = re.sub(r"\s+", " ", titular.upper()).strip()
    if nombre:
        s = s.replace(nombre, "[TITULAR]")
    s = RE_NUMEROS.sub("[NUM]", s)

    if m := RE_YAPPY_PERSONA.match(s):
        prefijo, resto = m.groups()
        if not resto.startswith("[TITULAR]"):
            persona, _, nota = resto.partition(" POR ")
            s = f"{prefijo} [PERSONA]" + (f" POR {nota}" if nota else "")
    elif m := RE_ACH_PERSONA.match(s):
        prefijo, resto = m.groups()
        conceptos = [t for t in resto.split() if t in CONCEPTOS]
        s = " ".join([prefijo, "[PERSONA]", *conceptos])
    return s


SISTEMA = """\
Clasificas movimientos de un estado de cuenta bancario de Panamá (USD) para una app de \
finanzas personales. Recibes comercios agrupados y devuelves, para cada uno, tipo, clase y categoría.

- tipo: "Gasto", "Ingreso", "Ahorro utilizado" (dinero que entra desde otras cuentas propias para \
cubrir gastos; solo si el texto lo indica claramente) o "Transferencia" (dinero entre cuentas propias o \
pago de tu tarjeta; no es ingreso ni gasto).
- clase: "Fijo" si se repite cada mes con monto parecido (renta, suscripciones, teléfono, gimnasio); \
"Variable" si cambia; "—" para Ingreso, Ahorro utilizado y Transferencia.
- categoria: usa preferentemente una de las categorías existentes. Crea una nueva solo si ninguna \
encaja: nombre corto, en español, en singular o plural como las demás.
- Los textos pueden traer marcadores de privacidad: [PERSONA] (nombre de una persona), \
[TITULAR] (el dueño de la cuenta) y [NUM] (número). Con solo el nombre de una persona no hay \
información suficiente: deja categoria vacía ("") en vez de adivinar.
- Los montos negativos del banco son salidas y los positivos, entradas. Un abono de un comercio \
es un reembolso: sigue siendo "Gasto".
- Si no estás seguro, deja categoria vacía. Una sugerencia equivocada cuesta más que una vacía."""

ESQUEMA = {
    "type": "object",
    "properties": {
        "resultados": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "tipo": {"type": "string", "enum": cl.TIPOS},
                    "clase": {"type": "string", "enum": cl.CLASES},
                    "categoria": {"type": "string"},
                },
                "required": ["id", "tipo", "clase", "categoria"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["resultados"],
    "additionalProperties": False,
}


RE_SOLO_PERSONA = re.compile(r"^(?:YAPPY (?:BG|CA) (?:A|DE)|(?:COMISION POR )?ACH XPRESS A) \[PERSONA\]$")


def enviables(grupos: list[dict], titular: str) -> list[dict]:
    """Grupos que vale la pena enviar: se omiten los que, ya enmascarados, solo dicen
    «transferencia a [PERSONA]» (no hay nada que la IA pueda saber; los clasificas tú)."""
    return [g for g in grupos if not RE_SOLO_PERSONA.match(enmascarar(g["patron"], titular))]


def preparar(grupos: list[dict], titular: str) -> list[dict]:
    """Lo que se enviará por cada grupo (también se muestra al usuario antes de enviar)."""
    return [
        {
            "id": i,
            "descripcion": enmascarar(g["patron"], titular),
            "veces": int(g["veces"]),
            "monto_total": round(float(g["total"]), 2),
        }
        for i, g in enumerate(grupos)
    ]


def _ejemplos(reglas: list[dict], titular: str, limite: int = 120) -> list[dict]:
    return [
        {"descripcion": enmascarar(r["patron"].upper(), titular), "tipo": r["tipo"],
         "clase": r["clase"], "categoria": r["categoria"]}
        for r in reglas[:limite]
    ]


def sugerir(
    grupos: list[dict],
    titular: str,
    categorias: list[str],
    reglas: list[dict],
    cliente=None,
) -> dict[str, dict]:
    """Devuelve {patron: {tipo, clase, categoria}} para los grupos que la IA supo clasificar.

    `grupos`: dicts con patron, veces, total. Los vacíos o dudosos se omiten.
    """
    import anthropic

    if cliente is None:
        key = _api_key()
        if not key:
            raise ErrorIA("No hay API key de Anthropic configurada.")
        cliente = anthropic.Anthropic(api_key=key)

    contexto = {
        "categorias_existentes": sorted(categorias),
        "ejemplos_confirmados_por_el_usuario": _ejemplos(reglas, titular),
    }
    sugerencias: dict[str, dict] = {}
    grupos = enviables(grupos, titular)
    if not grupos:
        return sugerencias
    try:
        for ini in range(0, len(grupos), LOTE):
            lote = grupos[ini:ini + LOTE]
            entrada = preparar(lote, titular)
            respuesta = cliente.messages.create(
                model=modelo(),
                max_tokens=8000,
                system=SISTEMA,
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": ESQUEMA}},
                messages=[{"role": "user", "content": (
                    "Contexto:\n" + json.dumps(contexto, ensure_ascii=False)
                    + "\n\nClasifica estos comercios:\n" + json.dumps(entrada, ensure_ascii=False)
                )}],
            )
            if respuesta.stop_reason == "refusal":
                raise ErrorIA("El modelo se negó a responder. Clasifica estos comercios a mano.")
            if respuesta.stop_reason == "max_tokens":
                raise ErrorIA("La respuesta se cortó. Inténtalo con menos movimientos.")
            texto = next((b.text for b in respuesta.content if b.type == "text"), "")
            try:
                resultados = json.loads(texto)["resultados"]
            except (ValueError, KeyError) as e:
                raise ErrorIA("La respuesta de la IA no tuvo el formato esperado.") from e
            for r in resultados:
                if not isinstance(r.get("id"), int) or not 0 <= r["id"] < len(lote):
                    continue
                categoria = str(r.get("categoria", "")).strip()
                if not categoria or len(categoria) > 40 or r.get("tipo") not in cl.TIPOS:
                    continue
                if r["tipo"] == "Gasto":
                    clase = r.get("clase") if r.get("clase") in ("Fijo", "Variable") else "Variable"
                else:
                    clase = "—"
                sugerencias[lote[r["id"]]["patron"]] = {
                    "tipo": r["tipo"], "clase": clase, "categoria": categoria,
                }
    except anthropic.AuthenticationError as e:
        raise ErrorIA("La API key de Anthropic no es válida.") from e
    except anthropic.RateLimitError as e:
        raise ErrorIA("Límite de uso de la API alcanzado. Inténtalo en unos minutos.") from e
    except anthropic.APIStatusError as e:
        raise ErrorIA(f"Error de la API de Anthropic ({e.status_code}): {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise ErrorIA("No se pudo conectar con la API de Anthropic. Revisa tu conexión.") from e
    return sugerencias

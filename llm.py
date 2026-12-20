"""Category suggestions with Claude (optional).

Only used when an API key is configured (`anthropic_api_key` in secrets.toml or the
ANTHROPIC_API_KEY environment variable). Without it the app works the same, with rules and by hand.

Privacy: before anything is sent, descriptions are masked (`mask`): no account/card numbers,
neither the account holder's name nor third-party names.
The "learning" does not train the model: your already confirmed rules are shown to it as
examples, and whatever you approve is saved as new rules.
"""

from __future__ import annotations

import json
import os
import re

import classifier as cl
import i18n
from i18n import msg

DEFAULT_MODEL = "claude-opus-5-5"
BATCH_SIZE = 60  # merchants per request

# Concept words kept when masking an ACH to a person
# ("ACH XPRESS A <name> RENTA CUARTO"): they help to classify and identify nobody.
# They are the Spanish words that appear in Banco General statements.
CONCEPTS = {
    "RENTA", "ALQUILER", "CUARTO", "CUOTA", "PRESTAMO", "ABONO", "PAGO", "COMIDA",
    "ALMUERZO", "CENA", "REGALO", "DEUDA", "MATRICULA", "MENSUALIDAD", "SERVICIO",
}

RE_NUMBERS = re.compile(r"\d{4}-\d{2}[X\d]{2}-[X\d]{4}-\d{4}|\d{6,}", re.I)
RE_YAPPY_PERSON = re.compile(r"^(YAPPY (?:BG|CA) (?:A|DE))\s+(.+)$")
RE_ACH_PERSON = re.compile(r"^((?:COMISION POR )?ACH XPRESS A)\s+(.+)$")


class AIError(Exception):
    """Expected failure when asking for suggestions; the message is fit to show."""


def _secret(name: str) -> str:
    try:
        import streamlit as st

        return str(st.secrets.get(name, "") or "").strip()
    except Exception:  # no secrets.toml
        return ""


def _api_key() -> str:
    return _secret("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY", "").strip()


def available() -> bool:
    return bool(_api_key())


def model() -> str:
    return _secret("anthropic_model") or DEFAULT_MODEL


def mask(description: str, holder: str = "") -> str:
    """Strip personal data from an already normalized (upper-case) description."""
    s = description
    name = re.sub(r"\s+", " ", holder.upper()).strip()
    if name:
        s = s.replace(name, "[TITULAR]")
    s = RE_NUMBERS.sub("[NUM]", s)

    if m := RE_YAPPY_PERSON.match(s):
        prefix, rest = m.groups()
        if not rest.startswith("[TITULAR]"):
            person, _, note = rest.partition(" POR ")
            s = f"{prefix} [PERSONA]" + (f" POR {note}" if note else "")
    elif m := RE_ACH_PERSON.match(s):
        prefix, rest = m.groups()
        concepts = [t for t in rest.split() if t in CONCEPTS]
        s = " ".join([prefix, "[PERSONA]", *concepts])
    return s


SYSTEM_PROMPT = """\
You classify the transactions of a Panamanian bank statement (USD) for a personal finance app. \
You receive grouped merchants and return, for each one, a type, a cost class and a category.

- type: "Expense", "Income", "Used savings" (money coming in from the user's other accounts to \
cover expenses; only if the text clearly says so) or "Transfer" (money between the user's own \
accounts or payment of their own card; it is neither income nor expense).
- cost_class: "Fixed" if it repeats every month with a similar amount (rent, subscriptions, \
phone, gym); "Variable" if it changes; "—" for Income, Used savings and Transfer.
- category: prefer one of the existing categories. Create a new one only if none fits: a short \
name, in the same language as the existing categories, singular or plural like the others.
- The texts may carry privacy markers: [PERSONA] (a person's name), [TITULAR] (the account \
owner) and [NUM] (a number). With only a person's name there is not enough information: leave \
category empty ("") instead of guessing.
- Negative bank amounts are money out and positive ones are money in. A credit from a merchant \
is a refund: it is still an "Expense".
- If you are not sure, leave category empty. A wrong suggestion costs more than an empty one."""

SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "type": {"type": "string", "enum": cl.TYPES},
                    "cost_class": {"type": "string", "enum": cl.CLASSES},
                    "category": {"type": "string"},
                },
                "required": ["id", "type", "cost_class", "category"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["results"],
    "additionalProperties": False,
}


RE_PERSON_ONLY = re.compile(r"^(?:YAPPY (?:BG|CA) (?:A|DE)|(?:COMISION POR )?ACH XPRESS A) \[PERSONA\]$")


def sendable(groups: list[dict], holder: str) -> list[dict]:
    """Groups worth sending: those that, once masked, only say "transfer to [PERSONA]" are
    left out (there is nothing the AI could know; you classify those yourself)."""
    return [g for g in groups if not RE_PERSON_ONLY.match(mask(g["pattern"], holder))]


def prepare(groups: list[dict], holder: str) -> list[dict]:
    """What will be sent for each group (also shown to the user before sending)."""
    return [
        {
            "id": i,
            "description": mask(g["pattern"], holder),
            "times": int(g["times"]),
            "total_amount": round(float(g["total"]), 2),
        }
        for i, g in enumerate(groups)
    ]


def _examples(rules: list[dict], holder: str, limit: int = 120) -> list[dict]:
    return [
        {"description": mask(r["pattern"].upper(), holder), "type": r["type"],
         "cost_class": r["cost_class"], "category": r["category"]}
        for r in rules[:limit]
    ]


def suggest(
    groups: list[dict],
    holder: str,
    categories: list[str],
    rules: list[dict],
    client=None,
) -> dict[str, dict]:
    """Return {pattern: {type, cost_class, category}} for the groups the AI could classify.

    `groups`: dicts with pattern, times, total. Empty or doubtful ones are left out.
    """
    import anthropic

    if client is None:
        key = _api_key()
        if not key:
            raise AIError(msg("No Anthropic API key is configured."))
        client = anthropic.Anthropic(api_key=key)

    context = {
        "existing_categories": sorted(categories),
        "language_for_new_category_names": i18n.language_name(),
        "examples_confirmed_by_the_user": _examples(rules, holder),
    }
    suggestions: dict[str, dict] = {}
    groups = sendable(groups, holder)
    if not groups:
        return suggestions
    try:
        for start in range(0, len(groups), BATCH_SIZE):
            batch = groups[start:start + BATCH_SIZE]
            payload = prepare(batch, holder)
            response = client.messages.create(
                model=model(),
                max_tokens=8000,
                system=SYSTEM_PROMPT,
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
                messages=[{"role": "user", "content": (
                    "Context:\n" + json.dumps(context, ensure_ascii=False)
                    + "\n\nClassify these merchants:\n" + json.dumps(payload, ensure_ascii=False)
                )}],
            )
            if response.stop_reason == "refusal":
                raise AIError(msg("The model refused to answer. Classify these merchants by hand."))
            if response.stop_reason == "max_tokens":
                raise AIError(msg("The response was cut off. Try with fewer transactions."))
            text = next((b.text for b in response.content if b.type == "text"), "")
            try:
                results = json.loads(text)["results"]
            except (ValueError, KeyError) as e:
                raise AIError(msg("The AI response did not have the expected format.")) from e
            for r in results:
                if not isinstance(r.get("id"), int) or not 0 <= r["id"] < len(batch):
                    continue
                category = str(r.get("category", "")).strip()
                if not category or len(category) > 40 or r.get("type") not in cl.TYPES:
                    continue
                if r["type"] == cl.EXPENSE:
                    cost_class = r.get("cost_class") if r.get("cost_class") in (cl.FIXED, cl.VARIABLE) else cl.VARIABLE
                else:
                    cost_class = cl.NO_CLASS
                suggestions[batch[r["id"]]["pattern"]] = {
                    "type": r["type"], "cost_class": cost_class, "category": category,
                }
    except anthropic.AuthenticationError as e:
        raise AIError(msg("The Anthropic API key is not valid.")) from e
    except anthropic.RateLimitError as e:
        raise AIError(msg("API usage limit reached. Try again in a few minutes.")) from e
    except anthropic.APIStatusError as e:
        raise AIError(msg("Anthropic API error ({status}): {message}", status=e.status_code, message=e.message)) from e
    except anthropic.APIConnectionError as e:
        raise AIError(msg("Could not connect to the Anthropic API. Check your connection.")) from e
    return suggestions

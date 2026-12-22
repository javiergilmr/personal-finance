"""Glass look of the app: palettes, the CSS that restyles Streamlit and the HTML cards.

Two themes, ``dark`` and ``light``, switchable from the sidebar. The cards (totals, budget bar,
categories) are plain HTML so they can have the rings, gradients and chips of the design; every
piece of user data that goes into them is escaped.
"""

from __future__ import annotations

from html import escape

from i18n import t

THEMES = ("dark", "light")

PALETTES = {
    "dark": dict(
        bg="#0a0e1f", blob1="#5b6cff", blob2="#19c3b1", blob3="#ff5fa2", blobop=".5",
        glass="rgba(255,255,255,.065)", glass2="rgba(255,255,255,.12)", border="rgba(255,255,255,.15)",
        shadow="0 12px 40px rgba(2,4,20,.45)", text="#eef1ff", muted="rgba(238,241,255,.68)",
        faint="rgba(238,241,255,.10)", grid="rgba(238,241,255,.12)", exp="#8a97ff", sav="#35d9b8",
        bad="#ff7088", ok="#35d9b8", onacc="#06122a", heroa="rgba(91,108,255,.38)",
        herob="rgba(25,195,177,.30)", popover="#161b34", scheme="dark",
    ),
    "light": dict(
        bg="#eaeefb", blob1="#8d9bff", blob2="#7be3d2", blob3="#ffa6cb", blobop=".7",
        glass="rgba(255,255,255,.58)", glass2="rgba(255,255,255,.85)", border="rgba(255,255,255,.95)",
        shadow="0 10px 34px rgba(60,72,140,.16)", text="#131936", muted="#4b5479",
        faint="rgba(19,25,54,.07)", grid="rgba(19,25,54,.12)", exp="#4a58ee", sav="#0c9a83",
        bad="#c8304a", ok="#0c8a75", onacc="#ffffff", heroa="rgba(110,125,255,.30)",
        herob="rgba(60,210,190,.26)", popover="#ffffff", scheme="light",
    ),
}


def palette(name: str) -> dict:
    return PALETTES.get(name, PALETTES["dark"])


def css(name: str, native: str | None = None) -> str:
    """CSS for the chosen theme. `native` is the theme Streamlit itself is using: when it differs,
    the canvas-drawn tables (which Streamlit colors by itself) are inverted to match."""
    p = palette(name)
    flip = (
        "[data-testid='stDataFrame'] canvas,[data-testid='stDataEditor'] canvas,"
        "[data-testid='stDataFrame'] iframe,[data-testid='stDataEditor'] iframe"
        "{filter:invert(1) hue-rotate(180deg)}"
        if native in THEMES and native != name else ""
    )
    return f"""
@import url('https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700;800&display=swap');
:root{{--pf-text:{p['text']};--pf-muted:{p['muted']};--pf-glass:{p['glass']};--pf-glass2:{p['glass2']};
--pf-border:{p['border']};--pf-shadow:{p['shadow']};--pf-faint:{p['faint']};--pf-exp:{p['exp']};--pf-sav:{p['sav']};
--pf-bad:{p['bad']};--pf-ok:{p['ok']};--pf-onacc:{p['onacc']};--pf-popover:{p['popover']};}}
html,body,.stApp,.stApp *:not([data-testid='stIconMaterial']):not([class*='material']){{font-family:'Manrope',system-ui,-apple-system,'Segoe UI',sans-serif;}}
.stApp{{background:{p['bg']};color:var(--pf-text);color-scheme:{p['scheme']};}}
.stApp::before{{content:"";position:fixed;inset:0;z-index:0;pointer-events:none;opacity:{p['blobop']};
background:radial-gradient(520px 520px at 6% -4%,{p['blob1']},transparent 70%),
radial-gradient(480px 480px at 100% 28%,{p['blob2']},transparent 70%),
radial-gradient(460px 460px at 38% 106%,{p['blob3']},transparent 70%);filter:blur(30px);}}
[data-testid='stAppViewContainer'],[data-testid='stMain']{{background:transparent;position:relative;z-index:1}}
[data-testid='stHeader']{{background:transparent}}
.stApp h1,.stApp h2,.stApp h3,.stApp h4,.stApp p,.stApp li,.stApp label,.stApp span,.stApp small,.stApp [data-testid='stMarkdownContainer'],
.stApp [data-testid='stCaptionContainer']{{color:var(--pf-text)}}
.stApp [data-testid='stCaptionContainer'],.stApp [data-testid='stCaptionContainer'] *{{color:var(--pf-muted)}}
h1{{letter-spacing:-.03em;font-weight:800!important}}
h2,h3,h4{{letter-spacing:-.015em;font-weight:700!important}}
[data-testid='stSidebar']{{background:var(--pf-glass);border-right:1px solid var(--pf-border);
-webkit-backdrop-filter:blur(26px) saturate(150%);backdrop-filter:blur(26px) saturate(150%)}}
[data-testid='stSidebar']>div{{background:transparent}}
/* tabs as pills */
[role='tablist']{{gap:6px!important;background:var(--pf-glass);border:1px solid var(--pf-border)!important;border-radius:99px;padding:5px;
width:fit-content;max-width:100%;box-shadow:var(--pf-shadow);-webkit-backdrop-filter:blur(22px);backdrop-filter:blur(22px);margin-bottom:10px}}
[role='tab']{{border-radius:99px!important;padding:8px 18px!important;height:auto!important;font-weight:600;border:0!important;background:transparent}}
[role='tab'] p,[role='tab'] *{{color:var(--pf-muted)!important}}
[role='tab'][aria-selected='true']{{background:var(--pf-glass2)!important;box-shadow:inset 0 0 0 1px var(--pf-border)}}
[role='tab'][aria-selected='true'] p,[role='tab'][aria-selected='true'] *{{color:var(--pf-text)!important}}
[role='tab']>div[data-rac]:not([data-testid]){{display:none!important}}
[role='tablist']+div,[data-baseweb='tab-border']{{border-color:transparent!important}}
/* buttons */
.stApp button[kind='secondary'],.stApp [data-testid='stBaseButton-secondary'],.stApp [data-testid='stBaseButton-secondaryFormSubmit']{{
background:var(--pf-glass2);color:var(--pf-text);border:1px solid var(--pf-border);border-radius:14px;font-weight:700}}
.stApp [data-testid='stBaseButton-primary'],.stApp [data-testid='stBaseButton-primaryFormSubmit']{{
background:linear-gradient(135deg,var(--pf-exp),var(--pf-sav));color:var(--pf-onacc);border:0;border-radius:14px;font-weight:800}}
.stApp [data-testid^='stBaseButton']:hover{{filter:brightness(1.08)}}
.stApp [data-testid^='stBaseButton'] *{{color:inherit}}
/* inputs (react-aria widgets and the older baseweb ones) */
.stApp [role='group']:has(>input),.stApp [role='group']:has(>div>input),.stApp [data-testid='stSelectbox'] [role='group'],
.stApp [data-testid='stMultiSelect'] [role='group'],.stApp [data-testid='stNumberInput'] [role='group'],
.stApp [data-testid='stDateInput'] [role='group'],.stApp [data-testid='stTextInput'] [role='group']{{
background:var(--pf-glass2)!important;border:1px solid var(--pf-border)!important;border-radius:14px!important;color:var(--pf-text)!important}}
[data-testid='stDateInputField'],[data-testid='stNumberInputContainer'],[data-testid='stTextInputRootElement'],
[data-testid='stFileUploaderDropzone'],[data-testid='stElementToolbarButtonContainer']{{
background:var(--pf-glass2)!important;border:1px solid var(--pf-border)!important;border-radius:14px!important;color:var(--pf-text)!important}}
[data-testid='stDateInputField'] *,[data-testid='stNumberInputContainer'] *,[data-testid='stTextInputRootElement'] *{{background:transparent!important}}
.stApp [role='listbox'],.stApp [role='listbox'] *,[role='dialog'],[role='dialog'] *{{background-color:var(--pf-popover);color:var(--pf-text)!important}}
.stApp [role='option'][data-focused='true'],[role='option']:hover{{background-color:var(--pf-faint)!important}}
.stApp [data-baseweb='select']>div,.stApp [data-baseweb='input']>div,.stApp [data-baseweb='base-input'],.stApp textarea{{
background:var(--pf-glass2)!important;border:1px solid var(--pf-border)!important;border-radius:14px!important;color:var(--pf-text)!important}}
.stApp input,.stApp textarea,.stApp [data-baseweb='select'] *{{color:var(--pf-text)!important;-webkit-text-fill-color:var(--pf-text)}}
.stApp [data-baseweb='select'] svg{{fill:var(--pf-muted)}}
[data-baseweb='popover'] [data-baseweb='menu'],[data-baseweb='popover']>div{{background:var(--pf-popover)!important;color:var(--pf-text)}}
[data-baseweb='popover'] li,[data-baseweb='popover'] li *{{color:var(--pf-text)!important}}
[data-baseweb='popover'] li:hover{{background:var(--pf-faint)!important}}
[data-baseweb='tooltip'] *,[role='tooltip'] *{{color:var(--pf-text)}}
/* panels */
[data-testid='stExpander'] details,[data-testid='stForm'],[data-testid='stAlert']>div,
[data-testid='stVerticalBlockBorderWrapper']:has(>div>[data-testid='stVerticalBlock'] [data-testid='stMetric']){{
background:var(--pf-glass);border:1px solid var(--pf-border)!important;border-radius:20px;box-shadow:var(--pf-shadow);
-webkit-backdrop-filter:blur(22px) saturate(140%);backdrop-filter:blur(22px) saturate(140%)}}
[data-testid='stExpander'] summary{{color:var(--pf-text)}}
[data-testid='stMetric']{{background:var(--pf-glass);border:1px solid var(--pf-border);border-radius:20px;padding:16px 18px;box-shadow:var(--pf-shadow)}}
[data-testid='stMetricValue']{{font-weight:800;letter-spacing:-.02em;font-variant-numeric:tabular-nums}}
[data-testid='stDataFrame'],[data-testid='stDataEditor']{{border-radius:18px;overflow:hidden;border:1px solid var(--pf-border)}}
{flip}
[data-testid='stToast']{{background:var(--pf-popover);color:var(--pf-text);border:1px solid var(--pf-border)}}
hr{{border-color:var(--pf-faint)!important}}
/* cards drawn by theme.py */
.pf-glass{{background:var(--pf-glass);border:1px solid var(--pf-border);border-radius:24px;box-shadow:var(--pf-shadow);
-webkit-backdrop-filter:blur(26px) saturate(150%);backdrop-filter:blur(26px) saturate(150%);color:var(--pf-text)}}
.pf-grid{{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:16px;margin:6px 0 16px}}
.pf-span2{{grid-column:span 2}}
.pf-tile{{padding:18px 22px;display:flex;flex-direction:column;gap:6px;justify-content:center}}
.pf-label{{font-size:13px;font-weight:600;color:var(--pf-muted);display:flex;gap:6px;align-items:center}}
.pf-num{{white-space:nowrap;font-size:28px;font-weight:800;letter-spacing:-.02em;font-variant-numeric:tabular-nums;line-height:1.15}}
.pf-sub{{font-size:12.5px;color:var(--pf-muted)}}
.pf-bar{{height:10px;border-radius:99px;background:var(--pf-faint);overflow:hidden}}
.pf-bar>i{{display:block;height:100%;border-radius:99px}}
.pf-chip{{display:inline-flex;padding:3px 9px;border-radius:99px;font-size:11.5px;font-weight:700;background:var(--pf-faint)}}
.pf-help{{cursor:help;display:inline-flex;width:15px;height:15px;border:1.5px solid currentColor;border-radius:50%;font-size:10px;
align-items:center;justify-content:center;font-weight:700;line-height:1}}
@media (max-width:900px){{.pf-span2{{grid-column:span 6}}}}
"""


def _help(text: str) -> str:
    return f'<span class="pf-help" title="{escape(text, quote=True)}">?</span>' if text else ""


def _tile(label: str, value: str, sub: str = "", help_text: str = "") -> str:
    sub_html = f'<div class="pf-sub">{escape(sub)}</div>' if sub else ""
    return (f'<div class="pf-glass pf-span2 pf-tile"><div class="pf-label">{escape(label)}{_help(help_text)}</div>'
            f'<div class="pf-num">{escape(value)}</div>{sub_html}</div>')


def _ring(share: float, name: str) -> str:
    p = palette(name)
    r, c = 44, 2 * 3.14159265 * 44
    share = max(0.0, min(share, 1.0))
    return (
        f'<svg width="112" height="112" viewBox="0 0 116 116" aria-hidden="true"><circle cx="58" cy="58" r="{r}" fill="none" '
        f'stroke="{p["faint"]}" stroke-width="11"/><circle cx="58" cy="58" r="{r}" fill="none" stroke="{p["sav"]}" stroke-width="11" '
        f'stroke-linecap="round" stroke-dasharray="{c * share:.1f} {c:.1f}" transform="rotate(-90 58 58)"/>'
        f'<text x="58" y="57" text-anchor="middle" font-size="23" font-weight="800" fill="{p["text"]}">{share:.0%}</text>'
        f'<text x="58" y="74" text-anchor="middle" font-size="10.5" fill="{p["muted"]}">{escape(t("of income"))}</text></svg>'
    )


def totals(name: str, *, income: str, used_savings: str, expenses: str, fixed: str, variable: str,
           savings: str, savings_share: float | None) -> str:
    """The six totals of the month: Savings as the hero card, the others as tiles."""
    p = palette(name)
    hero_bg = (f"background-image:radial-gradient(120% 140% at 0% 0%,{p['heroa']},transparent 60%),"
               f"radial-gradient(120% 140% at 100% 100%,{p['herob']},transparent 60%)")
    ring = _ring(savings_share, name) if savings_share is not None else ""
    note = t("Income − Total expenses of the month. It does not add used savings "
             "or count transfers between your accounts.")
    return (
        '<div class="pf-grid">'
        f'<div class="pf-glass pf-span2 pf-tile" style="{hero_bg};flex-direction:row;align-items:center;justify-content:space-between;gap:12px">'
        f'<div style="display:flex;flex-direction:column;gap:6px;min-width:0"><div class="pf-label">{escape(t("Savings"))}</div>'
        f'<div class="pf-num" style="font-size:32px">{escape(savings)}</div>'
        f'<div class="pf-sub" style="max-width:190px;line-height:1.4">{escape(note)}</div></div>{ring}</div>'
        + _tile(t("Income"), income)
        + _tile(t("Used savings"), used_savings, help_text=t(
            "Money you moved from your other accounts to the main one (for big purchases). "
            "It does not count as income or change the month's Savings."))
        + _tile(t("Total expenses"), expenses)
        + _tile(t("Fixed expenses"), fixed)
        + _tile(t("Variable expenses"), variable)
        + "</div>"
    )


def budget_bar(name: str, text: str, used: float) -> str:
    p = palette(name)
    color = f"linear-gradient(90deg,{p['exp']},{p['sav']})" if used <= 1 else f"linear-gradient(90deg,{p['exp']},{p['bad']})"
    return (f'<div class="pf-glass" style="padding:16px 22px;display:flex;flex-direction:column;gap:10px;margin-bottom:8px">'
            f'<div style="font-weight:700;font-size:14.5px">{escape(text)}</div>'
            f'<div class="pf-bar" style="height:12px"><i style="width:{min(used, 1) * 100:.1f}%;background:{color}"></i></div></div>')


def category_rows(name: str, rows: list[dict], money) -> str:
    """rows: dicts with category, spent, budget. A budget of 0 means "no budget"."""
    p = palette(name)
    out = []
    for r in rows:
        spent, budget = r["spent"], r["budget"]
        if budget > 0:
            over = spent > budget
            color = p["bad"] if over else p["exp"]
            width = min(spent / budget, 1) * 100
            chip_color = p["bad"] if over else p["ok"]
            chip_text = t("Over by {amount}", amount=money(spent - budget)) if over else t("{amount} left", amount=money(budget - spent))
            chip = f'<span class="pf-chip" style="color:{chip_color}">{escape(chip_text)}</span>'
            figures = t("{spent} of {budget}", spent=money(spent), budget=money(budget))
        else:
            color, width, chip = p["exp"], 100, ""
            figures = money(spent)
        out.append(
            '<div style="display:flex;flex-direction:column;gap:7px">'
            '<div style="display:flex;justify-content:space-between;align-items:baseline;gap:10px;flex-wrap:wrap">'
            f'<span style="font-weight:600">{escape(str(r["category"]))}</span>'
            f'<span style="display:flex;gap:10px;align-items:center"><span class="pf-sub" style="font-variant-numeric:tabular-nums">{escape(figures)}</span>{chip}</span></div>'
            f'<div class="pf-bar"><i style="width:{width:.1f}%;background:linear-gradient(90deg,{color},{color}cc)"></i></div></div>'
        )
    return ('<div class="pf-glass" style="padding:22px 24px;display:flex;flex-direction:column;gap:16px">'
            + "".join(out) + "</div>")


def chart_config(chart, name: str):
    """Transparent background and theme colors for an Altair chart."""
    p = palette(name)
    return (chart.configure(background="transparent")
            .configure_axis(labelColor=p["muted"], gridColor=p["grid"], domainColor=p["grid"], tickColor=p["grid"], labelFontSize=11)
            .configure_legend(labelColor=p["muted"], labelFontSize=12)
            .configure_view(stroke=None))

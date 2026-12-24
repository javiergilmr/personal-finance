# 💰 Personal Finance

**A simple web app to track your budget, your spending and your savings month by month, using a Google Sheet as the database.**

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.68+-FF4B4B?logo=streamlit&logoColor=white)
![Google Sheets](https://img.shields.io/badge/Data-Google%20Sheets-34A853?logo=googlesheets&logoColor=white)
![Version](https://img.shields.io/badge/version-1.1-257de0)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshot-dark.png">
  <img alt="Monthly summary: savings with its share of income, totals, budget bar, how much you can spend per day, and spending and savings per month" src="docs/screenshot-light.png">
</picture>

<sub>Screenshot with sample data. It shows in light or dark mode depending on your GitHub theme.</sub>

## What's new in 1.1

- **Glass design** in a dark and a light version, switchable from the sidebar.
- **Month pace:** how much you can spend per day and where the month will close.
- **Comparison with earlier months** by category, and **savings goals** with an emergency fund.
- **Undo an import** with one click.
- **Delete a whole month** (with typed confirmation) and restore it for 30 days.
- **English and Spanish** interface, and a **native window** (no browser) on Windows.

<details>
<summary><b>More screenshots</b></summary>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/goals-dark.png">
    <img alt="Savings goals: saved so far, progress of each goal, estimated month and what you need per month" src="docs/goals-light.png" width="720">
  </picture>
</p>

<p align="center">
  <img alt="The same summary in Spanish" src="docs/screenshot-es.png" width="720">
</p>

</details>

---

## What is it for?

Many people keep their finances in a spreadsheet that gets harder to maintain over time: broken formulas, duplicated tabs and charts you have to rebuild every month.

**Personal Finance** puts a clear interface on top of that sheet. You record income and expenses from a form (or import your bank statement), and the app works out the rest:

- **How much came in and how much went out this month?**
- **How much of it is fixed spending (rent, utilities) and how much is variable (food, leisure)?**
- **Am I within budget in each category?**
- **How much am I saving, and how is it evolving month by month?**

Your data stays **yours and readable**: it lives in a Google Sheet in your own Drive. You can open it, edit it by hand or export it to Excel whenever you want, without being tied to the app.

## Features

| | |
|---|---|
| 📊 **Monthly summary** | Income, savings used, total / fixed / variable spending, savings and savings rate for the month, plus the date up to which the bank data goes. Opens on the last closed month. |
| 💳 **Savings used** | Money you move from your other accounts into the main one to cover big purchases is shown separately: it does not count as income and does not change the month's savings. Transfers out to your other accounts are stored under their own category ("Sent to another account") and count as neither income nor expense. |
| ⏱️ **Month pace** | For the month in progress: how much you can still spend per day to stay within the budget, and where the month will close at the current pace. |
| 🔎 **Comparison with earlier months** | Each category against the average of the previous three months, and your savings against your usual savings. |
| 🏆 **Savings goals** | Goals with a target, optional deadline and what you already had saved. A goal is a category: choose it when you import a statement and the transfer counts as a deposit. Shows progress, the month you will reach it at your pace, what you need per month for the deadline, and, for an emergency fund, how many months of expenses it covers. |
| ↩️ **Undo an import** | Every import is logged and can be undone in one click (it deletes only the transactions that import added). |
| 🗑️ **Delete a month** | In *Transactions → Danger zone*: you tick a box and type the month's name. A copy goes to the `Trash` tab and can be restored for 30 days, then it is erased. |
| 📈 **Charts** | Spending and savings for the last 12 months, and spending per category compared with the budget. |
| ➕ **Quick entry** | A form to add income and expenses, with your own categories. |
| 🔁 **Recurring fixed expenses** | Copy last month's fixed expenses into the current month in one click. |
| 🎯 **Budget per month** | A monthly amount per category with history. When saving you choose between "from this month onwards" and "only for this month" (a one-off extra: next month goes back to its value). Previous months are never altered. Warns when exceeded. |
| 📥 **Bank statement import** | Upload a Banco General (Panama) PDF: it checks that the balances add up, skips what was already imported, learns your categories as rules and lets you review with ✅ before saving. Transfers between your own accounts count as neither income nor expense. For now it only reads **Banco General (Panama)** statements. |
| ✨ **AI suggestions** *(optional)* | With an Anthropic API key, Claude proposes the category for new merchants. It only receives masked descriptions, and what you approve becomes a rule for next time. Without a key everything works the same with rules and by hand. |
| 📋 **Movements** | A list per month where you can fix type, class and category (amount, date and description stay untouched), remember the fix as a rule for future statements, and delete. |
| 🖥️ **As a desktop app** *(Windows)* | A shortcut opens the app in its own native window (no browser), with the server hidden, and shuts it down when you close it. |
| 🌐 **English / Spanish** | The interface opens in your browser's language (Spanish if it is Spanish, English otherwise) and you can switch it from the sidebar at any time. Your data is not translated: categories stay as you wrote them. |
| 🪟 **Glass design, light and dark** | Translucent glass cards over a soft color background, in a dark and a light version. It starts with your system's theme and you can switch it from the sidebar at any time. |

## How it works

```mermaid
flowchart LR
    U([User]) -->|browser| A[Streamlit app<br/>app.py]
    A -->|reads / writes<br/>sheets.py + gspread| G[(Google Sheets<br/>in your Drive)]
    S[[Google<br/>service account]] -. authorizes .-> A
    P[/Bank PDF/] -->|parser_bg.py<br/>on your machine| A
    A -. "optional: masked text only<br/>(llm.py)" .-> L[Claude API]
```

- **Interface:** [Streamlit](https://streamlit.io) in Python, with charts built in [Altair](https://altair-viz.github.io).
- **Data:** a Google Sheet with six tabs (`Transactions`, `Budget`, `Rules`, `Goals`, `Imports` and `Trash`), which the app creates automatically the first time. A sheet from an earlier Spanish version (`Movimientos`, `Presupuesto`, `Reglas`) is migrated automatically on first open; the original tabs are kept as `backup_<name>_<date>`.
- **Access:** a Google *service account* with editor permission **only on that sheet**. The app has no access to the rest of your Drive.

## Getting started

### Requirements

- Python 3.10 or higher (tested with 3.13)
- A Google account

### 1. Clone and install

```bash
git clone https://github.com/javiergilmr/personal-finance.git
cd personal-finance
python -m venv .venv

# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Set up Google (one time)

1. In the [Google Cloud Console](https://console.cloud.google.com/), create a project.
2. Under **APIs & Services → Library**, enable the **Google Sheets API** and the **Google Drive API**.
3. Under **IAM & Admin → Service Accounts**, create a service account with no roles.
4. Inside the account, go to **Keys → Add key → Create new key → JSON**. A `.json` file is downloaded.
5. Create an empty spreadsheet in Google Drive, click **Share** and add the `client_email` from the JSON as **Editor**.

### 3. Configure the credentials

Copy the configuration template:

```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```

Then fill in `.streamlit/secrets.toml`:

- `spreadsheet_id`: the ID in your sheet's URL, between `/d/` and `/edit`.
- `[gcp_service_account]`: the values from the JSON file.

### 4. Run

```bash
streamlit run app.py
```

The app opens at <http://localhost:8501>.

> **Security:** the app has no login, so it only listens on your own computer (`127.0.0.1`); other devices on your Wi-Fi cannot open it. Do not change this to `0.0.0.0` or expose the port to the internet: anyone who reaches the address would see your finances.

**On Windows, as an app:** run `powershell -ExecutionPolicy Bypass -File .\create-shortcut.ps1` once. It creates the "Personal Finance" shortcut on the Desktop and in the Start menu: it opens the app in its own window (no browser involved) and shuts the server down when you close it. This needs one extra package: `pip install -r requirements-desktop.txt`. Its log is kept in `%LOCALAPPDATA%\PersonalFinance\server.log`.

**AI suggestions (optional):** add `anthropic_api_key` (and, if you want, `anthropic_model`) to `secrets.toml`, or set the `ANTHROPIC_API_KEY` environment variable.

## Deploy online (optional)

The app can be deployed for free on [Streamlit Community Cloud](https://share.streamlit.io):

1. Create an app from this repository, with `app.py` as the main file.
2. Under **Advanced settings → Secrets**, paste the contents of your `secrets.toml`.
3. Under **Settings → Sharing**, restrict access to your email. The app shows personal financial data: **do not leave it public**.

Every `git push` to `main` updates the deployed app automatically.

## Project structure

```
├── app.py                         # Interface: summary, entry, movements and budget
├── sheets.py                      # Reading and writing Google Sheets
├── import_ui.py                    # Import tab: review and save
├── insights.py                    # Month pace, trends and goal progress
├── theme.py                       # Glass look: palettes, CSS and cards
├── i18n.py                        # English / Spanish texts and language detection
├── parser_bg.py                   # Banco General PDF reader (with balance validation)
├── classifier.py                   # Learned rules + built-in rules
├── llm.py                         # Category suggestions with Claude (optional) and data masking
├── tests/                         # python -m unittest discover tests
├── desktop.py                     # Desktop launcher: server + native window (Windows)
├── launch.bat                     # Runs desktop.py showing errors in a console
├── launch-hidden.vbs              # Runs desktop.py without a console window
├── create-shortcut.ps1            # Creates the shortcut and uses assets/icon.ico
├── assets/ · docs/                # Icon and README screenshots
├── requirements.txt
├── requirements-desktop.txt       # Only for the desktop window (pywebview)
└── .streamlit/
    ├── config.toml                # Light and dark themes
    └── secrets.toml.example       # Credentials template
```

### Sheet format

| Tab | Columns |
|---|---|
| `Transactions` | `id`, `date` (YYYY-MM-DD), `type` (Expense / Income / Used savings / Transfer; "Used savings" is money coming in from your other accounts and does not count as income), `cost_class` (Fixed / Variable), `category`, `description`, `amount`, `key` (identifies what was imported from a PDF) |
| `Rules` | `pattern` (text the description must contain), `type`, `cost_class`, `category` |
| `Budget` | `category`, `amount` (monthly), `since` (YYYY-MM; empty = always) |
| `Goals` | `name` (also the category that records its deposits), `target`, `saved_before`, `deadline` (YYYY-MM-DD, optional), `emergency` (`yes` for an emergency fund) |
| `Imports` | `id`, `imported_at`, `file`, `period`, `count`, `keys` (the transactions each import added, used to undo it) |
| `Trash` | `batch_id`, `deleted_at`, `month` + the `Transactions` columns (deleted months, kept 30 days; checked each time the app opens) |

The budget keeps its history: each row says from which month an amount applies, so changing it never alters earlier months.

You can edit the sheet directly. To see the changes in the app, press **🔄 Recargar datos** (reload data).

## Security and privacy

- `.streamlit/secrets.toml` and `.json` files are in `.gitignore`, so they are **never committed to the repository**.
- The service account can only access the sheets you explicitly share with it.
- There are no third-party servers or databases: your data lives only in your Google Drive.
- PDFs are read on your machine and are not stored: only the movements you approve are saved.
- **Exception, only if you turn on AI suggestions:** the descriptions of *new* merchants are sent to Anthropic, **masked**: no account or card numbers, no name of yours and no third-party names (`[PERSONA]`). Before sending, the app shows you exactly what will leave. Individual amounts, dates and your history are not sent. Without `anthropic_api_key` nothing leaves your Drive.

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). **Never share real financial data** in issues or pull requests.

## License

This project is distributed under the [MIT](LICENSE) license. You can use, modify and share it freely.

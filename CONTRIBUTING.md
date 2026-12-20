# Contributing

Thanks for your interest! This is a personal project, but ideas, bug reports and pull requests are welcome.

## Before you start

- **Never share real data.** Not in issues, PRs, screenshots or tests: no account or card numbers, names, real amounts, bank-statement PDFs or the contents of your `secrets.toml`. Always use made-up data.
- For anything big (a new bank, a UI change), open an issue first so we can talk it through before you invest time.

## Set up your environment

Follow the [Getting started section of the README](README.md#getting-started). You do not need your real sheet to develop: the tests use made-up data and never touch Google.

```bash
pip install -r requirements.txt
python -m unittest discover tests
```

## Workflow

1. Fork the repo and create a branch **from `dev`** (for example `feature/my-change`).
2. Make your changes, with tests if they touch logic (parser, classifier, budget).
3. Check that `python -m unittest discover tests` passes.
4. Open the PR **against `dev`**. Changes only reach `main` from `dev`; any other PR to `main` is closed automatically.

## Guidelines

- **Tests with fictional data.** If you add a bank case, invent the names, accounts and amounts (for example `ANA PEREZ`).
- **Privacy first.** Anything sent to the optional AI must go through the masking in `llm.py`. Any change there needs its test.
- **Language:** the code, comments, docs and commit messages are in English. The app interface is available in English and Spanish.
- **Texts in the interface:** write them in English with `t("...")` (from `i18n.py`) and add the Spanish translation to `STRINGS["es"]`. A test fails if a text has no translation or if the placeholders differ. Messages created outside the interface (parser, AI) use `msg(...)`.
- **Small, focused changes.** One PR, one idea.

## Adding a new bank

Today only Banco General (Panama) statements are read. Another bank needs a reader like `parser_bg.py`: it returns the movements and **checks that the balances add up**. Write it against a sample PDF with made-up data and add its tests.

## Reporting a bug or suggesting an improvement

Use the templates when opening an [issue](../../issues/new/choose). The more concrete you are (what you did, what you expected, what happened), the faster it can be solved.

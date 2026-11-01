### Rah Parvaz

Custom ERPNext Application for Rah Parvaz Business System

### Installation

You can install this app using the [bench](https://github.com/frappe/bench) CLI:

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app $URL_OF_THIS_REPO --branch version-16
bench install-app rahparvaz
```

### Contributing

This app uses `pre-commit` for code formatting and linting. Please [install pre-commit](https://pre-commit.com/#installation) and enable it for this repository:

```bash
cd apps/rahparvaz
pre-commit install
```

Pre-commit is configured to use the following tools for checking and formatting your code:

- ruff
- eslint
- prettier
- pyupgrade

### License

mit

### Documentation

- `docs/design/`: the design documents of each subsystem (Tafsili, memorandum, cheques, voucher register,
  year end, statements, Jalali coverage) and the implementation log; `docs/design/archive/` holds superseded
  versions.
- `docs/tafsili_completion_model.py`: the executable specification of the Tafsili completion rules; the
  check `rahparvaz.tafsili.test_completion.run_all` loads it from this path.
- `docs/review/`: the independent review of 2026-11-01 (`REVIEW.md`) and the structure notes (`STRUCTURE.md`).

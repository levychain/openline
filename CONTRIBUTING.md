# Contributing

```bash
git clone https://github.com/levychain/openline && cd openline
uv venv && uv pip install -e ".[mcp,dev]"
.venv/bin/pytest -q
.venv/bin/python evals/run_eval.py      # rewrites evals/report.md
```

Good first contributions: a company that is classified wrongly (add it to the lists in `src/openline/nanp.py` with a line saying how you know), a country format that doesn't parse, or a labelled public number for `evals/published_numbers.csv` with the page it is printed on.

Rules of the house: never add a private person's number to tests or evals, never make openline guess where the data can't say, and never add a code path that sends a number off the machine without the user's own key and an explicit flag.

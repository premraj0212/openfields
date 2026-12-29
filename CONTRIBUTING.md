# Contributing

```bash
uv sync                                  # Python side
uv run pytest                            # no model needed, takes seconds
cd web && npm install && npm run dev     # web side, expects `uv run openfields start` running
```

Good first contributions: a new template in `src/openfields/projects/templates.py`, an OCR engine beside
`engines/ocr/rapid.py`, or an awkward document (invented data only) that extracts badly.

Two rules:

- **Never commit real documents.** `samples/` holds invented data only.
- **Changes to prompts, OCR or parsing need a benchmark.** Run
  `uv run python benchmarks/run.py <model> --split dev` before and after, and paste both results. The
  `test` split is only for the published table.

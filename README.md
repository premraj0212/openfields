# OpenFields

[![Tests](https://github.com/premraj0212/openfields/actions/workflows/ci.yml/badge.svg)](https://github.com/premraj0212/openfields/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache_2.0-blue.svg)](LICENSE)

**Turn documents into a private API. Runs on your laptop. Fix a mistake once and it learns from it.**

OpenFields reads invoices, receipts and your own kinds of document with OCR and a small local language
model. You check the results beside the page, then publish them as an API for your own software. No
cloud service, no GPU server, no telemetry.

![Reviewing an invoice, catching a wrong total, and publishing the API](docs/images/demo.gif)

## Quick start

You need [uv](https://docs.astral.sh/uv/) and a recent [Ollama](https://ollama.com). The default
model is a 3.3 GB download and runs well with 16 GB of memory.

```bash
ollama pull qwen3.5:4b
```

```bash
uvx --from https://github.com/premraj0212/openfields/releases/download/v0.1.0/openfields-0.1.0-py3-none-any.whl openfields start
```

Your browser opens at `http://localhost:8000`. Create an invoice project and drop in the files from
[`samples/`](samples), which are invented. If something is missing, run `openfields doctor` in place of
`openfields start`.

## What you get

| Step | What happens |
|---|---|
| **Load** | Drop in PDFs, scans or photos. Start from the invoice or receipt template, or define your own fields. |
| **Predict** | OpenFields uses the text inside the PDF when it can be trusted and OCR when it cannot. The model fills in your fields. |
| **Refine** | Every value is highlighted on the page in the colour of its field. Click one to edit it there, or click any text to use it. Values that are not on the page, or do not add up, come first, with the reason. |
| **Measure** | See accuracy per field on documents you approved, with and without your corrections as examples. |
| **Publish** | Freeze a version, create a key, call the endpoint. Later edits do not change what your software gets. |
| **Train elsewhere** | Export approved documents as chat-format training data. Serve the tuned model from any OpenAI-compatible server and select it in OpenFields. |

```bash
curl -F file=@invoice.pdf -H "Authorization: Bearer YOUR_KEY" \
  http://localhost:8000/v1/projects/invoices/extract
```

```json
{
  "status": "done",
  "version": 1,
  "data": {"vendor": "Northwind Paper Co.", "total": 15616.51, "due_date": null},
  "needs_review": false,
  "review": {}
}
```

The reply is shortened here. `review` lists each doubtful field with the reason, so your software can
send only those to a person.

| Your documents at a glance | Checking one |
|---|---|
| ![Table of documents with status and extracted values](docs/images/documents.png) | ![An invoice with each value highlighted in its field's colour](docs/images/review.png) |

## How well does it work?

Measured on documents kept aside during development, 40 of each, on a Mac with an M4 Pro and 24 GB of memory:

| Model | Invoice fields | Receipt amounts | Receipt line items (F1) | Seconds per invoice / receipt |
|---|---|---|---|---|
| **qwen3.5:4b** (default) | 360 of 360 | 66 of 76 | 0.79 | 10.5 / 4.3 |
| qwen3.5:2b | 356 of 360 | 58 of 76 | 0.69 | 7.4 / 3.2 |
| granite4.2:3b | 348 of 360 | 52 of 76 | 0.75 | 7.4 / 3.7 |
| gemma4 (8B) | 355 of 360 | 66 of 76 | 0.83 | 12.0 / 4.4 |

Times are medians: over 40 documents of each kind, or 10 for gemma4.

**Do corrections help?** Reading the same 40 receipts with the default model, first alone and then with
other corrected receipts as examples, right values went from **160 to 184 of 240**. Shop names (25 to
36), subtotals (22 to 29) and complete item lists (5 to 12) improved most. Totals got slightly worse
(34 to 32).

**They do not always help.** In a smaller trial on 12 other receipts, examples lowered the score from
63 to 55 of 72. Part of that comes from how those receipts were approved: only item lists and one
total had been corrected, so the other fields were compared with the model's own first answers. So:

- Check every field before you approve a document. An approved mistake becomes an example too.
- Compare both columns on the Accuracy page before you publish. If examples do not help, untick
  the "Learn from" box and publish without them.

Read these numbers with care:

- The invoices are **synthetic**, made by [our own script](benchmarks/make_invoices.py). Real ones are
  messier, so expect less than a perfect score.
- The receipts are real photos from Indonesia, from
  [CORD](https://github.com/clovaai/cord) (CC BY 4.0). "Amounts" are subtotal, tax and total.
- **Not every mistake gets flagged.** On receipts the default model got 10 amounts wrong and 3 were
  marked for checking. Keep a person in the loop when money is involved.

Measure your own documents on the Accuracy page, or repeat these with
[`benchmarks/run.py`](benchmarks/run.py) and [`benchmarks/refine.py`](benchmarks/refine.py).

## How it works

```
PDF or photo -> text and positions -> small LLM -> checks -> review -> API
                (PDF text or OCR)     (your fields)  (code)   (you)
```

- **The model copies, code does the rest.** Numbers and dates are copied as printed, then parsed by
  code, which also finds each value on the page and checks that the sums agree.
- **No invented confidence scores.** A value is flagged for a stated reason, never "87% sure".
- **Corrections become examples.** The approved documents most like the new one go into the prompt.
  Nothing is trained, so it can help from the first correction.

It runs as one process with one SQLite file. OCR is PP-OCR through
[RapidOCR](https://github.com/RapidAI/RapidOCR). Models come from Ollama or any OpenAI-compatible
server on your network.

## Is this the right tool?

| If you want | Use |
|---|---|
| Fields from business documents, checked by a person, as a local API | OpenFields |
| Whole documents turned into Markdown for search or RAG | [Docling](https://github.com/docling-project/docling), [MinerU](https://github.com/opendatalab/MinerU) |
| OCR as a building block | [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) |
| A larger platform with ETL pipelines and many connectors | [Unstract](https://github.com/Zipstack/unstract) |

OpenFields is young. It has no user accounts, handwriting support or built-in training, and reads the
first 10 pages of a document (it tells you when there were more).

## Settings

| Variable | Purpose |
|---|---|
| `OPENFIELDS_PASSWORD` | Required before you can share OpenFields with `openfields start --host 0.0.0.0` |
| `OPENFIELDS_OLLAMA_URL` | Ollama somewhere other than this computer |
| `OPENFIELDS_OPENAI_URL`, `OPENFIELDS_OPENAI_KEY` | An OpenAI-compatible server, such as vLLM, llama.cpp or `mlx_lm.server` |

For what is and is not protected, read [SECURITY.md](SECURITY.md).

### Docker

This keeps everything in Docker: OpenFields, Ollama, the model and your documents. Put a password of at
least 8 characters in a file named `.env` beside `compose.yaml`:

```
OPENFIELDS_PASSWORD=choose-a-password
```

```bash
docker compose up -d --build
```

```bash
docker compose exec ollama ollama pull qwen3.5:4b
```

Open `http://localhost:8000` and sign in with that password. Give Docker at least
8 GB of memory. The model runs on the processor here: on the Mac above, invoices took 13 to 16 seconds
each. To use an Ollama outside Docker, with your graphics card, add
`OPENFIELDS_OLLAMA_URL=http://host.docker.internal:11434` to `.env` and start only the `openfields` service.

## Contributing

An awkward layout that extracts badly is the most useful thing you can bring, as long as the data is
invented. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

[Apache 2.0](LICENSE): free to use, change and share, also commercially. [NOTICE](NOTICE) credits the
work OpenFields includes. The models you download have their own licences.

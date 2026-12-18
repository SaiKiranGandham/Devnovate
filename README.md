# SecondPass

**SecondPass** is an accounts-payable exception desk powered by **Hindsight** memory (`retain` / `recall` / `reflect`) with a deterministic rule layer and an offline local recall stand-in.

Instead of letting an LLM guess payment terms or invent approval codes, SecondPass separates **memory** from **decision authority**:

1. **Recall**: Searches the memory bank for standing AP policies (`world`) and prior desk resolutions (`experience`) matching the vendor and exception.
2. **Decide**: A deterministic rule layer applies a standing policy *only* when that policy was actually recalled. If only a prior analyst note exists, it quotes that note and still waits for human confirmation. If nothing applies, it escalates.
3. **Reflect**: Drafts a grounded file note citing the recalled resolution (via Hindsight Cloud `reflect`, or a grounded local stand-in formatter when running offline).
4. **Retain**: Saves the analyst's confirmed action and note back into memory so follow-up invoices recall the prior pass.

## Project Structure

- `app.py` — Flask entrypoint (`127.0.0.1:5050` by default, configurable via `HOST` / `PORT`)
- `secondpass/cases.py` — 8 seeded standing AP resolutions and 10 sample open invoice exceptions
- `secondpass/agent.py` — Query builders, deterministic policy matcher (`decide`), and memory formatter (`resolution_memory`)
- `secondpass/memory.py` — `HindsightMemory` client wrapper and `LocalMemory` offline stand-in
- `secondpass/store.py` — SQLite persistence for queue cases, resolutions, and local memories
- `secondpass/web.py` — Flask JSON API and UI routes
- `secondpass/cli.py` — Terminal before/after walkthrough (`python -m secondpass.cli`)
- `templates/index.html`, `static/app.js`, `static/style.css` — Three-column exception desk UI with queue filters, memory toggle, intake modal, and memory bank inspector
- `tests/test_desk.py` — Unit and HTTP integration tests

## Setup

Create a virtual environment and install dependencies:

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Optional: copy `.env.example` to `.env` to configure Hindsight Cloud or runtime overrides:

```env
HINDSIGHT_API_KEY=
HINDSIGHT_BASE_URL=https://api.hindsight.vectorize.io
HINDSIGHT_BANK_ID=secondpass-ap
MEMORY_BACKEND=auto
```

- `MEMORY_BACKEND=auto` uses **Hindsight** when `HINDSIGHT_API_KEY` is set and falls back to the **local recall stand-in** if the key is empty or unreachable.
- `SECOND_PASS_DB` can override the SQLite database path (defaults to `data/secondpass.db`).

## Running

Start the web desk:

```bash
python app.py
```

Then open `http://127.0.0.1:5050`.

Run the CLI walkthrough:

```bash
python -m secondpass.cli
```

Run the test suite:

```bash
pytest -v
```

## HTTP API

- `GET /api/health` — Active memory backend status (`hindsight` or `local`)
- `GET /api/cases` — List queued cases and queue summary (`total`, `open`, `resolved`)
- `POST /api/cases` — File a new invoice exception into the queue
- `GET /api/cases/<case_id>` — Fetch one exception
- `POST /api/cases/<case_id>/review` — Run recall + decision (`use_memory`, `explain`)
- `POST /api/cases/<case_id>/resolve` — Confirm an action/note and retain it to memory
- `POST /api/cases/<case_id>/similar` — Create a follow-up invoice from a resolved case
- `GET /api/memories` — List memories in the bank (or pass `?query=...` to test recall)
- `POST /api/memories` — Retain a standing policy or desk note directly
- `POST /api/reset` — Reset the queue to the 10 sample exceptions (and re-seed local memories)

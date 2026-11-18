# SpecFlow: AI Requirements and Test-Planning Assistant

HT09 · COE70AB Capstone Project. SpecFlow reads a requirements document (PDF, Word, text or Markdown), extracts
each requirement, flags problems such as vague wording or missing measures, and proposes test cases. You review
everything in a web page; nothing is accepted until you decide.

## 1. Before you start (once)

You need **Python 3.10 or newer** and **Node.js 20 or newer**. Check with `python3 --version` and `node --version`
(on Windows, `python --version`).

## 2. Add your API key (optional)

Without a key, SpecFlow runs in **offline mock mode**: everything works, but findings come from a simple keyword
checker instead of the AI model, and it costs nothing. To use the model:

1. Create an API key in the Claude Console (https://console.anthropic.com).
2. Copy the example settings file:

   ```bash
   cp detection/.env.example detection/.env
   ```

   On Windows: `copy detection\.env.example detection\.env`

3. Open `detection/.env` in any text editor and replace `sk-ant-...` with your key:

   ```
   ANTHROPIC_API_KEY=sk-ant-your-key-here
   ```

`detection/.env` is never committed (it is in `.gitignore`), and SpecFlow never prints your key.

## 3. Start SpecFlow

From the top folder of the repository:

```bash
python3 start_specflow.py
```

On Windows: `python start_specflow.py`

The first run installs everything it needs, which takes a few minutes; later runs start in seconds. Your browser
opens at **http://localhost:3000**, and the terminal says whether you are on the **live model** or **offline mock**.
Press **Ctrl-C** in the terminal to stop. Add `--mock` to stay offline even with a key in `.env`.

## 4. Use it

| Step | Where | What to do |
|---|---|---|
| Try it first | Upload Document tab | **Take the guided demo**: it analyses a sample spec and walks you through every tab. |
| Upload | Upload Document | Choose a `.pdf`, `.docx`, `.txt` or `.md` file. |
| Check requirements | Requirements | **View extracted source**, or **View on PDF** to see a requirement highlighted on its page. |
| Review findings | Findings & Review | Each finding quotes its evidence. **Accept**, **Reject** or **Edit** it. |
| Review tests | Findings & Review | **Approve test**, **Edit test** or **Reject test**. An amber panel marks values the requirement did not state. |
| See coverage | Traceability | Every requirement with its findings and tests. **Export JSON** saves the full report. |
| New version of the document | Upload Document | Tick **Upload as a revision of the current document**. Only changed requirements are re-analysed; your decisions on the rest are kept. |
| See timings | Live Runs | How long each stage of each analysis took. |
| Ask questions | **Ask SpecFlow** (bottom right) | For example "How do I upload a revised version?" or "Which findings are still pending?". It only reads; it never changes anything. |

## 5. What it costs

Only live model mode costs anything. Measured on the sample spec (16 requirements) with Claude Sonnet 5.5, at
$2 per million input tokens and $10 per million output tokens:

| Action | Model calls | Approximate cost (USD) |
|---|---|---|
| One model call | 1 | 1 to 2 cents |
| Analyse a 16-requirement document, or run the guided demo on the live model | 8 | about 12 cents |
| Upload a revision with 2 changed requirements | 2 | about 2 cents |
| Larger documents | about 1 call per 2 requirements | about 0.7 cents per requirement (about 75 cents for 100) |
| Offline mock mode, the quick guided demo, the assistant in its default offline mode | 0 | free |

Prices can change: see https://platform.claude.com/docs/en/about-claude/pricing.

## 6. If something goes wrong

- **The header says "Offline demo · read only":** SpecFlow's backend is not running. Start it (step 3), then press
  **Retry connection**.
- **"Port 8000 (or 3000) is already in use":** SpecFlow is already running in another terminal. Stop that one with
  Ctrl-C.
- **It says offline mock but you added a key:** the file must be `detection/.env` (not `.env.example`) and the line
  must start with `ANTHROPIC_API_KEY=`.
- **Anything else:** stop with Ctrl-C and run `python3 start_specflow.py` again; it reinstalls anything missing.

## Repository layout

| Folder | Owner | What it does |
|---|---|---|
| `extraction/` | Student A (Ali Aljasim) | PDF / DOCX / TXT to requirement records |
| `detection/` | Student C (Amyn Jiwani), with Student B's candidate pairs | Issue detection, test generation, API, assistant |
| `frontend/` | Student D (Ahmed Kanaan) | Reviewer UI (Next.js) |

Developer details: `detection/README.md`, `extraction/README.md`, `frontend/README.md`.

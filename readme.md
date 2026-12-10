# Anchor — RAG-Based SLCM (Student Learning & Course Management)

**Anchor** is a Retrieval-Augmented Generation (RAG) study workspace and exam simulator. Upload lecture slides or notes (`PDF`, `PPTX`, `DOCX`, `TXT`, `MD`) and study strictly from your own course material—with cited answers, automated Mid-Sem/End-Sem question papers, adaptive MCQs, flashcards, rubric-graded Viva practice, and an Exam Readiness tracker.

---

## Why Anchor?

Most generic chatbots answer from internet memory rather than your professor's syllabus. Anchor indexes only the files on your **Shelf**, cites exact slide/page sources for every claim, and verifies answers with a second-pass faithfulness check before showing them in the **Live Source Inspector**.

---

## Key Features (Tab-by-Tab Walkthrough)

| Tab | What It Does | How It Helps |
| :--- | :--- | :--- |
| **Ask** | Cited Q&A with a split-screen **Live Source Inspector** | Every answer includes clickable `[1]`, `[2]` citations linked to exact slide excerpts plus a faithfulness badge. |
| **Papers** | Mid-Semester & End-Semester exam paper generator | Builds structured exam papers with unit/mark distribution checks, separate answer keys, and 1-click `.docx` download. |
| **Practice** | Interactive MCQ quizzer with explanations | Generates syllabus-grounded MCQs, tracks accuracy per topic, and saves missed questions to your **Mistake Bank**. |
| **Viva** | Written oral-exam simulator (`0–10` rubric grading) | Tests open-ended recall with progressive rubric hints, an optional answer outline, missed-point breakdown, and a model answer. |
| **Cards** | 3D flip flashcards with keyboard & side-arrow navigation | Supports active recall (`Space` to flip, `←`/`→` to navigate), missed-card review rounds, and **Anki CSV** export. |
| **Progress** | Exam Readiness gauge, topic mastery & revision plan | Combines coverage, quiz accuracy, and Viva scores into a `0–100` readiness score, tracks streaks, and builds a day-by-day revision plan. |
| **Digest** | Quick revision toolkit | Generates concise topic summaries, a key-terms glossary, and likely exam questions from selected files. |
| **Notebook** | Personal study scratchpad | Save notes and snippets locally alongside your indexed slides. |

Additional quality-of-life features:
- **Client-Side Parsing (up to 20 MB):** Extracts text from PDFs (`pdf.js`) and PPTX/DOCX (`JSZip`) directly in the browser before sending compact JSON to the server.
- **Vision OCR for Scanned Slides:** Automatically detects scanned/image-heavy PDF pages (`< 30` characters) and extracts text/equations via `/api/ocr`.
- **1-Click Sample Notes & Offline Demo Mode:** Test the full app immediately using **Load sample notes** or `LLM_PROVIDER=mock`.
- **Day / Night Mode & Focus Timer:** Built-in 25-minute Pomodoro timer and theme toggle in the top bar.

---

## System Architecture

```mermaid
flowchart LR
    U["Browser UI (web/)<br/>pdf.js + JSZip + localStorage"] -->|Compact JSON / Images| API["FastAPI Server (server.py)"]
    API --> ING["Chunking (slcm/ingest.py)"]
    ING --> DB["ChromaDB Vector Store (slcm/store.py)"]
    API --> QA["Cited Q&A + Verifier (slcm/qa.py)"]
    API --> GEN["Exam, MCQ, Viva & Plan (slcm/generate.py)"]
    API --> EXP["Word Export (slcm/export.py)"]
    DB <--> QA
    DB <--> GEN
    QA --> LLM["LLM Router (slcm/llm.py)<br/>Groq Primary -> NIM / Gemini Fallback"]
    GEN --> LLM
```

### How a Request Flows End-to-End
1. **Upload & Index:** The browser parses your PDF/PPTX/DOCX locally (and runs `/api/ocr` on scanned pages), then sends structured text to `/api/ingest`. `slcm/ingest.py` splits it into overlapping chunks (`900` chars, `150` overlap) tagged with file name and page/slide number, and `slcm/store.py` indexes them in **ChromaDB**.
2. **Retrieve & Ground:** When you ask a question (`/api/ask`), ChromaDB retrieves the top-$k$ matching chunks filtered strictly to the files checked in **Your shelf**.
3. **Generate & Verify:** `slcm/llm.py` calls the primary LLM (**Groq** `openai/gpt-oss-120b`, automatically falling back to **NVIDIA NIM** or **Google Gemini** on rate limits or large prompts), then runs a fast second-pass verification (`openai/gpt-oss-20b`) to flag unsupported claims.
4. **Adaptive Study Loop:** Quiz results, Viva scores, and missed questions are stored in browser `localStorage` and passed as `weak_topics` to `/api/mcq`, `/api/viva/question`, and `/api/plan` so future practice targets your weakest units.

---

## Project Structure

```text
anchor/
├── server.py           # FastAPI app, REST endpoints, static file serving
├── requirements.txt    # Python dependencies
├── render.yaml         # One-click Render Blueprint deployment config
├── .env.example        # Environment variable template
├── slcm/
│   ├── config.py       # Env configuration, model IDs, chunking & quota settings
│   ├── ingest.py       # Text normalization & overlapping chunk builder
│   ├── store.py        # ChromaDB persistence, filtering & vector search
│   ├── llm.py          # Multi-provider LLM router (Groq / NIM / Gemini / Mock) + OCR
│   ├── qa.py           # Grounded Q&A with inline citations & faithfulness check
│   ├── generate.py     # Exam papers, MCQs, flashcards, Viva grading, digest & plans
│   ├── export.py       # Formatted .docx exam paper generator (python-docx)
│   └── progress.py     # Server-side progress & viva score helpers
└── web/
    ├── index.html      # Full-viewport single-page workspace
    ├── style.css       # Frosted sky-blue Day theme & Night theme
    └── app.js          # Client-side extraction, tab logic, Source Inspector & Mistake Bank
```

---

## Quick Start (Local Development)

### Prerequisites
- Python **3.10+**
- A free API key from [Groq](https://www.google.com/search?q=https%3A%2F%2Fconsole.groq.com%2Fkeys) (recommended) 

### Setup & Run
```bash
git clone https://github.com/<your-username>/anchor.git
cd anchor

python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env and paste your GROQ_API_KEY (or set LLM_PROVIDER=mock)

uvicorn server:app --reload --port 8000
```
Open **`http://localhost:8000`** in your browser. Click **Load sample notes** on the left shelf (or drop your own PDF/PPTX) to try every tab immediately.

---

## Environment Variables

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `groq` | Primary provider: `groq`, `nim`, `gemini`, or `mock` |
| `GROQ_API_KEY` | *(empty)* | Free API key from `console.groq.com/keys` |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Primary reasoning/generation model |
| `GROQ_FAST_MODEL` | `openai/gpt-oss-20b` | Fast model for second-pass citation verification |
| `GEMINI_API_KEY` | *(empty)* | Optional fallback for large prompts, 429s & Vision OCR |
| `NVIDIA_API_KEY` | *(empty)* | Optional NVIDIA NIM fallback key (`nvapi-...`) |
| `EMBEDDINGS` | `hash` | `hash` for lightweight free-tier RAM, or `default` (MiniLM) locally |
| `SLCM_DATA_DIR` | `data` | Local directory for ChromaDB storage |

---

## Core API Endpoints

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/api/health` | `GET` | Server health and active provider status |
| `/api/ingest` / `/api/ocr` | `POST` | Index client-extracted slides / run Vision OCR on scanned pages |
| `/api/sources` | `GET` / `DELETE` | List or clear indexed shelf documents |
| `/api/ask` | `POST` | Grounded Q&A returning answer, citations, excerpts & faithfulness check |
| `/api/paper`, `/api/paper/docx` | `POST` | Generate Mid/End-Sem question paper, answer key & `.docx` export |
| `/api/mcq` | `POST` | Generate adaptive MCQs targeting weak topics |
| `/api/viva/question`, `/api/viva/grade` | `POST` | Generate oral-exam question & grade written answer (`0–10`) |
| `/api/flashcards`, `/api/flashcards/anki` | `POST` | Generate flashcards & export Anki `.csv` |
| `/api/summary`, `/api/glossary`, `/api/likely`, `/api/plan` | `POST` | Digest tools & adaptive day-by-day revision planner |

---
# Job Autopilot v2

Multi-tenant FastAPI backend for automated job applications. Upload your resume, ingest jobs from LinkedIn or any source, and generate tailored resumes, fit scores, and cover letters — all powered by Gemini AI and pgvector semantic search.

> **Legacy CLI still works.** The original single-user pipeline (`python3 main.py`) lives in `legacy/` and continues to function during the v2 migration.

## How It Works

1. **Upload** your resume PDF — Gemini parses it into structured JSON, chunks it by section, and embeds each chunk with Gemini Embedding (768-dim) for semantic retrieval
2. **Ingest** job postings by LinkedIn URL (scraped) or manual entry (any source)
3. **Qualify** — `POST /tailor/qualify` distills the JD, scores resume-to-job fit (0–100), and returns strengths and gaps in seconds
4. **Tailor** — `POST /tailor/full` runs the full pipeline: rewrites resume bullets to match the JD, generates a tailored summary and cover letter, and optionally renders a PDF
5. **Track** applications with status updates (`applied`, `interviewing`, `offered`, etc.)

## Prerequisites

- Python 3.11 (if using pyenv: `pyenv local 3.11.14`)
- [Supabase](https://supabase.com) project with pgvector enabled
- Gemini API key(s) from [Google AI Studio](https://aistudio.google.com/app/apikey)
- LinkedIn account cookies (`li_at` and `JSESSIONID`) for job scraping

## Setup

### 1. Clone and install

```bash
git clone https://github.com/yonid4/job-autopilot.git
cd job-autopilot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment variables

Copy `.env.example` to `.env` and fill in:

```env
# Supabase
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_ANON_KEY=...
SUPABASE_SERVICE_ROLE_KEY=...
SUPABASE_JWT_SECRET=...          # Dashboard → Settings → API → JWT Secret

# Gemini (at least one key required)
GEMINI_API_KEY=...               # single key
GEMINI_API_KEYS=key1,key2,key3   # or comma-separated list for quota rotation

# LinkedIn cookie auth (required for job scraping)
LINKEDIN_LI_AT=...               # DevTools → Application → Cookies → li_at
LINKEDIN_JSESSIONID=...          # DevTools → Application → Cookies → JSESSIONID
```

### 3. Database

Enable the **pgvector** extension in your Supabase project (Dashboard → Database → Extensions → vector), then run the migration in the SQL editor:

```
sql/001_schema.sql   — all tables, RLS policies, pgvector indexes, and RPC helpers
```

### 4. Run

```bash
source .venv/bin/activate
uvicorn app.main:app --reload
```

API available at `http://localhost:8000`. Interactive docs at `/docs`.

## Getting LinkedIn Cookies

The scraper authenticates with LinkedIn using session cookies from your browser.

1. Log into [linkedin.com](https://www.linkedin.com)
2. Open DevTools (`F12` / `Cmd+Option+I`)
3. Go to **Application → Storage → Cookies → https://www.linkedin.com**
4. Copy `li_at` → `LINKEDIN_LI_AT` in `.env`
5. Copy `JSESSIONID` → `LINKEDIN_JSESSIONID` in `.env`

> Cookies expire every few weeks. Repeat if the scraper returns auth errors.

## Typical Workflow

```
1. POST /api/v1/resumes/upload          — upload your resume PDF
2. POST /api/v1/projects  (×N)          — add portfolio projects for cover letter hooks
3. POST /api/v1/jobs/ingest             — paste a LinkedIn URL
   or POST /api/v1/jobs/manual          — paste from any other source
4. POST /api/v1/tailor/qualify          — fast fit score + gaps
5. POST /api/v1/tailor/full             — full pipeline: rewritten resume + cover letter
6. PATCH /api/v1/applications/{id}/status — track your application
```

See [docs/API.md](docs/API.md) for the full API reference.

## Project Structure

```
app/
├── api/              # FastAPI routes + JWT auth dependency
├── core/             # Supabase client, shared DB helpers
├── models/           # Pydantic request/response schemas
├── services/         # Business logic (one file per domain)
│   ├── tailoring_engine.py   # Orchestrates the full tailoring pipeline
│   ├── gemini_service.py     # Gemini API calls (embed, qualify, summary, cover letter)
│   ├── jd_distiller.py       # Extracts structured signals from raw JD text
│   ├── bullet_rewriter.py    # Rewrites resume bullets to match JD
│   ├── resume_service.py     # PDF upload, parse, chunk, embed
│   ├── job_service.py        # Job ingestion and listing
│   └── latex_service.py      # LaTeX PDF rendering (opt-in)
├── utils/
│   ├── skills_reorder.py     # Reorders skills to surface JD matches first
│   └── resume_formatter.py   # Formats rewritten resume for frontend / LaTeX
sql/
│   └── 001_schema.sql        # All tables, RLS, indexes, RPC functions
templates/            # LaTeX .tex templates
tests/                # pytest suite
legacy/               # Original single-user CLI (do not modify)
main.py               # Thin wrapper — runs the legacy CLI
```

## Running Tests

```bash
pytest tests/ -v
```

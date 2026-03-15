# Job Autopilot v2 — API Reference

Multi-tenant FastAPI backend for automated job applications. Upload your resume, ingest jobs, and generate tailored resumes, fit scores, and cover letters — powered by Gemini AI and pgvector semantic search.

---

## Setup

### 1. Environment variables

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

### 2. Database

Enable pgvector (Dashboard → Database → Extensions → vector), then run in the SQL editor:

```
sql/001_schema.sql   — all tables, RLS policies, pgvector indexes, RPCs
```

### 3. Run

```bash
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

API is available at `http://localhost:8000`. Interactive docs at `/docs`.

### 4. Authentication

All endpoints require a Supabase JWT in the `Authorization` header:

```
Authorization: Bearer <supabase-session-token>
```

Obtain this from your Supabase client after signing in. The token is verified server-side; `user_id` is extracted from the `sub` claim.

---

## Resumes

### `POST /api/v1/resumes/upload`

Upload a PDF resume. Parsing, chunking, and embedding run as a background task — the endpoint returns immediately.

**Request:** `multipart/form-data`

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `file` | PDF file | Yes | Resume PDF (max 10 MB) |
| `label` | string | No | Label for this version (default: `"default"`) |

**Response `202`:**
```json
{ "status": "processing", "message": "Resume upload accepted and processing in background" }
```

**What happens in the background:**
1. PDF uploaded to Supabase Storage at `resumes/{user_id}/{timestamp}_{filename}`
2. Gemini vision parses the PDF into structured JSON: name, email, phone, summary, skills, experience, education, projects, certifications
3. Resume is chunked (one chunk per role, project, education entry; one chunk each for summary, skills, certifications)
4. Each chunk is embedded with Gemini Embedding (768-dim) and stored in `resume_chunks`
5. This resume is set as the active resume for the user (atomically deactivates previous)

---

### `GET /api/v1/resumes`

List all resume versions for the current user, newest first.

**Response `200`:** array of resume objects
```json
[
  {
    "id": "uuid",
    "user_id": "uuid",
    "label": "default",
    "storage_path": "resumes/user-id/20260314_resume.pdf",
    "is_active": true
  }
]
```

---

## Jobs

### `POST /api/v1/jobs/ingest`

Ingest a job by LinkedIn URL. If the job already exists in the database, returns it without re-scraping.

**Request:**
```json
{ "url": "https://www.linkedin.com/jobs/view/1234567890" }
```

**Response `200`:**
```json
{ "job_id": "uuid", "created": true }
```

`created: false` means the job already existed.

---

### `POST /api/v1/jobs/manual`

Ingest a job with manually provided data — no scraping required. Useful for jobs from non-LinkedIn sources.

**Request:**
```json
{
  "url": "https://example.com/jobs/swe",
  "title": "Software Engineer",
  "company": "Acme Corp",
  "description": "Full job description text...",
  "salary": "$120k–$160k",
  "job_level": "senior"
}
```

**Response `200`:**
```json
{ "job_id": "uuid", "created": true }
```

---

### `GET /api/v1/jobs`

List recently ingested jobs.

**Query params:**

| Param | Type | Default | Max | Description |
|-------|------|---------|-----|-------------|
| `limit` | int | 50 | 200 | Max results |
| `hours_old` | float | — | — | Only jobs posted within this many hours |

**Response `200`:** array of job objects

---

## Projects

Projects are personal portfolio pieces (side projects, open source, work samples). The tailoring engine uses vector similarity to find the best project to weave into your cover letter as a concrete hook.

### `POST /api/v1/projects`

Create a project. The description and technologies are embedded for semantic matching.

**Request:**
```json
{
  "name": "MyApp",
  "description": "A SaaS platform for X that does Y",
  "technologies": ["Python", "FastAPI", "PostgreSQL"],
  "url": "https://github.com/you/myapp"
}
```

**Response `201`:**
```json
{
  "id": "uuid",
  "user_id": "uuid",
  "name": "MyApp",
  "description": "...",
  "technologies": ["Python", "FastAPI", "PostgreSQL"],
  "url": "https://github.com/you/myapp"
}
```

---

### `GET /api/v1/projects`

List all projects for the current user.

**Response `200`:** array of project objects

---

## Tailoring

The tailoring engine runs a multi-step pipeline: distills the JD into structured signals, embeds it, retrieves the most semantically relevant resume chunks via pgvector, rewrites bullets to match, and generates a summary and cover letter with Gemini.

All tailoring endpoints upsert an `applications` row keyed on `(user_id, job_id)` — calling them multiple times for the same job updates the existing row.

**Fit score guide:**

| Score | Meaning |
|-------|---------|
| 90–100 | Excellent match — exceeds most requirements |
| 70–89 | Good match — meets most requirements with minor gaps |
| 55–69 | Moderate match — some relevant experience, significant gaps |
| 40–54 | Poor match — major qualification gaps |
| 1–39 | Very poor match — fundamental misalignment |

---

### `POST /api/v1/tailor/qualify`

Fast, cheap first pass: distill the JD and score resume fit. Use this to filter jobs before running the full pipeline.

**Request:**
```json
{
  "job_id": "uuid",
  "resume_id": "uuid"   // optional — defaults to your active resume
}
```

**Response `200`:**
```json
{
  "application_id": "uuid",
  "fit_score": 82,
  "strengths": ["5 years Python", "FastAPI REST APIs", "PostgreSQL at scale"],
  "gaps": ["No Kubernetes experience", "No team leadership mentioned"]
}
```

---

### `POST /api/v1/tailor/full`

Run the complete tailoring pipeline in one call: fit score, rewritten resume bullets, professional summary, and cover letter. More efficient than separate calls because the JD is embedded and chunks retrieved only once.

**Request:**
```json
{
  "job_id": "uuid",
  "resume_id": "uuid",     // optional — defaults to your active resume
  "generate_pdf": false    // optional — render a PDF resume and upload to storage
}
```

**Response `200`:**
```json
{
  "application_id": "uuid",
  "fit_score": 82,
  "strengths": ["..."],
  "gaps": ["..."],
  "distilled_jd": {
    "role_title": "Software Engineer",
    "company": "Acme",
    "core_competencies": ["Python backend", "REST API design"],
    "preferred_skills": ["Docker", "Kubernetes"],
    "tone": "startup",
    "seniority_signal": "mid-level"
  },
  "rewritten_resume": {
    "skills": { "Languages": ["Python", "Go"] },
    "experience": [
      {
        "title": "Backend Engineer",
        "bullets": [
          { "original": "Built APIs.", "tailored": "Engineered REST APIs serving 10M req/day." }
        ]
      }
    ],
    "projects": [],
    "education": []
  },
  "summary_text": "Results-driven backend engineer with 5+ years building...",
  "cover_letter": "Dear Hiring Manager,\n\nI was excited to see...",
  "hook_project_id": "uuid",      // null if no projects matched
  "pdf_url": null,                // populated when generate_pdf: true
  "section_order_suggestion": null
}
```

---

## Applications

### `GET /api/v1/applications`

List all applications for the current user.

**Query params:**

| Param | Values | Description |
|-------|--------|-------------|
| `status` | see below | Filter by status (omit for all) |

**Response `200`:** array of application objects

---

### `PATCH /api/v1/applications/{application_id}/status`

Update the status of an application.

**Request:**
```json
{ "status": "applied" }
```

Valid statuses: `not_applied`, `applied`, `interviewing`, `offered`, `rejected`, `withdrawn`

**Response `200`:** updated application object

**Response `404`:** application not found or belongs to another user

---

## Typical workflow

```
1. POST /api/v1/resumes/upload          — upload your resume PDF
2. POST /api/v1/projects  (×N)          — add portfolio projects
3. POST /api/v1/jobs/ingest             — paste a LinkedIn job URL
   or POST /api/v1/jobs/manual          — paste from any other source
4. POST /api/v1/tailor/qualify          — fast fit score to filter the job
5. POST /api/v1/tailor/full             — full pipeline: rewritten resume + cover letter
6. PATCH /api/v1/applications/{id}/status — track your application
```

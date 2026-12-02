# Job Autopilot

Job Autopilot takes the grind out of a job search. It scrapes new job postings, uses Gemini AI to score each one against your resume, and writes the jobs that fit into a Google Sheet so you can track your applications in one place. The most complete version searches a fixed list of target companies twice a day, drops obvious mismatches before Gemini sees them, posts each run's matches to Discord, and also reads your Gmail inbox to update each application's status as replies come in (rejections, online assessments, interviews, offers).

The application code lives on the branches below. Each one takes a different approach, so pick the one that fits your setup. `main` holds this overview and the shared GitHub Actions workflows:

- **Scrape LinkedIn Companies** (`scrape_linkedin.yml`): runs the company-track scraper from `feat/linkedin-company-search` twice a day, at 19:20 and 00:20 UTC (12:20 and 17:20 Pacific in summer). It can also be started by hand.
- **Run Job Scraper** (`dispatch.yml`): run a scraper branch on demand from the GitHub UI or mobile app. Defaults to `feat/linkedin-company-search`. See [`dispatch/README.md`](dispatch/README.md).
- **Check Application Email** (`check_email.yml`): runs the inbox checker from `feat/linkedin-company-search`. Its daily schedule is commented out because the check now runs as a Claude scheduled task; it can still be started by hand. Uncomment the `schedule:` block to run it daily from GitHub again.
- **CI** (`ci.yml`): a Python syntax check on pull requests to `main`.

GitHub only schedules workflows from the default branch, which is why they live here rather than on the code branches.

Each branch has its own README with full setup steps.

---

## Branches

### [`feat/linkedin-company-search`](../../tree/feat/linkedin-company-search) *(recommended)*

The most complete, actively developed version, and the default target of every workflow. Instead of one keyword search, it searches LinkedIn for a list of target companies grouped into tracks (each with its own role keywords), in several metros by LinkedIn geo ID plus US remote. It can also scrape [hiring.cafe](https://hiring.cafe) (no authentication) with the `SCRAPER` setting. A second script, `check_email.py`, classifies recruiting emails and updates the Application Status of the matching row in your sheet.

**Pros**
- Company tracks: one search per track per location, with a per-company count in the log so a company that returns nothing stands out
- A free prefilter before Gemini: drops senior/lead/manager/intern titles, roles requiring 3+ years, 2026+ new-grad-only roles and clearance roles, and merges a job posted once per city
- Dedup across every tab in the sheet, not just today's
- Discord job digest per track after every run, with a heartbeat on quiet runs and a warning when the scrape errored or Gemini was overloaded
- Email status tracking: rejections, OAs, interviews and offers are written to the sheet automatically, and a row's status only ever moves forward
- Gemini key rotation and a fallback model on overload; rejected jobs are logged with their score and main gap
- Company blocklist (`BLOCKED_COMPANIES`) and a Score column (J) that the sheet is sorted and highlighted by
- Offline tests for the prefilter, track searches, qualifier, Discord digest and email pipeline

**Cons**
- The most setup: Gmail OAuth credentials and Discord webhooks are needed for the email tracker and job digests
- LinkedIn search relies on cookies that expire every few weeks
- Track, location and prefilter settings live in two places (`config.py` and `scrape_linkedin.yml` on `main`) and must be kept in sync
- hiring.cafe only has 4 coarse seniority buckets, so experience level filtering there is approximate

---

### [`legacy-scraper`](../../tree/legacy-scraper)

The original single-purpose CLI pipeline: scrape LinkedIn, score each job with Gemini, and write the jobs that pass to the sheet. The FastAPI experiment was removed from this branch and its files moved back to the project root.

**Pros**
- Small and easy to follow: one `main.py` and a few modules
- Includes the company blocklist, Gemini's fit analysis in the Notes column, and sorting by score
- Includes a Gemini 503 fallback that writes the prompts to the workflow run summary so no run is wasted

**Cons**
- LinkedIn only, a single keyword search, and it needs browser cookies
- No prefilter, email tracking or notifications
- Not actively developed; new features land on `feat/linkedin-company-search`

---

### [`feature/jobspy`](../../tree/feature/jobspy)

Uses the [`python-jobspy`](https://github.com/Bunsly/JobSpy) library to scrape multiple job boards at once.

**Pros**
- Multi-site: LinkedIn, Indeed, Glassdoor, ZipRecruiter and Google Jobs in a single run
- No cookie management and no manual browser steps
- More stable long-term (a maintained open-source library with community support)
- Creates the sheet tab automatically, copying the template's formatting

**Cons**
- LinkedIn scraping is unauthenticated and subject to rate limiting / blocks
- May require proxies to reliably scrape LinkedIn at scale
- Job descriptions may be incomplete on some sites
- Experience level filtering is LinkedIn-only; jobs from other sites always pass that filter
- No longer actively developed

---

### [`feature/local-app`](../../tree/feature/local-app)

An experimental rewrite as a local web app: a FastAPI backend with a SQLite database and a Streamlit UI. On top of scraping and qualifying, it generates a tailored resume summary, fit score and cover letter for any stored job, and tracks each application's status in the app.

**Pros**
- Tailored resumes (rendered to PDF with LaTeX) and cover letters that weave in your best-matching project
- REST API with interactive docs, plus a Streamlit UI over every feature
- Stores every scraped job locally; only jobs above `MIN_FIT_SCORE` are pushed to the sheet
- Resume versioning and application status tracking built in
- Has a pytest suite

**Cons**
- Heavier setup: needs a running API server, `pdflatex`, and more configuration
- Runs locally only; it isn't wired into the GitHub Actions workflows
- LinkedIn only, with cookie auth
- Experimental: a work in progress towards a larger multi-user platform

---

### [`feature/resume-tailoring`](../../tree/feature/resume-tailoring)

Parked work from March 2026: an early "v2" multi-tenant FastAPI backend on Supabase with pgvector. It embeds your resume by section for semantic retrieval, distills each job description, rewrites your resume bullets to match it, reorders your skills, and generates a tailored summary, cover letter and PDF. The original CLI pipeline sits in `legacy/` on this branch.

**Pros**
- The most thorough tailoring pipeline: JD distiller, bullet rewriter, skills reorder and resume formatter, none of which exist on other branches
- `POST /tailor/qualify` for a quick fit score, `POST /tailor/full` for the whole rewrite
- Multi-tenant from the start, with Supabase auth and row-level security
- Has a pytest suite and an API reference (`docs/API.md`)

**Cons**
- Needs a Supabase project with pgvector, plus more configuration than any other branch
- Not wired into the GitHub Actions workflows or the Google Sheet tracker
- Unfinished and not developed since March 2026; `feature/local-app` took the local-app direction instead

---

## Which should I use?

| | `feat/linkedin-company-search` | `legacy-scraper` | `feature/jobspy` | `feature/local-app` | `feature/resume-tailoring` |
|---|---|---|---|---|---|
| Sources | LinkedIn company tracks or hiring.cafe | LinkedIn only | LinkedIn + Indeed + Glassdoor + more | LinkedIn only | LinkedIn URL or manual entry |
| Auth | Cookies (LinkedIn) / none (hiring.cafe) | Browser cookies | None (unauthenticated) | Browser cookies | Browser cookies + Supabase |
| Rate limits | Rarely hit | Rarely hit | Common on LinkedIn | Rarely hit | Rarely hit |
| Prefilter before Gemini | Yes | No | No | No | No |
| Email status tracking | Yes (+ Discord) | No | No | In-app, manual | In-app, manual |
| Discord job digests | Yes | No | No | No | No |
| Resume / cover letter tailoring | No | No | No | Yes | Yes (deepest) |
| Interface | CLI + GitHub Actions | CLI + GitHub Actions | CLI | FastAPI + Streamlit | FastAPI |
| Setup effort | High | Medium | Low | High | Highest |
| Status | Active | Stable, no new features | Inactive | Experimental | Parked |

**Use `feat/linkedin-company-search`** for most setups. It's the most complete version, runs on a schedule from GitHub Actions, and keeps your sheet up to date from your inbox.

**Use `legacy-scraper`** if you just want the simple LinkedIn → Gemini → Sheet pipeline without company tracks or the email tracker.

**Use `feature/jobspy`** if you want to cast a wider net across multiple job boards and don't mind possible rate limiting.

**Use `feature/local-app`** if you want tailored resumes and cover letters and are happy running a local server.

`feature/resume-tailoring` is kept for reference: its tailoring services are the starting point if that work is picked up again.

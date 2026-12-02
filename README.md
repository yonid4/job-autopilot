# Job Autopilot

Automatically scrapes job postings, filters them against your resume using Gemini AI, and writes qualifying jobs to a Google Sheet for tracking. A second pass reads your inbox and keeps the sheet up to date as replies come in — marking rejections, assessments, interviews and offers, and pinging Discord about the good news.

## How It Works

1. **Scrapes** job listings from your chosen source — LinkedIn (cookie-based auth via the `linkedin-api` library) or [hiring.cafe](https://hiringcafe.com) (no authentication required). Select one with the `SCRAPER` config variable. On LinkedIn, it runs one search per [company track](#linkedin-company-tracks) per location: a fixed list of target companies and role keywords, searched in each metro and in US remote.
2. **Skips** jobs already in any tab of your sheet and jobs from blocked companies
3. **Prefilters** the rest with free rules before anything is sent to Gemini: senior, lead, manager and intern titles are dropped from the search results, then descriptions that require 3+ years, target only 2026-or-later graduates, or need a security clearance (see [Prefilter](#prefilter)). The same job posted once per city is merged into one.
4. **Parses** your resume PDF using Gemini to extract structured data (cached as `resume.json`)
5. **Qualifies** each job by scoring resume-to-job fit with Gemini AI — only jobs scoring ≥ 80/100 pass. The score goes in the Score column and Gemini's reasoning and matching strengths go in Notes. Rejected jobs are logged with their score and the main gap. If the primary model is overloaded, the batch is retried on `GEMINI_FALLBACK_MODEL`.
6. **Writes** new qualifying jobs to your Google Sheet
7. **Sorts** the tab by Score, highest first, and highlights rows scoring ≥ 90 in light green
8. **Notifies** a Discord channel per track with a digest of the jobs it added, or a heartbeat when there were none. Scrape errors and Gemini overloads are called out in the digest, so a quiet run that's actually broken doesn't look like a quiet day.

And separately, as its own run (`check_email.py`):

1. **Reads** recent mail from your Gmail inbox
2. **Classifies** each message — rejection, online assessment, interview, offer, acknowledgement, or noise
3. **Matches** it to the application it's about, across every tab in your sheet
4. **Marks** the row's Application Status and records what the email said
5. **Notifies** you on Discord when the news is good

See [Email status tracking](#email-status-tracking) below.

## Prerequisites

- Python 3.10+ (3.11 recommended; if using pyenv: `pyenv local 3.11.14`)
- A [Google Cloud Service Account](https://console.cloud.google.com/) with the Sheets API enabled
- A [Gemini API key](https://aistudio.google.com/app/apikey)
- A Google Sheet set up with the column layout described below
- LinkedIn account cookies (`li_at` and `JSESSIONID`) — only required for the LinkedIn scraper (see below)

## Setup

### 1. Clone and install dependencies

```bash
git clone https://github.com/yonid4/job-autopilot.git
cd job-autopilot
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure environment variables

Copy the example and fill it in:

```bash
cp .env.example .env
```

The scraper needs these:

```env
GEMINI_API_KEY=your_gemini_api_key_here
GOOGLE_SHEET_ID=your_google_sheet_id_here
GOOGLE_CREDENTIALS_PATH=credentials/service_account.json
LINKEDIN_LI_AT=your_li_at_cookie_value
LINKEDIN_JSESSIONID=your_jsessionid_cookie_value
```

- **`GEMINI_API_KEY`** — from [Google AI Studio](https://aistudio.google.com/app/apikey)
- **`GEMINI_API_KEYS`** *(optional)* — a comma-separated pool of keys; when one hits its quota the next is used
- **`GOOGLE_SHEET_ID`** — the long ID in your Google Sheet URL: `https://docs.google.com/spreadsheets/d/<SHEET_ID>/edit`
- **`GOOGLE_CREDENTIALS_PATH`** — path to your service account JSON key file (see step 3)
- **`LINKEDIN_LI_AT`** — your LinkedIn `li_at` session cookie (see "Getting LinkedIn Cookies" below)
- **`LINKEDIN_JSESSIONID`** — your LinkedIn `JSESSIONID` cookie (see "Getting LinkedIn Cookies" below)

- **`DISCORD_WEBHOOK_URL_STARTUP`** *(optional)* — the Discord webhook the company-track job
  digests are posted to (both tracks share it). Unset = no job notifications.

`.env.example` also lists the Gmail and Discord variables the email checker uses — see
[Email status tracking](#email-status-tracking).

### 3. Getting LinkedIn Cookies

> Only needed if you use the LinkedIn scraper (`SCRAPER = "linkedin"`). The hiring.cafe scraper requires no authentication — you can skip this step.

The LinkedIn scraper authenticates using session cookies from your browser.

1. Log into [linkedin.com](https://www.linkedin.com) in your browser
2. Open DevTools (`F12` or `Cmd+Option+I`)
3. Go to **Application** > **Storage** > **Cookies** > `https://www.linkedin.com`
4. Find and copy the values for:
   - `li_at` — set as `LINKEDIN_LI_AT` in your `.env`
   - `JSESSIONID` — set as `LINKEDIN_JSESSIONID` in your `.env` (include the surrounding quotes if present)

> **Note:** These cookies expire periodically (typically every few weeks). If the scraper stops returning results or throws auth errors, repeat the steps above to refresh them.

### 4. Set up Google Sheets access

1. Go to [Google Cloud Console](https://console.cloud.google.com/) → Create or select a project
2. Enable the **Google Sheets API**
3. Create a **Service Account** (IAM & Admin → Service Accounts → Create)
4. Generate a JSON key for the service account and save it to `credentials/service_account.json`
5. Share your Google Sheet with the service account's email address (give it **Editor** access)

### 5. Set up your Google Sheet

Make a copy of the [Google Sheet template](https://docs.google.com/spreadsheets/d/1nq5tb-i-zVW7ZBCcT3GLHhX8smXZALLcC_kScNswNAQ/copy) (File → Make a copy). It already has the correct tab name and column layout.

The sheet has a tab named `"Tracking Template"` with these columns:

| A | B | C | D | E | F | G | H | I | J |
|---|---|---|---|---|---|---|---|---|---|
| Company Name | Application Status | Title | Description | Link to Job Req | Notes | Rejection Reason | Salary | Date Submitted | Score |

Row 1 is the header row. The script writes into the first blank row in column A, preserving any existing formatting.

If the tab named by `SHEET_TAB_NAME` doesn't exist yet, the scraper creates it by copying the
template (header only), so you can point each run at a fresh tab.

### 6. Add your resume

Place your resume as `resume.pdf` in the project root. On first run, Gemini parses it and caches the result as `resume.json`. Subsequent runs use the cache.

To re-parse your resume (e.g., after updating it), delete `resume.json`.

## Configuration

Copy the example config and edit it:

```bash
cp config.example.py config.py
```

Edit `config.py` to customize your search (`config.py` is gitignored — each user keeps their own):

```python
SCRAPER = "linkedin"         # which scraper to run: "linkedin" or "hiringcafe"

SEARCH_TERM = "Software Development"
LOCATION = "San Francisco, CA"
RESULTS_WANTED = 20          # max jobs to add per run
HOURS_OLD = 2                # only jobs posted in the last N hours (None = no limit)

# Companies to skip entirely (case-insensitive)
BLOCKED_COMPANIES = ["Revature", "Epic"]

IS_REMOTE = False
JOB_TYPE = "fulltime"        # "fulltime", "parttime", "internship", "contract", or None
EXPERIENCE_LEVEL = "entry level"  # None = all levels
# Note: hiring.cafe exposes only 4 coarse seniority buckets, so finer levels map to the nearest.

SHEET_TAB_NAME = "Tracking Template"
STATUS_ON_SCRAPE = "Have Not Applied"

# LinkedIn credentials are read from .env — only needed when SCRAPER = "linkedin"
```

`SCRAPER` can also be overridden at runtime via the `SCRAPER` environment variable
(e.g. `SCRAPER=hiringcafe python3 main.py`), which takes precedence over the value
in `config.py`. `BLOCKED_COMPANIES` can likewise be extended via the
`BLOCKED_COMPANIES` env var (comma-separated, e.g. `BLOCKED_COMPANIES="Google,Meta"`).

### LinkedIn company tracks

With `SCRAPER = "linkedin"`, `LINKEDIN_COMPANY_TRACKS` replaces the single
`SEARCH_TERM` / `LOCATION` search. Each track is a set of companies and the role keywords to
search them for, and it's searched once in every entry of `LINKEDIN_LOCATIONS`:

```python
LINKEDIN_COMPANY_TRACKS = {
    "A": {
        "companies": {"Bright Data": "4000016", "Deloitte": "1038", "Slalom": "166000"},
        "keywords": "solutions engineer OR forward deployed OR implementation engineer"
                    " OR integration engineer OR software engineer",
    },
    "B": { ... },
}
LINKEDIN_LOCATIONS = [
    {"name": "San Francisco Bay Area", "geo_id": "90000084", "remote": False},
    ...
    {"name": "United States", "geo_id": "103644278", "remote": True},
]
DISTANCE = 25   # miles around each metro; remote searches ignore it
```

- **Company IDs** are the numeric IDs LinkedIn's company filter uses, not names.
- **Keywords** must stay plain `a OR b`. LinkedIn returns nothing for parentheses or several
  quoted phrases, and ignores `NOT`; the title prefilter does that job instead.
- **`geo_id`** is LinkedIn's location ID. A location name on its own is ignored by the search.
- Leave `LINKEDIN_COMPANY_TRACKS` empty to fall back to the single `SEARCH_TERM` / `LOCATION`
  search.

The log shows, per track and location, how many results LinkedIn reported, how many were kept,
and a count per company, so a company whose ID returns nothing stands out. If LinkedIn reports
postings but none of them can be read, the run records it as an error, which also shows in the
Discord digest. A search that stalls times out after 30 seconds and is retried once.

### Prefilter

`prefilter.py` drops jobs with free rules before the paid Gemini call. All of its settings are
in `config.py`:

| Setting | What it does |
|---|---|
| `EXCLUDE_TITLE_TERMS` | Titles containing any of these whole words (senior, staff, lead, manager, intern…) are dropped before the description is even fetched |
| `IC_TITLE_PHRASES` | Standard titles that would otherwise trip the list above, e.g. "Member of Technical Staff" |
| `MAX_REQUIRED_YEARS` | Drop when the description *requires* this many years or more (default 3, so "2+" passes). Sentences with a `PREFERRED_MARKERS` word don't count |
| `GRAD_YEAR_CUTOFF` | Drop when every graduation year the description names is this year or later (default 2026) |
| `CLEARANCE_TERMS` | Drop roles that need a security clearance. `CLEARANCE_NEGATIONS` ("no clearance required") are removed first |

Each dropped job is logged with the rule that dropped it. After the prefilter, the same job posted
once per city (same company, title and description) is merged and sent to Gemini once.

> **Keep these in sync with the workflow.** The scheduled GitHub Actions run writes its own
> `config.py` from `.github/workflows/scrape_linkedin.yml` on `main`, so changes to the tracks,
> locations or prefilter lists in your local `config.py` don't reach it on their own.

## Running

```bash
source .venv/bin/activate
python3 main.py                      # uses SCRAPER from config.py
SCRAPER=hiringcafe python3 main.py   # override the scraper for this run
```

`main.py` runs the scraper named by `SCRAPER` (the `SCRAPER` env var wins over `config.py`).
Output will show scraped jobs, any errors, Gemini's progress batch by batch, and a summary of how
many were added vs. skipped as duplicates.

If Gemini is overloaded (503) for a batch, those jobs aren't dropped silently: the prompt for each
failed batch is written to the GitHub Actions run summary (or printed, when run locally), so you
can paste it into [Gemini](https://gemini.google.com) by hand.

### Running on a schedule

- **Locally:** `python3 scheduler.py` runs `main.py` every `HOURS_OLD` hours between 5am and 6pm
  Pacific.
- **GitHub Actions, scheduled:** the **Scrape LinkedIn Companies** workflow
  (`.github/workflows/scrape_linkedin.yml` on `main`) runs the company tracks twice a day, at
  19:20 and 00:20 UTC (12:20 and 17:20 Pacific in summer, an hour earlier in winter). It checks
  out `feat/linkedin-company-search`, writes its own `config.py`, and looks back 28 hours, so a
  late or skipped run is covered by the next one. Runs never overlap. You can also start it by
  hand with a branch, `HOURS_OLD` and tab name. Secrets: `SPREAD_SHEET_ID`, `GOOGLE_SHEETS_CREDS`,
  `RESUME_JSON`, `GEMINI_API_KEY` and/or `GEMINI_API_KEYS`, `LINKEDIN_LI_AT`,
  `LINKEDIN_JSESSIONID`, plus optional `BLOCKED_COMPANIES` and `DISCORD_WEBHOOK_URL_STARTUP`.
- **GitHub Actions, on demand:** the **Run Job Scraper** workflow (`.github/workflows/dispatch.yml` on the
  default branch) is started by hand from the Actions tab. It writes its own `config.py`, so the
  search settings live in the workflow file. Its inputs pick the code branch, scraper,
  `HOURS_OLD`, `RESULTS_WANTED`, and the tab to write to (default: today's Pacific date, e.g.
  `Jun 24`, created from the template if needed). It needs these secrets: `SPREAD_SHEET_ID`,
  `GOOGLE_SHEETS_CREDS` (the service account JSON), `RESUME_JSON` (the contents of your
  `resume.json`), `GEMINI_API_KEY` and/or `GEMINI_API_KEYS`, plus `LINKEDIN_LI_AT` and
  `LINKEDIN_JSESSIONID` for the LinkedIn scraper. `PROXIES` is optional.

## Email status tracking

`check_email.py` reads your inbox, works out what each recruiting email is saying, finds the
application it belongs to, and updates the sheet. Positive news also goes to Discord, with a
link that opens the email in Gmail. When the email can't be tied to a row, the notification
uses the company and role the email itself names.

Each line of the run log ends with who decided that email — `[rules]`, or `[gemini: <reason>]`
when it was sent to Gemini.

### What it writes

| Email says | Application Status becomes | Where the detail goes |
|---|---|---|
| Rejection | `Rejected` | Rejection Reason (column G) |
| Online assessment / coding challenge | `OA` | Notes (column F) |
| Interview invite or scheduling | `Interviewing` | Notes (column F) |
| Offer | `Offer Extended - In Progress` | Notes (column F) |
| "We received your application" | `Submitted - Pending Response` | Notes (column F) |
| Job alerts, newsletters, anything else | unchanged | — |

Each note is stamped with the email's date, e.g.
`[2026-09-22] Online assessment: Next step — your HackerRank assessment`. The existing cell
contents are kept underneath, so the Gemini fit analysis already in Notes isn't lost.

A row only ever moves **forward**: `Have Not Applied` → `Submitted - Pending Response` → `OA` →
`Interviewing` → `Offer Extended - In Progress`, with `Rejected` landing from anywhere. A late
auto-reply can't knock a row back from `Interviewing`. `Sent Follow Up Email`, `Re-Applied With
Updated Resume` and `Ghosted` sit level with `Submitted - Pending Response`: real news moves them
on, an auto-reply doesn't.

Rows you've closed out yourself — `Not For Me`, `Offer Extended - Did Not Accept`,
`Rescinded Application (Self) / Decided not a good fit`, `Job Rec Removed/Deactivated`, `N/A` —
are never overwritten, and neither is any status the checker doesn't recognise. Good news for
those still reaches Discord. If your sheet has statuses the checker has no rule for, the run log
lists them at the start.

Column I (Date Submitted) is never touched — it records when *you* applied, not when they replied.

Because the scraper writes a new tab per run, the checker scans **every** tracking tab in the
spreadsheet (any tab whose first header cell is "Company Name"), not just today's.

### How it decides

A weighted phrase matcher handles most recruiting mail on its own — the wording is formulaic, and
it costs nothing. Only genuinely unclear mail goes to Gemini, batched, with a shortlist of your
open applications so it can pick the role as well as the category. Email that matches none of your
applications and reads like nothing in particular never reaches Gemini at all.

Gemini is optional here. With no key set, or when it's overloaded, the rule verdict stands and
anything below `EMAIL_MIN_CONFIDENCE` (default 0.6) is reported but not acted on.

Work already done is tracked by a Gmail label (`Job Autopilot/Processed`, created on first run),
so re-running never double-writes a row or repeats a notification.

### Setup

**1. Gmail access.** The service account used for Sheets can't read a personal mailbox, so this
uses your own OAuth credentials.

1. In [Google Cloud Console](https://console.cloud.google.com/), enable the **Gmail API** on the
   same project as your Sheets credentials
2. **APIs & Services → Credentials → Create Credentials → OAuth client ID → Desktop app**
3. Download the JSON and save it as `gmail_client_secret.json` in the project root
4. Authorize once:

```bash
python3 gmail_service.py
```

That opens a browser, saves `gmail_token.json` locally, and prints the three values to paste into
GitHub Actions secrets. The scope requested is `gmail.modify` — read messages and change their
labels. It cannot send or delete mail.

**2. Discord notifications.** In your Discord server, open the notifications channel →
**Edit Channel → Integrations → Webhooks → New Webhook → Copy Webhook URL**, and set it as
`DISCORD_WEBHOOK_URL`. Optionally set `DISCORD_MENTION` to `<@your-user-id>` so pings reach your
phone. With no webhook set, the checker still updates the sheet and just skips notifying.

**3. Check the status strings.** `STATUS_APPLIED`, `STATUS_ASSESSMENT`, `STATUS_INTERVIEW`,
`STATUS_OFFER` and `STATUS_REJECTED` in `config.py` must match your sheet's Application Status
dropdown exactly, or Sheets will flag the cells as invalid entries. The defaults match the tracking
template. `STATUS_WAITING` and `STATUS_FINAL` list the dropdown's other options, so the checker
knows which to move on from and which to leave alone.

### Running

```bash
EMAIL_DRY_RUN=1 python3 check_email.py   # print the plan, write nothing — do this first
python3 check_email.py                   # for real
```

A dry run leaves Gmail untouched too, so you can repeat it until the plan looks right.

The daily inbox check now runs as a Claude scheduled task, so the **Check Application Email**
workflow (`.github/workflows/check_email.yml` on `main`) has its schedule commented out. You can
still start it by hand from the Actions tab with a branch, lookback window and dry-run toggle; it
checks the code out from `feat/linkedin-company-search` by default. To schedule it on GitHub
again, uncomment the `schedule:` block in the copy on `main` (GitHub only schedules workflows
from the default branch). It needs these secrets: `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`,
`GMAIL_REFRESH_TOKEN`, `DISCORD_WEBHOOK_URL`, plus the `SPREAD_SHEET_ID`, `GOOGLE_SHEETS_CREDS`
and `GEMINI_API_KEY(S)` the scraper already uses. `DISCORD_MENTION` is read from a repository
*variable* rather than a secret.

## Tests

```bash
python3 test_email_tracker.py
```

Runs offline against fixtures — no Gmail, Sheets, Gemini or credentials needed. Covers the
classifier, the email-to-row matcher and the status ladder.

```bash
python3 test_hiringcafe.py
```

A smoke test for the hiring.cafe scraper. It calls the real hiring.cafe API with your
`config.py` filters, with a smaller result limit, and prints what came back.

```bash
pytest test_prefilter.py test_merge_postings.py test_linkedin_tracks.py \
       test_qualifier_logging.py test_discord_jobs.py
```

Unit tests with no network access: LinkedIn, Gemini and the Discord webhook are stubbed.

| File | Covers |
|---|---|
| `test_prefilter.py` | Title, years, graduation-year and clearance rules |
| `test_merge_postings.py` | Merging the same job posted once per city |
| `test_linkedin_tracks.py` | Per-company tallies and error reporting in the track searches |
| `test_qualifier_logging.py` | Matching Gemini results to jobs, re-sending unscored ones, rejection logging |
| `test_discord_jobs.py` | The per-track Discord job digest and heartbeat |

## Project Structure

```
job-autopilot/
├── main.py              # Entry point — selects scraper and orchestrates the pipeline
├── scheduler.py         # Runs main.py every HOURS_OLD hours, 5am–6pm Pacific
├── linkedin_service.py  # LinkedIn company-track and single searches (cookie auth)
├── hiringcafe_service.py # Fetches jobs from hiring.cafe (no auth)
├── prefilter.py         # Free title/description rules and same-posting merge before Gemini
├── qualifiar.py         # Gemini AI resume-to-job scoring
├── resume_processor.py  # PDF parsing and resume caching
├── sheets.py            # Google Sheets read/write, tab creation, sorting, highlighting
├── job_model.py         # Job and tracking-row data models
├── check_email.py       # Entry point — inbox -> sheet status + Discord
├── gmail_service.py     # Gmail OAuth, fetching, processed-label bookkeeping
├── email_classifier.py  # Phrase rules, with Gemini for the unclear ones
├── email_model.py       # Email and verdict data models
├── application_matcher.py # Works out which sheet row an email is about
├── application_status.py  # Status names and the forward-only status ladder
├── discord_notifier.py  # Webhook notifications: good news and per-track job digests
├── gemini_client.py     # Shared Gemini JSON calls with key rotation
├── test_email_tracker.py # Offline tests for the email pipeline
├── test_hiringcafe.py   # Live smoke test for the hiring.cafe scraper
├── test_*.py            # Offline unit tests: prefilter, merge, tracks, qualifier, Discord
├── config.example.py    # Configuration template
├── config.py            # Your configuration (not committed)
├── .env.example         # Environment variable template
├── requirements.txt
├── .github/workflows/
│   └── check_email.yml  # Copy of the email workflow; the live workflows are on main
├── .env                 # Your secrets (not committed)
├── resume.pdf           # Your resume (not committed)
├── gmail_client_secret.json # Gmail OAuth client (not committed)
├── gmail_token.json     # Gmail OAuth token (not committed)
├── credentials/         # Google service account key (not committed)
└── resume.json          # Cached parsed resume (not committed)
```

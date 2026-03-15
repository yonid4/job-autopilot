from __future__ import annotations

import random
import time
from datetime import datetime, timedelta, timezone

from app.core import database
from app.services.gemini_service import embed_text


# ---------------------------------------------------------------------------
# LinkedIn scraping helpers (adapted from legacy/linkedin_service.py)
# ---------------------------------------------------------------------------

def _build_linkedin_client():
    """Build a LinkedIn API client using cookie auth from settings."""
    from requests.cookies import RequestsCookieJar
    from linkedin_api import Linkedin
    from app.config import settings

    jar = RequestsCookieJar()
    jar.set("li_at", settings.linkedin_li_at, domain=".linkedin.com", path="/")
    jar.set("JSESSIONID", settings.linkedin_jsessionid, domain=".linkedin.com", path="/")
    return Linkedin("", "", cookies=jar)


def _job_id_from_url(url: str) -> str | None:
    """Extract LinkedIn job ID from URL."""
    # e.g. https://www.linkedin.com/jobs/view/1234567890
    parts = url.rstrip("/").split("/")
    for i, part in enumerate(parts):
        if part == "view" and i + 1 < len(parts):
            candidate = parts[i + 1]
            if candidate.isdigit():
                return candidate
    # fallback: last numeric segment
    for part in reversed(parts):
        if part.isdigit():
            return part
    return None


def _parse_company(details: dict) -> str:
    company_details = details.get("companyDetails", {})
    return (
        company_details.get(
            "com.linkedin.voyager.deco.jobs.web.shared.WebCompactJobPostingCompany", {}
        )
        .get("companyResolutionResult", {})
        .get("name")
        or "Unknown"
    )


def _parse_description(details: dict) -> str | None:
    desc = details.get("description", {})
    if isinstance(desc, dict):
        return desc.get("text")
    return str(desc) if desc else None


def _parse_listed_at(details: dict, hours_old_fallback: float | None = None) -> str | None:
    """Parse listedAt (ms epoch) from job details into an ISO timestamp.

    If LinkedIn does not return a value and hours_old_fallback is provided,
    falls back to now() - hours_old_fallback/2 hours.
    """
    raw = details.get("listedAt")
    if raw:
        try:
            return datetime.fromtimestamp(int(raw) / 1000, tz=timezone.utc).isoformat()
        except (ValueError, TypeError):
            pass
    if hours_old_fallback is not None:
        fallback_dt = datetime.now(timezone.utc) - timedelta(hours=hours_old_fallback / 2)
        return fallback_dt.isoformat()
    return None


def _scrape_linkedin_job(url: str, hours_old: float | None = None) -> dict | None:
    """Scrape a single LinkedIn job by URL. Returns raw job data dict or None."""
    job_id = _job_id_from_url(url)
    if not job_id:
        return None

    try:
        api = _build_linkedin_client()
    except Exception:
        return None

    try:
        time.sleep(random.uniform(1, 3))
        details = api.get_job(job_id)
    except Exception:
        return None

    title = details.get("title", "Unknown")
    company = _parse_company(details)
    description = _parse_description(details)
    listed_at = _parse_listed_at(details, hours_old_fallback=hours_old)

    return {
        "url": url,
        "title": title,
        "company": company,
        "description": description[:10000] if description else None,
        "listed_at": listed_at,
    }


# ---------------------------------------------------------------------------
# Dedup check
# ---------------------------------------------------------------------------

def _find_existing_job(url: str, title: str | None = None, company: str | None = None) -> dict | None:
    """Check for existing job by URL first, then title+company."""
    existing = database.find_job_by_url(url)
    if existing:
        return existing
    if title and company:
        return database.find_job_by_title_company(title, company)
    return None


# ---------------------------------------------------------------------------
# Public service functions
# ---------------------------------------------------------------------------

def ingest_job_by_url(url: str, hours_old: float | None = None) -> tuple[dict, bool]:
    """Ingest a job by LinkedIn URL.

    Returns (job_row, is_new). Scrapes only if not already in DB.
    Raises ValueError if scraping fails and job not in DB.
    hours_old is used to compute listed_at fallback when LinkedIn omits it.
    """
    existing = database.find_job_by_url(url)
    if existing:
        return existing, False

    scraped = _scrape_linkedin_job(url, hours_old=hours_old)
    if not scraped:
        raise ValueError(f"Could not scrape job at URL: {url}")

    return _store_job(scraped), True


def ingest_job_manual(url: str, title: str, company: str, description: str | None = None,
                      salary: str | None = None, job_level: str | None = None,
                      listed_at: datetime | None = None) -> tuple[dict, bool]:
    """Ingest a manually provided job (no scraping needed).

    Returns (job_row, is_new).
    listed_at is an ISO 8601 timestamp of when the job was originally posted.
    """
    existing = _find_existing_job(url, title, company)
    if existing:
        return existing, False

    data = {
        "url": url,
        "title": title,
        "company": company,
        "description": description,
        "salary": salary,
        "job_level": job_level,
        "listed_at": listed_at,
    }
    return _store_job(data), True


def _store_job(data: dict) -> dict:
    """Embed the job description and upsert into the jobs table."""
    description = data.get("description") or ""
    if description:
        embed_input = f"{data.get('title', '')} at {data.get('company', '')}\n\n{description}"
        embedding = embed_text(embed_input)
        data["embedding"] = embedding

    return database.upsert_job(data)


def list_jobs(limit: int = 50, hours_old: float | None = None) -> list[dict]:
    """Return recently ingested jobs (shared across all users).

    If hours_old is provided, only return jobs whose listed_at is within that window.
    Jobs with a NULL listed_at are excluded when hours_old is set.
    """
    query = (
        database.get_client()
        .table("jobs")
        .select("id, url, title, company, description, salary, job_level, listed_at, created_at")
        .order("listed_at", desc=True)
        .limit(limit)
    )
    if hours_old is not None:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours_old)).isoformat()
        query = query.gte("listed_at", cutoff)
    result = query.execute()
    return result.data


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------

def create_project(user_id: str, name: str, description: str,
                   technologies: list[str], url: str | None) -> dict:
    """Embed and store a user project."""
    embed_input = f"{name}\n{description}\nTechnologies: {', '.join(technologies)}"
    embedding = embed_text(embed_input)

    data = {
        "user_id": user_id,
        "name": name,
        "description": description,
        "technologies": technologies,
        "url": url,
        "embedding": embedding,
    }
    return database.insert_project(data)


def list_projects(user_id: str) -> list[dict]:
    """Return all projects for a user."""
    return database.get_projects(user_id)

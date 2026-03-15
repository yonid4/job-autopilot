from __future__ import annotations

from app.core import database
from app.services.bullet_rewriter import rewrite_resume
from app.services.gemini_service import (
    embed_query,
    generate_cover_letter,
    generate_summary,
    qualify_job,
)
from app.services.jd_distiller import distill_jd
from app.utils.skills_reorder import reorder_skills


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _resolve_job(job_id: str) -> dict:
    job = database.get_job_by_id(job_id)
    if not job:
        raise ValueError(f"Job not found: {job_id}")
    return job


def _resolve_resume(user_id: str, resume_id: str | None) -> dict:
    if resume_id:
        resume = database.get_resume_by_id(resume_id)
        if not resume:
            raise ValueError(f"Resume not found: {resume_id}")
        if resume["user_id"] != user_id:
            raise ValueError("Resume does not belong to this user")
        return resume
    resume = database.get_active_resume(user_id)
    if not resume:
        raise ValueError("No active resume found for this user")
    return resume


def _fetch_resume_chunks(user_id: str, resume_id: str, jd_embedding: list[float]) -> list[str]:
    rows = database.match_resume_chunks(
        user_id=user_id,
        resume_id=resume_id,
        embedding=jd_embedding,
        limit=10,
    )
    return [r["content"] for r in rows]


def _build_hook_text(hook_project: dict | None) -> str | None:
    if not hook_project:
        return None
    techs = ", ".join(hook_project.get("technologies") or [])
    text = f"{hook_project['name']}: {hook_project['description']}"
    return text + (f" ({techs})" if techs else "")


# ---------------------------------------------------------------------------
# Shared pipeline
# ---------------------------------------------------------------------------

def _run_pipeline(
    user_id: str,
    job_id: str,
    resume_id: str | None = None,
    qualify_only: bool = False,
    generate_pdf: bool = False,
) -> dict:
    # 1. Resolve job + resume
    job = _resolve_job(job_id)
    resume = _resolve_resume(user_id, resume_id)

    job_description = job.get("description") or ""
    job_title = job.get("title", "")
    company = job.get("company", "")

    # 2. Distill JD
    distilled = distill_jd(job_description)

    # 3. Embed JD, fetch resume chunks
    jd_text = f"{job_title} at {company}\n\n{job_description}"
    jd_embedding = embed_query(jd_text)
    resume_chunks = _fetch_resume_chunks(user_id, resume["id"], jd_embedding)

    # 4. Qualify
    qualify_result = qualify_job(resume_chunks, job_description, distilled_jd=distilled)
    fit_score: int = qualify_result["score"]
    strengths: list[str] = qualify_result["strengths"]
    gaps: list[str] = qualify_result["gaps"]

    # 5. qualify_only → upsert + return early
    if qualify_only:
        app_row = database.upsert_application({
            "user_id": user_id,
            "job_id": job_id,
            "resume_id": resume["id"],
            "fit_score": fit_score,
            "strengths": strengths,
            "gaps": gaps,
            "status": "not_applied",
        })
        return {
            "application_id": app_row["id"],
            "fit_score": fit_score,
            "strengths": strengths,
            "gaps": gaps,
        }

    # 6. Rewrite bullets
    parsed_json = resume.get("parsed_json") or {}
    rewritten = rewrite_resume(parsed_json, distilled)

    # 7. Reorder skills
    jd_keywords = distilled.get("core_competencies", []) + distilled.get("preferred_skills", [])
    rewritten["skills"] = reorder_skills(rewritten.get("skills") or {}, jd_keywords)

    # 8. Hook project
    hook_project = database.match_best_project(user_id=user_id, embedding=jd_embedding)
    hook_project_id: str | None = hook_project["id"] if hook_project else None
    hook_text = _build_hook_text(hook_project)

    # 9. Summary + cover letter (sequential — functions are sync)
    summary_text = generate_summary(
        resume_chunks=resume_chunks,
        job_title=job_title,
        company=company,
        job_description=job_description,
        rewritten_resume=rewritten,
    )

    cover_letter = generate_cover_letter(
        resume_chunks=resume_chunks,
        job_title=job_title,
        company=company,
        job_description=job_description,
        hook_project=hook_text,
        rewritten_resume=rewritten,
        distilled_jd=distilled,
    )

    # 10. PDF generation (opt-in, placeholder — latex rendering in latex_service)
    pdf_url: str | None = None
    if generate_pdf:
        from app.utils.resume_formatter import format_for_latex  # noqa: PLC0415
        from app.services.latex_service import render_and_upload  # noqa: PLC0415
        latex_resume = format_for_latex(rewritten)
        pdf_url = render_and_upload(latex_resume, user_id=user_id, job_id=job_id)

    # 11. Upsert application
    upsert_data: dict = {
        "user_id": user_id,
        "job_id": job_id,
        "resume_id": resume["id"],
        "fit_score": fit_score,
        "strengths": strengths,
        "gaps": gaps,
        "summary_text": summary_text,
        "cover_letter": cover_letter,
        "hook_project_id": hook_project_id,
        "distilled_jd": distilled,
        "rewritten_resume": rewritten,
        "status": "not_applied",
    }
    if pdf_url is not None:
        upsert_data["pdf_url"] = pdf_url

    app_row = database.upsert_application(upsert_data)

    # 12. Return
    result: dict = {
        "application_id": app_row["id"],
        "fit_score": fit_score,
        "strengths": strengths,
        "gaps": gaps,
        "distilled_jd": distilled,
        "rewritten_resume": rewritten,
        "summary_text": summary_text,
        "cover_letter": cover_letter,
        "hook_project_id": hook_project_id,
        "pdf_url": pdf_url,
    }
    return result


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------

def tailor_qualify(
    user_id: str,
    job_id: str,
    resume_id: str | None = None,
) -> dict:
    """Distill JD, score fit, return score + gaps. Fast and cheap.

    Returns dict with: application_id, fit_score, strengths, gaps.
    """
    return _run_pipeline(user_id=user_id, job_id=job_id, resume_id=resume_id, qualify_only=True)


def tailor_full(
    user_id: str,
    job_id: str,
    resume_id: str | None = None,
    generate_pdf: bool = False,
) -> dict:
    """Run the complete tailoring pipeline.

    Returns dict with: application_id, fit_score, strengths, gaps,
    distilled_jd, rewritten_resume, summary_text, cover_letter,
    hook_project_id, pdf_url.
    """
    return _run_pipeline(
        user_id=user_id,
        job_id=job_id,
        resume_id=resume_id,
        qualify_only=False,
        generate_pdf=generate_pdf,
    )

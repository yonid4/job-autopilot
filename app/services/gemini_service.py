from __future__ import annotations

import itertools

from google import genai
from google.genai import types
from google.genai.errors import ClientError
from pydantic import BaseModel, Field

from app.config import settings


# ---------------------------------------------------------------------------
# Client + key rotation
# ---------------------------------------------------------------------------

def _make_cycle() -> itertools.cycle:
    return itertools.cycle(settings.gemini_keys)


_key_cycle = _make_cycle()
_client = genai.Client(api_key=next(_key_cycle))
_EMBEDDING_MODEL = settings.gemini_embedding_model
_GENERATION_MODEL = settings.gemini_generation_model


def _get_client() -> genai.Client:
    return _client


def _rotate_and_get_client() -> genai.Client:
    global _client
    _client = genai.Client(api_key=next(_key_cycle))
    return _client


def generate_with_rotation(model: str, config: types.GenerateContentConfig, contents) -> str:
    """Call generate_content with automatic key rotation on 429.

    `contents` may be a string or a list of Parts (for multimodal calls).
    """
    client = _get_client()
    keys_tried = 0
    total_keys = len(settings.gemini_keys)
    while keys_tried < total_keys:
        try:
            response = client.models.generate_content(
                model=model, config=config, contents=contents
            )
            return response.text
        except ClientError as e:
            if e.code == 429:
                print("[gemini] quota hit — rotating key")
                client = _rotate_and_get_client()
                keys_tried += 1
            else:
                raise
    raise RuntimeError("All Gemini API keys exhausted their quota")



def _embed_with_rotation(text: str, task_type: str) -> list[float]:
    """Embed text with automatic key rotation on 429."""
    client = _get_client()
    keys_tried = 0
    total_keys = len(settings.gemini_keys)
    while keys_tried < total_keys:
        try:
            response = client.models.embed_content(
                model=_EMBEDDING_MODEL,
                contents=text,
                config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=768),
            )
            return response.embeddings[0].values
        except ClientError as e:
            if e.code == 429:
                print("[gemini] quota hit — rotating key")
                client = _rotate_and_get_client()
                keys_tried += 1
            else:
                raise
    raise RuntimeError("All Gemini API keys exhausted their quota")


# ---------------------------------------------------------------------------
# Public embedding functions
# ---------------------------------------------------------------------------

def embed_text(text: str) -> list[float]:
    """768-dim embedding for storing documents (retrieval_document)."""
    return _embed_with_rotation(text, task_type="RETRIEVAL_DOCUMENT")


def embed_query(text: str) -> list[float]:
    """768-dim embedding for querying (retrieval_query)."""
    return _embed_with_rotation(text, task_type="RETRIEVAL_QUERY")


# ---------------------------------------------------------------------------
# Pydantic response schemas
# ---------------------------------------------------------------------------

class _QualifyResult(BaseModel):
    score: int = Field(ge=0, le=100, description="Fit score 0-100")
    strengths: list[str] = Field(description="Key strengths matching this job")
    gaps: list[str] = Field(description="Notable gaps or missing requirements")


# ---------------------------------------------------------------------------
# Generation functions
# ---------------------------------------------------------------------------

def qualify_job(
    resume_chunks: list[str],
    job_description: str,
    distilled_jd: dict | None = None,
) -> dict:
    """Score a candidate against a job description.

    When *distilled_jd* is provided, its ``core_competencies`` and
    ``preferred_skills`` lists are used as the JD signal instead of the raw
    text — producing more focused scoring.  When ``None``, the raw
    *job_description* is used (backward-compatible behaviour).

    Returns {"score": int, "strengths": [...], "gaps": [...]}.
    """
    resume_text = "\n\n".join(resume_chunks)

    if distilled_jd is not None:
        competencies = distilled_jd.get("core_competencies", [])
        preferred = distilled_jd.get("preferred_skills", [])
        jd_signal = (
            "CORE COMPETENCIES REQUIRED:\n"
            + "\n".join(f"- {c}" for c in competencies)
            + (
                "\n\nPREFERRED SKILLS:\n" + "\n".join(f"- {s}" for s in preferred)
                if preferred
                else ""
            )
        )
    else:
        jd_signal = f"JOB DESCRIPTION:\n{job_description}"

    prompt = f"""You are an expert job qualification analyst.

CANDIDATE RESUME (relevant sections):
{resume_text}

{jd_signal}

SCORING GUIDELINES:
- 90-100: Excellent match — exceeds most requirements
- 70-89: Good match — meets most requirements with minor gaps
- 55-69: Moderate match — some relevant experience, significant gaps
- 40-54: Poor match — major qualification gaps
- 1-39: Very poor match — fundamental misalignment

Return JSON matching this schema exactly:
{{"score": <int 0-100>, "strengths": [<string>, ...], "gaps": [<string>, ...]}}"""

    raw = generate_with_rotation(
        model=_GENERATION_MODEL,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=_QualifyResult,
        ),
        contents=prompt,
    )
    return _QualifyResult.model_validate_json(raw).model_dump()


def _extract_tailored_bullets(rewritten_resume: dict) -> str:
    """Flatten all tailored bullets from a rewritten resume dict into a single string."""
    lines: list[str] = []
    for section in ("experience", "projects", "education"):
        for role in rewritten_resume.get(section, []):
            for bullet in role.get("bullets", []):
                if isinstance(bullet, dict):
                    text = bullet.get("tailored") or bullet.get("original", "")
                else:
                    text = str(bullet)
                if text:
                    lines.append(f"- {text}")
    return "\n".join(lines)


def generate_summary(
    resume_chunks: list[str],
    job_title: str,
    company: str,
    job_description: str,
    rewritten_resume: dict | None = None,
) -> str:
    """Generate a 3-4 sentence tailored professional summary.

    When *rewritten_resume* is provided, its tailored bullets are used as the
    candidate context instead of *resume_chunks*.
    """
    if rewritten_resume is not None:
        resume_text = _extract_tailored_bullets(rewritten_resume)
    else:
        resume_text = "\n\n".join(resume_chunks)

    prompt = f"""You are an expert resume writer.

Write a tailored 3-4 sentence professional summary for a candidate applying to {job_title} at {company}.

CANDIDATE RESUME (relevant sections):
{resume_text}

JOB DESCRIPTION:
{job_description}

Requirements:
- First person, present tense
- Highlight skills/experience that directly match the job
- Professional and concise
- Return ONLY the summary text, no labels or headers"""

    return generate_with_rotation(
        model=_GENERATION_MODEL,
        config=types.GenerateContentConfig(),
        contents=prompt,
    ).strip()


def generate_cover_letter(
    resume_chunks: list[str],
    job_title: str,
    company: str,
    job_description: str,
    hook_project: str | None = None,
    rewritten_resume: dict | None = None,
    distilled_jd: dict | None = None,
) -> str:
    """Generate a tailored cover letter, optionally anchored by a hook project.

    When *rewritten_resume* is provided, its tailored bullets replace *resume_chunks*.
    When *distilled_jd* is provided, its competencies and tone replace the raw
    *job_description* in the prompt.
    """
    if rewritten_resume is not None:
        resume_text = _extract_tailored_bullets(rewritten_resume)
    else:
        resume_text = "\n\n".join(resume_chunks)

    if distilled_jd is not None:
        competencies = distilled_jd.get("core_competencies", [])
        tone = distilled_jd.get("tone", "")
        jd_signal = (
            "CORE COMPETENCIES REQUIRED:\n"
            + "\n".join(f"- {c}" for c in competencies)
            + (f"\n\nCOMPANY TONE: {tone}" if tone else "")
        )
    else:
        jd_signal = f"JOB DESCRIPTION:\n{job_description}"

    hook_section = (
        f"\nFeatured project hook to weave into the letter:\n{hook_project}\n"
        if hook_project
        else ""
    )
    prompt = f"""You are an expert cover letter writer.

Write a tailored cover letter for a candidate applying to {job_title} at {company}.

CANDIDATE RESUME (relevant sections):
{resume_text}

{jd_signal}
{hook_section}
Requirements:
- 3-4 short paragraphs
- Specific, not generic — reference the company and role directly
- Highlight the strongest alignment between the candidate and the role
- Professional but personable tone
- Return ONLY the cover letter text, no subject lines or metadata"""

    return generate_with_rotation(
        model=_GENERATION_MODEL,
        config=types.GenerateContentConfig(),
        contents=prompt,
    ).strip()

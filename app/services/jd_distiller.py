from __future__ import annotations

from google.genai import types
from pydantic import BaseModel, Field

from app.services.gemini_service import generate_with_rotation
from app.config import settings


class _DistilledJD(BaseModel):
    role_title: str
    company: str
    core_competencies: list[str] = Field(min_length=1)
    preferred_skills: list[str]
    tone: str
    seniority_signal: str


_PROMPT_TEMPLATE = """\
You are an expert job analyst. Extract the structured signal from the job description below.

JOB DESCRIPTION:
{raw_description}

Return JSON matching this schema exactly:
{{
  "role_title": "<job title>",
  "company": "<company name>",
  "core_competencies": ["<must-have skill or competency>", ...],
  "preferred_skills": ["<nice-to-have skill or tool>", ...],
  "tone": "<brief description of the company/role culture and communication style>",
  "seniority_signal": "<inferred seniority level and years of experience expected>"
}}

Rules:
- core_competencies: 3-7 items, concrete skills or responsibilities the role absolutely requires
- preferred_skills: 0-5 items, explicitly listed as preferred/bonus or inferred as nice-to-have
- tone: one short phrase (e.g. "fast-paced startup, ownership-oriented")
- seniority_signal: one short phrase (e.g. "mid-level, 3-5 years expected")
- Return ONLY valid JSON, no markdown fences"""


def distill_jd(raw_description: str) -> dict:
    """Extract structured signal from a raw job description.

    Returns a dict with keys: role_title, company, core_competencies,
    preferred_skills, tone, seniority_signal.
    """
    prompt = _PROMPT_TEMPLATE.format(raw_description=raw_description)
    raw = generate_with_rotation(
        model=settings.gemini_generation_model,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=_DistilledJD,
            temperature=0.1,
        ),
        contents=prompt,
    )
    return _DistilledJD.model_validate_json(raw).model_dump()

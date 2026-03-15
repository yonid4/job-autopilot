from __future__ import annotations

from unittest.mock import patch

import pytest

from app.services.gemini_service import generate_summary, generate_cover_letter


_CHUNKS = ["Experienced in Python and FastAPI.", "Built scalable microservices."]
_JOB_TITLE = "Backend Engineer"
_COMPANY = "Acme"
_JD = "We are hiring a backend engineer with Python and Kubernetes experience."

_REWRITTEN_RESUME = {
    "experience": [
        {
            "title": "Engineer",
            "bullets": [
                {"original": "Built APIs.", "tailored": "Engineered REST APIs with Python."},
                {"original": "Used Docker.", "tailored": "Containerised services using Docker."},
            ],
        }
    ],
    "projects": [],
    "education": [],
}

_DISTILLED_JD = {
    "role_title": "Backend Engineer",
    "company": "Acme",
    "core_competencies": ["Python backend development", "REST API design"],
    "preferred_skills": ["Docker", "Kubernetes"],
    "tone": "fast-paced startup, ownership-oriented",
    "seniority_signal": "mid-level",
}

_MOCK_RESPONSE = "This is the generated text."


def _patch_gen(response: str = _MOCK_RESPONSE):
    return patch(
        "app.services.gemini_service.generate_with_rotation",
        return_value=response,
    )


# ---------------------------------------------------------------------------
# generate_summary — backward-compatible path
# ---------------------------------------------------------------------------

def test_summary_uses_chunks_when_no_rewritten_resume() -> None:
    with _patch_gen() as mock_gen:
        generate_summary(_CHUNKS, _JOB_TITLE, _COMPANY, _JD)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert _CHUNKS[0] in prompt
    assert _CHUNKS[1] in prompt


def test_summary_returns_stripped_string() -> None:
    with _patch_gen("  summary text  "):
        result = generate_summary(_CHUNKS, _JOB_TITLE, _COMPANY, _JD)
    assert result == "summary text"


def test_summary_prompt_contains_job_title_and_company() -> None:
    with _patch_gen() as mock_gen:
        generate_summary(_CHUNKS, _JOB_TITLE, _COMPANY, _JD)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert _JOB_TITLE in prompt
    assert _COMPANY in prompt


# ---------------------------------------------------------------------------
# generate_summary — rewritten_resume path
# ---------------------------------------------------------------------------

def test_summary_uses_tailored_bullets_when_rewritten_resume_provided() -> None:
    with _patch_gen() as mock_gen:
        generate_summary(_CHUNKS, _JOB_TITLE, _COMPANY, _JD, rewritten_resume=_REWRITTEN_RESUME)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert "Engineered REST APIs with Python." in prompt
    assert "Containerised services using Docker." in prompt


def test_summary_does_not_use_chunks_when_rewritten_resume_provided() -> None:
    with _patch_gen() as mock_gen:
        generate_summary(_CHUNKS, _JOB_TITLE, _COMPANY, _JD, rewritten_resume=_REWRITTEN_RESUME)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert _CHUNKS[0] not in prompt
    assert _CHUNKS[1] not in prompt


def test_summary_returns_nonempty_string_with_rewritten_resume() -> None:
    with _patch_gen("A great summary."):
        result = generate_summary(_CHUNKS, _JOB_TITLE, _COMPANY, _JD, rewritten_resume=_REWRITTEN_RESUME)
    assert result == "A great summary."


# ---------------------------------------------------------------------------
# generate_cover_letter — backward-compatible path
# ---------------------------------------------------------------------------

def test_cover_letter_uses_chunks_when_no_rewritten_resume() -> None:
    with _patch_gen() as mock_gen:
        generate_cover_letter(_CHUNKS, _JOB_TITLE, _COMPANY, _JD)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert _CHUNKS[0] in prompt
    assert _CHUNKS[1] in prompt


def test_cover_letter_uses_raw_jd_when_no_distilled_jd() -> None:
    with _patch_gen() as mock_gen:
        generate_cover_letter(_CHUNKS, _JOB_TITLE, _COMPANY, _JD)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert _JD in prompt


def test_cover_letter_returns_stripped_string() -> None:
    with _patch_gen("  cover letter  "):
        result = generate_cover_letter(_CHUNKS, _JOB_TITLE, _COMPANY, _JD)
    assert result == "cover letter"


def test_cover_letter_hook_project_included_in_prompt() -> None:
    with _patch_gen() as mock_gen:
        generate_cover_letter(_CHUNKS, _JOB_TITLE, _COMPANY, _JD, hook_project="MyApp: cool SaaS")
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert "MyApp: cool SaaS" in prompt


def test_cover_letter_no_hook_when_none() -> None:
    with _patch_gen() as mock_gen:
        generate_cover_letter(_CHUNKS, _JOB_TITLE, _COMPANY, _JD, hook_project=None)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert "hook" not in prompt.lower() or "hook_project" not in prompt


# ---------------------------------------------------------------------------
# generate_cover_letter — rewritten_resume path
# ---------------------------------------------------------------------------

def test_cover_letter_uses_tailored_bullets_when_rewritten_resume_provided() -> None:
    with _patch_gen() as mock_gen:
        generate_cover_letter(_CHUNKS, _JOB_TITLE, _COMPANY, _JD, rewritten_resume=_REWRITTEN_RESUME)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert "Engineered REST APIs with Python." in prompt
    assert "Containerised services using Docker." in prompt


def test_cover_letter_does_not_use_chunks_when_rewritten_resume_provided() -> None:
    with _patch_gen() as mock_gen:
        generate_cover_letter(_CHUNKS, _JOB_TITLE, _COMPANY, _JD, rewritten_resume=_REWRITTEN_RESUME)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert _CHUNKS[0] not in prompt
    assert _CHUNKS[1] not in prompt


# ---------------------------------------------------------------------------
# generate_cover_letter — distilled_jd path
# ---------------------------------------------------------------------------

def test_cover_letter_uses_competencies_when_distilled_jd_provided() -> None:
    with _patch_gen() as mock_gen:
        generate_cover_letter(_CHUNKS, _JOB_TITLE, _COMPANY, _JD, distilled_jd=_DISTILLED_JD)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert "Python backend development" in prompt
    assert "REST API design" in prompt


def test_cover_letter_uses_tone_when_distilled_jd_provided() -> None:
    with _patch_gen() as mock_gen:
        generate_cover_letter(_CHUNKS, _JOB_TITLE, _COMPANY, _JD, distilled_jd=_DISTILLED_JD)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert "fast-paced startup" in prompt


def test_cover_letter_does_not_use_raw_jd_when_distilled_jd_provided() -> None:
    with _patch_gen() as mock_gen:
        generate_cover_letter(_CHUNKS, _JOB_TITLE, _COMPANY, _JD, distilled_jd=_DISTILLED_JD)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert _JD not in prompt


def test_cover_letter_returns_nonempty_string_with_all_new_params() -> None:
    with _patch_gen("Dear Hiring Manager..."):
        result = generate_cover_letter(
            _CHUNKS, _JOB_TITLE, _COMPANY, _JD,
            rewritten_resume=_REWRITTEN_RESUME,
            distilled_jd=_DISTILLED_JD,
            hook_project="MyApp: cool SaaS",
        )
    assert result == "Dear Hiring Manager..."

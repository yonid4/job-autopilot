from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from app.services.gemini_service import qualify_job


_QUALIFY_RESPONSE = json.dumps({
    "score": 78,
    "strengths": ["Python", "REST API design"],
    "gaps": ["Kubernetes"],
})

_CHUNKS = ["Experienced in Python and FastAPI.", "Built scalable microservices."]
_RAW_JD = "We are hiring a backend engineer with Python and Kubernetes experience."

_DISTILLED_JD = {
    "role_title": "Backend Engineer",
    "company": "Acme",
    "core_competencies": ["Python backend development", "REST API design"],
    "preferred_skills": ["Docker", "Kubernetes"],
    "tone": "startup",
    "seniority_signal": "mid-level",
}


def _run(distilled_jd=None, mock_resp=_QUALIFY_RESPONSE):
    with patch(
        "app.services.gemini_service.generate_with_rotation",
        return_value=mock_resp,
    ) as mock_gen:
        result = qualify_job(_CHUNKS, _RAW_JD, distilled_jd=distilled_jd)
        return result, mock_gen


# ---------------------------------------------------------------------------
# Backward-compatible path (distilled_jd=None)
# ---------------------------------------------------------------------------

def test_none_distilled_jd_uses_raw_jd_in_prompt() -> None:
    _, mock_gen = _run(distilled_jd=None)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert _RAW_JD in prompt


def test_none_distilled_jd_returns_valid_result() -> None:
    result, _ = _run(distilled_jd=None)
    assert result["score"] == 78
    assert "Python" in result["strengths"]
    assert "Kubernetes" in result["gaps"]


# ---------------------------------------------------------------------------
# Distilled-JD path
# ---------------------------------------------------------------------------

def test_distilled_jd_uses_competencies_in_prompt() -> None:
    _, mock_gen = _run(distilled_jd=_DISTILLED_JD)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert "Python backend development" in prompt
    assert "REST API design" in prompt


def test_distilled_jd_uses_preferred_skills_in_prompt() -> None:
    _, mock_gen = _run(distilled_jd=_DISTILLED_JD)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert "Docker" in prompt
    assert "Kubernetes" in prompt


def test_distilled_jd_does_not_include_raw_jd_text() -> None:
    _, mock_gen = _run(distilled_jd=_DISTILLED_JD)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    assert _RAW_JD not in prompt


def test_distilled_jd_returns_valid_result() -> None:
    result, _ = _run(distilled_jd=_DISTILLED_JD)
    assert result["score"] == 78
    assert isinstance(result["strengths"], list)
    assert isinstance(result["gaps"], list)


def test_distilled_jd_empty_preferred_skills() -> None:
    no_preferred = {**_DISTILLED_JD, "preferred_skills": []}
    _, mock_gen = _run(distilled_jd=no_preferred)
    prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
    # Core competencies still present
    assert "Python backend development" in prompt
    # No preferred section emitted
    assert "PREFERRED SKILLS" not in prompt


def test_resume_chunks_always_in_prompt() -> None:
    for distilled in (None, _DISTILLED_JD):
        _, mock_gen = _run(distilled_jd=distilled)
        prompt = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
        assert _CHUNKS[0] in prompt
        assert _CHUNKS[1] in prompt

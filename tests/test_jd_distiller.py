from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from app.services.jd_distiller import distill_jd


_FIXTURE_RESPONSE = json.dumps({
    "role_title": "Backend Software Engineer",
    "company": "Acme Corp",
    "core_competencies": [
        "Python backend development",
        "REST API design",
        "Database optimization (PostgreSQL)",
    ],
    "preferred_skills": ["Docker", "CI/CD", "AWS"],
    "tone": "fast-paced startup, ownership-oriented",
    "seniority_signal": "mid-level, 2-4 years expected",
})

_RAW_JD = "We are looking for a Backend Software Engineer at Acme Corp..."


def _call_distill(mock_response: str = _FIXTURE_RESPONSE) -> dict:
    with patch(
        "app.services.jd_distiller.generate_with_rotation",
        return_value=mock_response,
    ):
        return distill_jd(_RAW_JD)


# ---------------------------------------------------------------------------
# Schema completeness
# ---------------------------------------------------------------------------

def test_all_keys_present() -> None:
    result = _call_distill()
    expected_keys = {
        "role_title", "company", "core_competencies",
        "preferred_skills", "tone", "seniority_signal",
    }
    assert expected_keys == set(result.keys())


def test_core_competencies_is_nonempty_list() -> None:
    result = _call_distill()
    assert isinstance(result["core_competencies"], list)
    assert len(result["core_competencies"]) >= 1


def test_preferred_skills_is_list() -> None:
    result = _call_distill()
    assert isinstance(result["preferred_skills"], list)


def test_role_title_and_company_are_strings() -> None:
    result = _call_distill()
    assert isinstance(result["role_title"], str) and result["role_title"]
    assert isinstance(result["company"], str) and result["company"]


def test_tone_and_seniority_are_strings() -> None:
    result = _call_distill()
    assert isinstance(result["tone"], str)
    assert isinstance(result["seniority_signal"], str)


# ---------------------------------------------------------------------------
# Field values match fixture
# ---------------------------------------------------------------------------

def test_field_values_match_fixture() -> None:
    result = _call_distill()
    assert result["role_title"] == "Backend Software Engineer"
    assert result["company"] == "Acme Corp"
    assert "Python backend development" in result["core_competencies"]
    assert "Docker" in result["preferred_skills"]


# ---------------------------------------------------------------------------
# Validation rejects bad responses
# ---------------------------------------------------------------------------

def test_empty_core_competencies_raises() -> None:
    bad = json.dumps({
        "role_title": "Engineer",
        "company": "Corp",
        "core_competencies": [],   # violates min_length=1
        "preferred_skills": [],
        "tone": "chill",
        "seniority_signal": "senior",
    })
    with pytest.raises(Exception):
        _call_distill(bad)


def test_missing_required_field_raises() -> None:
    bad = json.dumps({
        "role_title": "Engineer",
        # missing company, core_competencies, etc.
    })
    with pytest.raises(Exception):
        _call_distill(bad)


# ---------------------------------------------------------------------------
# generate_with_rotation is called with correct params
# ---------------------------------------------------------------------------

def test_generate_with_rotation_called_once() -> None:
    with patch(
        "app.services.jd_distiller.generate_with_rotation",
        return_value=_FIXTURE_RESPONSE,
    ) as mock_gen:
        distill_jd(_RAW_JD)
        mock_gen.assert_called_once()


def test_prompt_contains_raw_description() -> None:
    with patch(
        "app.services.jd_distiller.generate_with_rotation",
        return_value=_FIXTURE_RESPONSE,
    ) as mock_gen:
        distill_jd(_RAW_JD)
        call_kwargs = mock_gen.call_args
        contents = call_kwargs.kwargs.get("contents") or call_kwargs.args[2]
        assert _RAW_JD in contents


def test_low_temperature_used() -> None:
    with patch(
        "app.services.jd_distiller.generate_with_rotation",
        return_value=_FIXTURE_RESPONSE,
    ) as mock_gen:
        distill_jd(_RAW_JD)
        config = mock_gen.call_args.kwargs.get("config") or mock_gen.call_args.args[1]
        assert config.temperature == pytest.approx(0.1)

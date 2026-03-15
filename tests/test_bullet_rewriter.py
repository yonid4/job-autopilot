from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from app.services.bullet_rewriter import rewrite_resume, _apply_hallucination_guard


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

DISTILLED_JD = {
    "role_title": "Backend Engineer",
    "company": "Acme",
    "core_competencies": ["Python", "REST API design"],
    "preferred_skills": ["Docker"],
    "tone": "startup",
    "seniority_signal": "mid-level",
}

PARSED_JSON = {
    "name": "Jane Doe",
    "contact": {"email": "jane@example.com"},
    "skills": {"Languages": ["Python", "Go"], "Tools": ["Docker", "Git"]},
    "experience": [
        {
            "title": "Software Engineer",
            "company": "Idea",
            "dates": "Jan 2024 – May 2025",
            "location": "Remote",
            "bullets": [
                "Built a REST API using Python and FastAPI.",
                "Improved deployment pipeline with Docker.",
                "Wrote unit tests covering 90% of code.",
            ],
        }
    ],
    "projects": [
        {
            "name": "MyApp",
            "bullets": [
                "Developed a SaaS tool using Go.",
                "Integrated Stripe payment gateway.",
            ],
        }
    ],
    "education": [
        {
            "degree": "B.Sc. Computer Science",
            "bullets": ["Graduated with honours."],
        }
    ],
}

# Gemini response that mirrors the structure with original+tailored bullets
_GEMINI_RESPONSE = json.dumps({
    "experience": [
        {
            "bullets": [
                {"original": "Built a REST API using Python and FastAPI.", "tailored": "Engineered a high-performance REST API with Python and FastAPI."},
                {"original": "Improved deployment pipeline with Docker.", "tailored": "Optimised CI/CD pipeline with Docker, cutting deploy time by 30%."},
                {"original": "Wrote unit tests covering 90% of code.", "tailored": "Wrote unit tests covering 90% of code."},
            ]
        }
    ],
    "projects": [
        {
            "bullets": [
                {"original": "Developed a SaaS tool using Go.", "tailored": "Built a scalable SaaS platform with Go."},
                {"original": "Integrated Stripe payment gateway.", "tailored": "Integrated Stripe for seamless payment processing."},
            ]
        }
    ],
    "education": [
        {
            "bullets": [
                {"original": "Graduated with honours.", "tailored": "Graduated with honours."},
            ]
        }
    ],
})


def _run(parsed=PARSED_JSON, distilled=DISTILLED_JD, mock_resp=_GEMINI_RESPONSE):
    with patch(
        "app.services.bullet_rewriter.generate_with_rotation",
        return_value=mock_resp,
    ):
        return rewrite_resume(parsed, distilled)


# ---------------------------------------------------------------------------
# Output structure
# ---------------------------------------------------------------------------

def test_output_bullets_have_original_and_tailored_keys() -> None:
    result = _run()
    for bullet in result["experience"][0]["bullets"]:
        assert "original" in bullet
        assert "tailored" in bullet


def test_structure_mirrors_input() -> None:
    result = _run()
    assert "name" in result
    assert "contact" in result
    assert "skills" in result
    assert len(result["experience"]) == len(PARSED_JSON["experience"])
    assert len(result["projects"]) == len(PARSED_JSON["projects"])
    assert len(result["education"]) == len(PARSED_JSON["education"])


def test_non_bullet_role_metadata_preserved() -> None:
    result = _run()
    role = result["experience"][0]
    assert role["title"] == "Software Engineer"
    assert role["company"] == "Idea"
    assert role["dates"] == "Jan 2024 – May 2025"


def test_non_section_fields_preserved() -> None:
    result = _run()
    assert result["name"] == "Jane Doe"
    assert result["skills"] == PARSED_JSON["skills"]


def test_every_role_retains_at_least_two_bullets() -> None:
    result = _run()
    for section in ("experience", "projects"):
        for role in result[section]:
            assert len(role["bullets"]) >= 2


# ---------------------------------------------------------------------------
# Gemini call parameters
# ---------------------------------------------------------------------------

def test_generate_with_rotation_called_once() -> None:
    with patch(
        "app.services.bullet_rewriter.generate_with_rotation",
        return_value=_GEMINI_RESPONSE,
    ) as mock_gen:
        rewrite_resume(PARSED_JSON, DISTILLED_JD)
        mock_gen.assert_called_once()


def test_temperature_is_0_35() -> None:
    with patch(
        "app.services.bullet_rewriter.generate_with_rotation",
        return_value=_GEMINI_RESPONSE,
    ) as mock_gen:
        rewrite_resume(PARSED_JSON, DISTILLED_JD)
        config = mock_gen.call_args.kwargs.get("config") or mock_gen.call_args.args[1]
        assert config.temperature == pytest.approx(0.35)


def test_prompt_contains_distilled_jd_fields() -> None:
    with patch(
        "app.services.bullet_rewriter.generate_with_rotation",
        return_value=_GEMINI_RESPONSE,
    ) as mock_gen:
        rewrite_resume(PARSED_JSON, DISTILLED_JD)
        contents = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
        assert "Backend Engineer" in contents
        assert "REST API design" in contents


def test_prompt_contains_parsed_resume() -> None:
    with patch(
        "app.services.bullet_rewriter.generate_with_rotation",
        return_value=_GEMINI_RESPONSE,
    ) as mock_gen:
        rewrite_resume(PARSED_JSON, DISTILLED_JD)
        contents = mock_gen.call_args.kwargs.get("contents") or mock_gen.call_args.args[2]
        assert "Jane Doe" in contents
        assert "Software Engineer" in contents


# ---------------------------------------------------------------------------
# Hallucination guard
# ---------------------------------------------------------------------------

def test_hallucination_guard_reverts_fabricated_bullet() -> None:
    """A tailored bullet that introduces 'Kubernetes' (not in skills or originals)
    must be reverted to its original text."""
    parsed = {
        "skills": {"Tools": ["Docker", "Git"]},
        "experience": [
            {
                "title": "Engineer",
                "bullets": ["Deployed services with Docker."],
            }
        ],
        "projects": [],
        "education": [],
    }
    fabricated_resp = json.dumps({
        "experience": [
            {
                "bullets": [
                    {
                        "original": "Deployed services with Docker.",
                        "tailored": "Orchestrated microservices on Kubernetes.",  # fabricated
                    }
                ]
            }
        ],
        "projects": [],
        "education": [],
    })
    with patch(
        "app.services.bullet_rewriter.generate_with_rotation",
        return_value=fabricated_resp,
    ):
        result = rewrite_resume(parsed, DISTILLED_JD)

    bullet = result["experience"][0]["bullets"][0]
    assert bullet["tailored"] == "Deployed services with Docker."


def test_hallucination_guard_keeps_valid_tailored_bullet() -> None:
    """A tailored bullet that only uses known skill tokens is kept as-is."""
    parsed = {
        "skills": {"Languages": ["Python"], "Tools": ["Docker"]},
        "experience": [
            {
                "title": "Engineer",
                "bullets": ["Built APIs with Python.", "Used Docker for containers."],
            }
        ],
        "projects": [],
        "education": [],
    }
    valid_resp = json.dumps({
        "experience": [
            {
                "bullets": [
                    {"original": "Built APIs with Python.", "tailored": "Engineered REST APIs with Python."},
                    {"original": "Used Docker for containers.", "tailored": "Containerised services using Docker."},
                ]
            }
        ],
        "projects": [],
        "education": [],
    })
    with patch(
        "app.services.bullet_rewriter.generate_with_rotation",
        return_value=valid_resp,
    ):
        result = rewrite_resume(parsed, DISTILLED_JD)

    bullets = result["experience"][0]["bullets"]
    assert bullets[0]["tailored"] == "Engineered REST APIs with Python."
    assert bullets[1]["tailored"] == "Containerised services using Docker."


def test_hallucination_guard_allows_tokens_from_sibling_originals() -> None:
    """Token from a sibling bullet's original is allowed in the tailored text."""
    parsed = {
        "skills": {},
        "experience": [
            {
                "title": "Engineer",
                "bullets": [
                    "Worked with FastAPI.",
                    "Wrote documentation.",
                ],
            }
        ],
        "projects": [],
        "education": [],
    }
    resp = json.dumps({
        "experience": [
            {
                "bullets": [
                    # "fastapi" appears in sibling original, so allowed
                    {"original": "Worked with FastAPI.", "tailored": "Built production APIs with FastAPI."},
                    {"original": "Wrote documentation.", "tailored": "Authored technical documentation for FastAPI endpoints."},
                ]
            }
        ],
        "projects": [],
        "education": [],
    })
    with patch(
        "app.services.bullet_rewriter.generate_with_rotation",
        return_value=resp,
    ):
        result = rewrite_resume(parsed, DISTILLED_JD)

    assert result["experience"][0]["bullets"][1]["tailored"] == "Authored technical documentation for FastAPI endpoints."

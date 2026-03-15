from __future__ import annotations

import pytest

from app.utils.resume_formatter import escape_latex, format_for_frontend, format_for_latex


# ---------------------------------------------------------------------------
# escape_latex
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("hello", "hello"),
        ("50% done", r"50\% done"),
        ("a & b", r"a \& b"),
        ("cost $100", r"cost \$100"),
        ("section #1", r"section \#1"),
        ("snake_case", r"snake\_case"),
        ("{braces}", r"\{braces\}"),
        ("~tilde", r"\textasciitilde{}tilde"),
        ("x^2", r"x\textasciicircum{}2"),
        # Backslash must be escaped first and not double-escaped.
        ("a\\b", r"a\textbackslash{}b"),
        # Multiple specials in one string.
        ("100% & $10", r"100\% \& \$10"),
    ],
)
def test_escape_latex(raw: str, expected: str) -> None:
    assert escape_latex(raw) == expected


def test_escape_latex_backslash_not_double_escaped() -> None:
    # A single backslash should become \textbackslash{} exactly once.
    result = escape_latex("\\")
    assert result == r"\textbackslash{}"
    assert result.count("textbackslash") == 1


# ---------------------------------------------------------------------------
# format_for_frontend
# ---------------------------------------------------------------------------


def test_format_for_frontend_passthrough() -> None:
    rewritten = {
        "name": "Jane Doe",
        "experience": [
            {
                "title": "Engineer",
                "bullets": [{"original": "orig", "tailored": "tailored"}],
            }
        ],
    }
    result = format_for_frontend(rewritten)
    # Bullet objects are untouched.
    assert result["experience"][0]["bullets"][0] == {"original": "orig", "tailored": "tailored"}


def test_format_for_frontend_metadata_attached() -> None:
    result = format_for_frontend(
        {"name": "Jane"},
        fit_score=82,
        summary="Great candidate.",
        cover_letter="Dear Hiring Manager...",
        hook_project_id="proj-123",
        section_order_suggestion="Consider Projects first.",
    )
    assert result["fit_score"] == 82
    assert result["summary"] == "Great candidate."
    assert result["cover_letter"] == "Dear Hiring Manager..."
    assert result["hook_project_id"] == "proj-123"
    assert result["section_order_suggestion"] == "Consider Projects first."


def test_format_for_frontend_missing_fields_default_none() -> None:
    result = format_for_frontend({"name": "Jane"})
    assert result["fit_score"] is None
    assert result["summary"] is None
    assert result["cover_letter"] is None
    assert result["hook_project_id"] is None
    assert result["section_order_suggestion"] is None


def test_format_for_frontend_does_not_mutate_input() -> None:
    original = {"name": "Jane"}
    format_for_frontend(original, fit_score=50)
    assert "fit_score" not in original


# ---------------------------------------------------------------------------
# format_for_latex
# ---------------------------------------------------------------------------


def test_format_for_latex_escapes_string_leaves() -> None:
    rewritten = {"name": "Jane & Doe", "title": "Engineer #1"}
    result = format_for_latex(rewritten)
    assert result["name"] == r"Jane \& Doe"
    assert result["title"] == r"Engineer \#1"


def test_format_for_latex_bullet_keeps_tailored_only() -> None:
    rewritten = {
        "experience": [
            {
                "bullets": [
                    {"original": "Original text", "tailored": "Tailored text"},
                ]
            }
        ]
    }
    result = format_for_latex(rewritten)
    bullet = result["experience"][0]["bullets"][0]
    # Bullet object is collapsed to just the escaped tailored string.
    assert bullet == "Tailored text"
    assert isinstance(bullet, str)


def test_format_for_latex_original_field_is_dropped() -> None:
    rewritten = {
        "bullets": [{"original": "keep me out", "tailored": "use me"}]
    }
    result = format_for_latex(rewritten)
    assert "original" not in str(result)
    assert "keep me out" not in str(result)


def test_format_for_latex_escapes_tailored_bullet() -> None:
    rewritten = {
        "bullets": [{"original": "plain", "tailored": "90% efficiency & $50k savings"}]
    }
    result = format_for_latex(rewritten)
    assert result["bullets"][0] == r"90\% efficiency \& \$50k savings"


def test_format_for_latex_nested_structure_traversed() -> None:
    rewritten = {
        "experience": [
            {
                "company": "Acme & Co",
                "bullets": [
                    {"original": "orig", "tailored": "tailored bullet"},
                    {"original": "orig2", "tailored": "another bullet"},
                ],
            }
        ],
        "skills": {"Languages": ["Python", "C++ & friends"]},
    }
    result = format_for_latex(rewritten)
    assert result["experience"][0]["company"] == r"Acme \& Co"
    assert result["experience"][0]["bullets"][0] == "tailored bullet"
    assert result["experience"][0]["bullets"][1] == "another bullet"
    assert result["skills"]["Languages"][1] == r"C++ \& friends"


def test_format_for_latex_non_bullet_dicts_escaped() -> None:
    rewritten = {"contact": {"email": "jane@example.com", "phone": "555-1234"}}
    result = format_for_latex(rewritten)
    # No specials here — values pass through unchanged.
    assert result["contact"]["email"] == "jane@example.com"

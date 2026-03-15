from __future__ import annotations

import pytest

from app.utils.skills_reorder import reorder_skills


def test_empty_categories():
    assert reorder_skills({}, ["Python"]) == {}


def test_empty_skills_in_category():
    assert reorder_skills({"Languages": []}, ["Python"]) == {"Languages": []}


def test_no_matches():
    skills = {"Languages": ["Java", "C++"]}
    result = reorder_skills(skills, ["Python", "Go"])
    assert result == {"Languages": ["Java", "C++"]}


def test_all_match():
    skills = {"Languages": ["Python", "Go"]}
    result = reorder_skills(skills, ["Python", "Go"])
    assert result == {"Languages": ["Python", "Go"]}


def test_partial_overlap():
    skills = {"Languages": ["Java", "Python", "C++", "Go"]}
    result = reorder_skills(skills, ["Python", "Go"])
    assert result["Languages"] == ["Python", "Go", "Java", "C++"]


def test_case_insensitive_matching():
    skills = {"Languages": ["python", "JAVA", "Go"]}
    result = reorder_skills(skills, ["Python", "go"])
    assert result["Languages"] == ["python", "Go", "JAVA"]


def test_category_order_unchanged():
    skills = {
        "Languages": ["Java", "Python"],
        "Frameworks": ["Django", "Spring"],
        "Tools": ["Docker", "Kubernetes"],
    }
    result = reorder_skills(skills, ["Python", "Django"])
    assert list(result.keys()) == ["Languages", "Frameworks", "Tools"]


def test_matched_order_preserved():
    skills = {"Tools": ["Git", "Docker", "Kubernetes", "Terraform"]}
    result = reorder_skills(skills, ["Kubernetes", "Docker"])
    # Docker comes before Kubernetes in original, so matched order preserved
    assert result["Tools"] == ["Docker", "Kubernetes", "Git", "Terraform"]


def test_unmatched_order_preserved():
    skills = {"Languages": ["C++", "Python", "Rust", "Go"]}
    result = reorder_skills(skills, ["Python"])
    assert result["Languages"] == ["Python", "C++", "Rust", "Go"]


def test_multiple_categories_independent():
    skills = {
        "Languages": ["Java", "Python"],
        "Frameworks": ["Spring", "FastAPI"],
    }
    result = reorder_skills(skills, ["Python", "FastAPI"])
    assert result["Languages"] == ["Python", "Java"]
    assert result["Frameworks"] == ["FastAPI", "Spring"]


def test_no_jd_keywords():
    skills = {"Languages": ["Python", "Go"]}
    result = reorder_skills(skills, [])
    assert result == {"Languages": ["Python", "Go"]}

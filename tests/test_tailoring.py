from __future__ import annotations

from unittest.mock import patch
from uuid import uuid4

import pytest


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

USER_ID = str(uuid4())
JOB_ID = str(uuid4())
RESUME_ID = str(uuid4())
APP_ID = str(uuid4())
PROJECT_ID = str(uuid4())

FAKE_EMBEDDING = [0.1] * 768

FAKE_JOB = {
    "id": JOB_ID,
    "url": "https://www.linkedin.com/jobs/view/1",
    "title": "Software Engineer",
    "company": "Acme",
    "description": "Build great software.",
}

FAKE_RESUME = {
    "id": RESUME_ID,
    "user_id": USER_ID,
    "label": "default",
    "storage_path": "resumes/test.pdf",
    "is_active": True,
    "parsed_json": {
        "skills": {"Languages": ["Python"]},
        "experience": [{"title": "Engineer", "bullets": ["Built APIs."]}],
        "projects": [],
        "education": [],
    },
}

FAKE_CHUNKS = [
    {"content": "Experienced in Python and FastAPI.", "section": "experience", "chunk_index": 0},
    {"content": "Built scalable microservices.", "section": "experience", "chunk_index": 1},
]

FAKE_PROJECT = {
    "id": PROJECT_ID,
    "name": "MyApp",
    "description": "A cool SaaS app",
    "technologies": ["Python", "FastAPI"],
    "url": "https://github.com/me/myapp",
    "similarity": 0.92,
}

FAKE_DISTILLED_JD = {
    "role_title": "Software Engineer",
    "company": "Acme",
    "core_competencies": ["Python backend development"],
    "preferred_skills": ["Docker"],
    "tone": "startup",
    "seniority_signal": "mid-level",
}

FAKE_REWRITTEN = {
    "skills": {"Languages": ["Python"]},
    "experience": [
        {
            "title": "Engineer",
            "bullets": [{"original": "Built APIs.", "tailored": "Engineered REST APIs with Python."}],
        }
    ],
    "projects": [],
    "education": [],
}

FAKE_APP_ROW = {
    "id": APP_ID,
    "user_id": USER_ID,
    "job_id": JOB_ID,
    "resume_id": RESUME_ID,
    "status": "not_applied",
    "fit_score": 82,
    "strengths": ["Python", "FastAPI"],
    "gaps": ["Kubernetes"],
    "summary_text": "Experienced engineer...",
    "cover_letter": "Dear Hiring Manager...",
    "hook_project_id": PROJECT_ID,
}


def _patches(
    job=FAKE_JOB,
    resume=FAKE_RESUME,
    chunks=FAKE_CHUNKS,
    project=FAKE_PROJECT,
    qualify_result=None,
    distilled=FAKE_DISTILLED_JD,
    rewritten=FAKE_REWRITTEN,
    summary="Experienced engineer...",
    cover_letter="Dear Hiring Manager...",
    app_row=FAKE_APP_ROW,
):
    qualify_result = qualify_result or {"score": 82, "strengths": ["Python", "FastAPI"], "gaps": ["Kubernetes"]}
    return [
        patch("app.services.tailoring_engine.database.get_job_by_id", return_value=job),        # 0
        patch("app.services.tailoring_engine.database.get_active_resume", return_value=resume),  # 1
        patch("app.services.tailoring_engine.database.get_resume_by_id", return_value=resume),  # 2
        patch("app.services.tailoring_engine.database.match_resume_chunks", return_value=chunks),# 3
        patch("app.services.tailoring_engine.database.match_best_project", return_value=project),# 4
        patch("app.services.tailoring_engine.database.upsert_application", return_value=app_row),# 5
        patch("app.services.tailoring_engine.embed_query", return_value=FAKE_EMBEDDING),         # 6
        patch("app.services.tailoring_engine.distill_jd", return_value=distilled),               # 7
        patch("app.services.tailoring_engine.qualify_job", return_value=qualify_result),          # 8
        patch("app.services.tailoring_engine.rewrite_resume", return_value=rewritten),            # 9
        patch("app.services.tailoring_engine.generate_summary", return_value=summary),            # 10
        patch("app.services.tailoring_engine.generate_cover_letter", return_value=cover_letter),  # 11
    ]


def _apply(patches):
    """Context-manager stack for all patches."""
    from contextlib import ExitStack
    stack = ExitStack()
    mocks = [stack.enter_context(p) for p in patches]
    return stack, mocks


# ---------------------------------------------------------------------------
# tailor_qualify
# ---------------------------------------------------------------------------

class TestTailorQualify:
    def test_returns_score_strengths_gaps(self):
        from app.services.tailoring_engine import tailor_qualify

        with _apply(_patches())[0]:
            result = tailor_qualify(user_id=USER_ID, job_id=JOB_ID)

        assert result["fit_score"] == 82
        assert result["strengths"] == ["Python", "FastAPI"]
        assert result["gaps"] == ["Kubernetes"]
        assert "application_id" in result

    def test_does_not_include_full_tailoring_fields(self):
        from app.services.tailoring_engine import tailor_qualify

        with _apply(_patches())[0]:
            result = tailor_qualify(user_id=USER_ID, job_id=JOB_ID)

        assert "cover_letter" not in result
        assert "summary_text" not in result
        assert "rewritten_resume" not in result

    def test_rewrite_resume_not_called(self):
        from app.services.tailoring_engine import tailor_qualify

        stack, mocks = _apply(_patches())
        with stack:
            tailor_qualify(user_id=USER_ID, job_id=JOB_ID)

        mocks[9].assert_not_called()  # rewrite_resume

    def test_raises_when_job_not_found(self):
        from app.services.tailoring_engine import tailor_qualify

        with patch("app.services.tailoring_engine.database.get_job_by_id", return_value=None):
            with pytest.raises(ValueError, match="Job not found"):
                tailor_qualify(user_id=USER_ID, job_id=JOB_ID)

    def test_raises_when_no_active_resume(self):
        from app.services.tailoring_engine import tailor_qualify

        with patch("app.services.tailoring_engine.database.get_job_by_id", return_value=FAKE_JOB), \
             patch("app.services.tailoring_engine.database.get_active_resume", return_value=None):
            with pytest.raises(ValueError, match="No active resume"):
                tailor_qualify(user_id=USER_ID, job_id=JOB_ID)

    def test_raises_when_explicit_resume_not_found(self):
        from app.services.tailoring_engine import tailor_qualify

        with patch("app.services.tailoring_engine.database.get_job_by_id", return_value=FAKE_JOB), \
             patch("app.services.tailoring_engine.database.get_resume_by_id", return_value=None):
            with pytest.raises(ValueError, match="Resume not found"):
                tailor_qualify(user_id=USER_ID, job_id=JOB_ID, resume_id=str(uuid4()))

    def test_raises_when_resume_belongs_to_other_user(self):
        from app.services.tailoring_engine import tailor_qualify

        other_user_resume = {**FAKE_RESUME, "user_id": str(uuid4())}
        with patch("app.services.tailoring_engine.database.get_job_by_id", return_value=FAKE_JOB), \
             patch("app.services.tailoring_engine.database.get_resume_by_id", return_value=other_user_resume):
            with pytest.raises(ValueError, match="does not belong"):
                tailor_qualify(user_id=USER_ID, job_id=JOB_ID, resume_id=RESUME_ID)

    def test_distill_jd_called_with_job_description(self):
        from app.services.tailoring_engine import tailor_qualify

        stack, mocks = _apply(_patches())
        with stack:
            tailor_qualify(user_id=USER_ID, job_id=JOB_ID)

        mocks[7].assert_called_once_with(FAKE_JOB["description"])  # distill_jd

    def test_qualify_job_called_with_distilled_jd(self):
        from app.services.tailoring_engine import tailor_qualify

        stack, mocks = _apply(_patches())
        with stack:
            tailor_qualify(user_id=USER_ID, job_id=JOB_ID)

        call_kwargs = mocks[8].call_args[1]  # qualify_job
        assert call_kwargs["distilled_jd"] == FAKE_DISTILLED_JD

    def test_embed_called_once(self):
        from app.services.tailoring_engine import tailor_qualify

        stack, mocks = _apply(_patches())
        with stack:
            tailor_qualify(user_id=USER_ID, job_id=JOB_ID)

        mocks[6].assert_called_once()
        call_text = mocks[6].call_args[0][0]
        assert "Software Engineer" in call_text
        assert "Acme" in call_text


# ---------------------------------------------------------------------------
# tailor_full
# ---------------------------------------------------------------------------

class TestTailorFull:
    def test_returns_all_fields(self):
        from app.services.tailoring_engine import tailor_full

        with _apply(_patches())[0]:
            result = tailor_full(user_id=USER_ID, job_id=JOB_ID)

        assert result["fit_score"] == 82
        assert result["summary_text"] == "Experienced engineer..."
        assert result["cover_letter"] == "Dear Hiring Manager..."
        assert result["hook_project_id"] == PROJECT_ID
        assert result["distilled_jd"] == FAKE_DISTILLED_JD
        assert result["rewritten_resume"] == FAKE_REWRITTEN
        assert result["pdf_url"] is None
        assert "application_id" in result

    def test_embed_called_once(self):
        from app.services.tailoring_engine import tailor_full

        stack, mocks = _apply(_patches())
        with stack:
            tailor_full(user_id=USER_ID, job_id=JOB_ID)

        mocks[6].assert_called_once()

    def test_rewrite_resume_called_with_parsed_json_and_distilled(self):
        from app.services.tailoring_engine import tailor_full

        stack, mocks = _apply(_patches())
        with stack:
            tailor_full(user_id=USER_ID, job_id=JOB_ID)

        args = mocks[9].call_args[0]  # rewrite_resume positional args
        assert args[0] == FAKE_RESUME["parsed_json"]
        assert args[1] == FAKE_DISTILLED_JD

    def test_hook_project_woven_into_cover_letter(self):
        from app.services.tailoring_engine import tailor_full

        stack, mocks = _apply(_patches())
        with stack:
            tailor_full(user_id=USER_ID, job_id=JOB_ID)

        call_kwargs = mocks[11].call_args[1]  # generate_cover_letter
        assert call_kwargs["hook_project"] is not None
        assert "MyApp" in call_kwargs["hook_project"]

    def test_no_hook_when_no_project(self):
        from app.services.tailoring_engine import tailor_full

        no_hook_app_row = {**FAKE_APP_ROW, "hook_project_id": None}
        stack, mocks = _apply(_patches(project=None, app_row=no_hook_app_row))
        with stack:
            result = tailor_full(user_id=USER_ID, job_id=JOB_ID)

        call_kwargs = mocks[11].call_args[1]
        assert call_kwargs["hook_project"] is None
        assert result["hook_project_id"] is None

    def test_upsert_called_with_all_fields(self):
        from app.services.tailoring_engine import tailor_full

        stack, mocks = _apply(_patches())
        with stack:
            tailor_full(user_id=USER_ID, job_id=JOB_ID)

        upsert_data = mocks[5].call_args[0][0]
        assert upsert_data["fit_score"] == 82
        assert upsert_data["summary_text"] == "Experienced engineer..."
        assert upsert_data["cover_letter"] == "Dear Hiring Manager..."
        assert upsert_data["hook_project_id"] == PROJECT_ID
        assert upsert_data["distilled_jd"] == FAKE_DISTILLED_JD
        assert upsert_data["rewritten_resume"] == FAKE_REWRITTEN

    def test_generate_summary_called_with_rewritten_resume(self):
        from app.services.tailoring_engine import tailor_full

        stack, mocks = _apply(_patches())
        with stack:
            tailor_full(user_id=USER_ID, job_id=JOB_ID)

        call_kwargs = mocks[10].call_args[1]  # generate_summary
        assert call_kwargs["rewritten_resume"] == FAKE_REWRITTEN

    def test_generate_cover_letter_called_with_rewritten_and_distilled(self):
        from app.services.tailoring_engine import tailor_full

        stack, mocks = _apply(_patches())
        with stack:
            tailor_full(user_id=USER_ID, job_id=JOB_ID)

        call_kwargs = mocks[11].call_args[1]  # generate_cover_letter
        assert call_kwargs["rewritten_resume"] == FAKE_REWRITTEN
        assert call_kwargs["distilled_jd"] == FAKE_DISTILLED_JD

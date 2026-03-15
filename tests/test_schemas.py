from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from app.models.schemas import (
    IngestJobRequest,
    IngestJobResponse,
    JobCreate,
    JobOut,
    ProjectCreate,
    ProjectOut,
    ResumeOut,
    TailorQualifyRequest,
    TailorFullRequest,
    TailorQualifyResult,
    TailorFullResult,
)


def test_job_create_minimal():
    job = JobCreate(url="https://example.com/job", title="SWE", company="Acme")
    assert job.url == "https://example.com/job"
    assert job.description is None


def test_job_create_full():
    job = JobCreate(
        url="https://example.com/job",
        title="SWE",
        company="Acme",
        description="Write code",
        salary="100k",
        job_level="mid",
    )
    assert job.salary == "100k"
    assert job.job_level == "mid"


def test_job_out_requires_id():
    job = JobOut(id=uuid4(), url="https://x.com", title="Eng", company="Co")
    assert isinstance(job.id, UUID)


def test_resume_out():
    r = ResumeOut(
        id=uuid4(),
        user_id=uuid4(),
        label="default",
        storage_path="resumes/abc.pdf",
        is_active=True,
    )
    assert r.is_active is True


def test_project_create_defaults():
    p = ProjectCreate(name="My App", description="Does stuff")
    assert p.technologies == []
    assert p.url is None


def test_project_out():
    p = ProjectOut(
        id=uuid4(),
        user_id=uuid4(),
        name="My App",
        description="Does stuff",
        technologies=["Python", "FastAPI"],
    )
    assert "Python" in p.technologies


def test_ingest_job_request():
    r = IngestJobRequest(url="https://linkedin.com/jobs/123")
    assert "linkedin" in r.url


def test_ingest_job_response():
    r = IngestJobResponse(job_id=uuid4(), created=True)
    assert r.created is True


def test_tailor_qualify_request_no_resume():
    r = TailorQualifyRequest(job_id=uuid4())
    assert r.resume_id is None


def test_tailor_qualify_request_with_resume():
    rid = uuid4()
    r = TailorQualifyRequest(job_id=uuid4(), resume_id=rid)
    assert r.resume_id == rid


def test_tailor_full_request_defaults():
    r = TailorFullRequest(job_id=uuid4())
    assert r.resume_id is None
    assert r.generate_pdf is False


def test_tailor_full_request_with_pdf():
    r = TailorFullRequest(job_id=uuid4(), generate_pdf=True)
    assert r.generate_pdf is True


def test_tailor_qualify_result():
    result = TailorQualifyResult(
        application_id=uuid4(),
        fit_score=82,
        strengths=["Python", "FastAPI"],
        gaps=["Kubernetes"],
    )
    assert result.fit_score == 82
    assert len(result.strengths) == 2
    assert "Kubernetes" in result.gaps


def test_tailor_qualify_result_rejects_invalid_score():
    with pytest.raises(Exception):
        TailorQualifyResult(
            application_id=uuid4(),
            fit_score="not-an-int",  # type: ignore[arg-type]
            strengths=[],
            gaps=[],
        )


def test_tailor_full_result():
    result = TailorFullResult(
        application_id=uuid4(),
        fit_score=85,
        strengths=["Python"],
        gaps=["Docker"],
        distilled_jd={"role_title": "SWE", "core_competencies": ["Python"]},
        rewritten_resume={"experience": []},
        summary_text="Strong candidate.",
        cover_letter="Dear Hiring Manager...",
    )
    assert result.fit_score == 85
    assert result.hook_project_id is None
    assert result.pdf_url is None
    assert result.section_order_suggestion is None


def test_tailor_full_result_with_optional_fields():
    pid = uuid4()
    result = TailorFullResult(
        application_id=uuid4(),
        fit_score=90,
        strengths=["Python"],
        gaps=[],
        distilled_jd={},
        rewritten_resume={},
        summary_text="Great.",
        cover_letter="Hi.",
        hook_project_id=pid,
        pdf_url="https://storage.example.com/resume.pdf",
        section_order_suggestion="experience,skills,education",
    )
    assert result.hook_project_id == pid
    assert result.pdf_url is not None
    assert result.section_order_suggestion == "experience,skills,education"

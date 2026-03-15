from __future__ import annotations

import json

from google.genai import types
from pydantic import BaseModel

from app.services.gemini_service import generate_with_rotation
from app.config import settings


# ---------------------------------------------------------------------------
# Pydantic models for Gemini JSON response validation
# ---------------------------------------------------------------------------

class _Bullet(BaseModel):
    original: str
    tailored: str


class _Role(BaseModel):
    bullets: list[_Bullet]

    model_config = {"extra": "allow"}


class _RewrittenResume(BaseModel):
    experience: list[_Role] = []
    projects: list[_Role] = []
    education: list[_Role] = []

    model_config = {"extra": "allow"}


# ---------------------------------------------------------------------------
# Hallucination guard
# ---------------------------------------------------------------------------

def _known_tokens(parsed_json: dict) -> set[str]:
    """Return a lowercase set of all tokens drawn from the skills list."""
    tokens: set[str] = set()
    skills = parsed_json.get("skills", {})
    if isinstance(skills, dict):
        for items in skills.values():
            if isinstance(items, list):
                for s in items:
                    tokens.update(w.lower() for w in str(s).split())
    elif isinstance(skills, list):
        for s in skills:
            tokens.update(w.lower() for w in str(s).split())
    return tokens


def _role_original_tokens(role_bullets: list[dict]) -> set[str]:
    """Lowercase tokens from all original bullets in a role."""
    tokens: set[str] = set()
    for b in role_bullets:
        tokens.update(w.lower() for w in b.get("original", "").split())
    return tokens


def _strip_punct(word: str) -> str:
    return word.strip(".,;:!?\"'()")


def _looks_like_tech(word: str) -> bool:
    """True if *word* looks like a technology/tool proper noun.

    Criteria:
    - At least 2 characters
    - Starts with an uppercase letter
    - Not entirely uppercase single letters (skip "I", "A")
    - Contains at least one lowercase letter (rules out ALL-CAPS acronyms that
      are common English, e.g. "REST" — we treat those more permissively) OR
      contains digits (e.g. "C++", "AWS3")
    - OR is a known tech-style pattern: contains digits, slash, or mixed case
      beyond the first character

    The goal: catch CamelCase tool names (FastAPI, PostgreSQL, Kubernetes) and
    acronyms that mix case (iOS, macOS) but NOT sentence-starting plain words
    (Engineered, Built, Containerised).
    """
    w = _strip_punct(word)
    if len(w) < 2:
        return False
    if not w[0].isupper():
        return False
    rest = w[1:]
    # ALL-CAPS acronyms (REST, SQL, APIs) — not flagged
    if rest == rest.upper() and rest.isalpha():
        return False
    has_lower_in_rest = any(c.islower() for c in rest)
    has_upper_in_rest = any(c.isupper() for c in rest)
    # CamelCase/PascalCase: mixed upper+lower after first char (FastAPI, PostgreSQL, iOS)
    if has_lower_in_rest and has_upper_in_rest:
        return True
    # Contains a digit → likely a version/product name (Python3, C++)
    if any(c.isdigit() for c in w):
        return True
    # Title-case word (Kubernetes, Docker, Python) — flag unless it looks like a
    # common English word: verb forms (-ed, -ing, -ise/-ize, -tion), adverbs (-ly),
    # nouns (-ment, -ness, -ful, -tion, -ure, -ance, -ence, -al), or very short words
    _ENGLISH_SUFFIXES = (
        "ed", "ing", "ised", "ized", "ise", "ize",
        "tion", "sion", "ly", "ment", "ness", "ful",
        "ure", "ance", "ence", "al", "ble", "nt",
        "lt", "nd", "rn", "wn",  # past-tense irregulars: built, found, worn, drawn
    )
    if has_lower_in_rest and not has_upper_in_rest:
        wl = w.lower()
        if any(wl.endswith(s) for s in _ENGLISH_SUFFIXES):
            return False
        # Require minimum length to avoid flagging common short proper nouns
        # that are also common words (Go, Rust are exceptions handled by skills list)
        if len(w) < 5:
            return False
        return True
    return False


def _guard_bullet(bullet: dict, allowed_tokens: set[str]) -> dict:
    """Revert a tailored bullet if it introduces unknown tech tokens."""
    fabricated = [
        w for w in bullet["tailored"].split()
        if _looks_like_tech(w) and _strip_punct(w).lower() not in allowed_tokens
    ]
    if fabricated:
        return {"original": bullet["original"], "tailored": bullet["original"]}
    return bullet


def _apply_hallucination_guard(rewritten: dict, parsed_json: dict) -> dict:
    """Post-process rewritten resume: revert bullets that introduce unknown tokens."""
    skill_tokens = _known_tokens(parsed_json)

    for section in ("experience", "projects", "education"):
        roles = rewritten.get(section, [])
        orig_roles = parsed_json.get(section, [])
        for i, role in enumerate(roles):
            orig_role = orig_roles[i] if i < len(orig_roles) else {}
            orig_bullets = orig_role.get("bullets", [])
            # Original bullets may be plain strings or dicts (original/tailored)
            orig_bullet_texts = [
                b if isinstance(b, str) else b.get("original", "")
                for b in orig_bullets
            ]
            # Also collect from the rewritten bullets' original fields
            rewritten_originals = [
                b.get("original", "") for b in role.get("bullets", [])
                if isinstance(b, dict)
            ]
            all_originals = orig_bullet_texts + rewritten_originals
            # Allowed = skill tokens + every token from this role's originals
            role_tokens = skill_tokens | {
                _strip_punct(w).lower() for text in all_originals for w in text.split()
            }
            role["bullets"] = [
                _guard_bullet(b, role_tokens) for b in role.get("bullets", [])
            ]

    return rewritten


# ---------------------------------------------------------------------------
# Prompt
# ---------------------------------------------------------------------------

_PROMPT_TEMPLATE = """\
You are an expert resume writer. Rewrite the candidate's resume bullets to \
target the job described below.

DISTILLED JD:
{distilled_jd_json}

CANDIDATE RESUME (full JSON):
{parsed_json}

RULES — follow all four exactly:

1. NO FABRICATION: Do not introduce any technology, tool, metric, or \
responsibility that does not appear in the original bullet or elsewhere in \
the same role's bullet list. You may rephrase, re-emphasise, and reframe. \
You may combine context from sibling bullets within the same role. \
You must not invent.

2. TRIM & ENRICH: For each bullet, assess its relevance to the target \
competencies. High-relevance bullets: enrich with JD-aligned framing, lead \
with strong action verbs that match the JD's tone, weave in keywords \
naturally. Low-relevance bullets: shorten to the core functional statement \
— keep the fact, remove elaboration. Every role must retain at least 2 \
full-length bullets.

3. TONE MATCHING: Maintain the same tense, voice, and approximate sentence \
length as the original bullets. The tailored resume should read as one \
coherent document, not a patchwork of different writing styles.

4. NO-HALLUCINATION ANCHOR: Here is the candidate's complete skills list: \
{skills_json}. If a tailored bullet would reference a technology not on \
this list and not mentioned in the original bullets for that role, revert \
to the original bullet.

Return the COMPLETE resume JSON in the SAME structure as the input, but \
with every bullet replaced by an object: \
{{"original": "<original text>", "tailored": "<rewritten text>"}}.

Return ONLY valid JSON, no markdown fences."""


# ---------------------------------------------------------------------------
# Public function
# ---------------------------------------------------------------------------

def rewrite_resume(parsed_json: dict, distilled_jd: dict) -> dict:
    """Rewrite every resume bullet to target the distilled JD.

    Returns the full resume dict with the same structure as *parsed_json*,
    except every bullet string is replaced by
    ``{"original": str, "tailored": str}``.

    Post-processing applies a hallucination guard: any bullet whose tailored
    text introduces tokens not found in the skills list or the role's own
    original bullets is reverted to the original.
    """
    skills = parsed_json.get("skills", {})
    prompt = _PROMPT_TEMPLATE.format(
        distilled_jd_json=json.dumps(distilled_jd, indent=2),
        parsed_json=json.dumps(parsed_json, indent=2),
        skills_json=json.dumps(skills),
    )

    raw = generate_with_rotation(
        model=settings.gemini_generation_model,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=_RewrittenResume,
            temperature=0.35,
        ),
        contents=prompt,
    )

    # Validate structure then convert back to plain dict
    validated = _RewrittenResume.model_validate_json(raw)
    rewritten = validated.model_dump()

    # Merge non-bullet fields back from parsed_json (name, contact, skills, etc.)
    merged = dict(parsed_json)
    for section in ("experience", "projects", "education"):
        if section in rewritten:
            # Preserve all non-bullet metadata from original roles
            orig_roles = parsed_json.get(section, [])
            new_roles = rewritten[section]
            merged_roles = []
            for i, new_role in enumerate(new_roles):
                base = dict(orig_roles[i]) if i < len(orig_roles) else {}
                base["bullets"] = new_role["bullets"]
                merged_roles.append(base)
            merged[section] = merged_roles

    return _apply_hallucination_guard(merged, parsed_json)

from __future__ import annotations


def reorder_skills(
    skills: dict[str, list[str]],
    jd_keywords: list[str],
) -> dict[str, list[str]]:
    """Within each category, move JD-matching skills to the front.

    Preserves original order within matched and unmatched groups.
    Matching is case-insensitive. Category order is unchanged.
    """
    lowered = {kw.lower() for kw in jd_keywords}
    result: dict[str, list[str]] = {}
    for category, skill_list in skills.items():
        matched = [s for s in skill_list if s.lower() in lowered]
        unmatched = [s for s in skill_list if s.lower() not in lowered]
        result[category] = matched + unmatched
    return result

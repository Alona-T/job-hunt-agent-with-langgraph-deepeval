"""Plain-text formatting shared by every notifier."""

from __future__ import annotations

from ..models import Analysis, Bucket

HEADINGS = {
    Bucket.TOP: "Top matches (CAD 150k+)",
    Bucket.MAYBE: "Maybe (CAD 130k-150k)",
    Bucket.UNKNOWN: "Salary not posted",
}


def salary_text(a: Analysis) -> str:
    s = a.salary
    if s.top is None:
        return "salary not posted"
    if s.min_cad and s.max_cad and s.min_cad != s.max_cad:
        return f"CAD {s.min_cad / 1000:,.0f}k-{s.max_cad / 1000:,.0f}k"
    return f"CAD {s.top / 1000:,.0f}k"


def format_job(a: Analysis) -> str:
    j = a.job
    lines = [
        f"{j.title} at {j.company}",
        f"{salary_text(a)} | {a.work_mode.value} | {j.location or 'location not given'}",
        f"Fit {a.fit_score}/100" + (f": {a.fit_reasons[0]}" if a.fit_reasons else ""),
    ]
    if j.url:
        lines.append(j.url)
    return "\n".join(lines)


def format_digest(analyses: list[Analysis]) -> str:
    if not analyses:
        return "No new matching jobs today."
    parts = [f"{len(analyses)} new jobs"]
    for bucket, heading in HEADINGS.items():
        group = [a for a in analyses if a.bucket == bucket]
        if group:
            parts.append(f"\n== {heading} ==")
            parts.extend(format_job(a) + "\n" for a in group)
    return "\n".join(parts).strip()

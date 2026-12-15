"""Combine the extractors into one report with a fit score and tailoring notes."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from . import rules, skills


@dataclass
class Report:
    title: str
    eligible: str               # yes / no / unclear
    eligibility_evidence: str
    timezone: str               # ok / hard / unknown
    overlap_hours: float | None
    timezone_evidence: str
    seniority: str
    min_years: int | None
    requires_enrollment: bool
    matched_skills: list[str]
    missing_skills: list[str]
    fit_score: int
    fit_reason: str
    tailor: list[str]
    source: str = "rules"       # "rules" or "llm"

    def to_dict(self) -> dict:
        return asdict(self)


SENIORITY_POINTS = {"intern": 30, "junior": 30, "unspecified": 20, "mid": 8, "senior": 0}
TZ_POINTS = {"ok": 10, "unknown": 5, "hard": 0}


def score(elig: str, level: str, tz: str, matched: list[str], missing: list[str]) -> tuple[int, str]:
    if elig == "no":
        return 0, "Location rule excludes Türkiye/Egypt."
    wanted = len(matched) + len(missing)
    coverage = len(matched) / wanted if wanted else 0.5
    pts = 60 * coverage + SENIORITY_POINTS[level] + TZ_POINTS[tz]
    if elig == "unclear":
        pts *= 0.7
    reason = (f"skills {len(matched)}/{wanted or '?'}, level {level}, time zone {tz}"
              + (", location unclear (x0.7)" if elig == "unclear" else ""))
    return round(pts), reason


def tailoring(rep: Report, profile: dict) -> list[str]:
    if rep.eligible == "no":
        return ["Skip: the listing's location rule excludes you (see evidence)."]
    notes = []
    if rep.matched_skills:
        notes.append("Lead the CV summary and first project bullet with: "
                     + ", ".join(rep.matched_skills[:4]) + ".")
    learning = set(profile.get("learning", []))
    near = [s for s in rep.missing_skills if s in learning]
    far = [s for s in rep.missing_skills if s not in learning]
    if near:
        notes.append("Gaps you are already working on, so name the project where you use them: "
                     + ", ".join(near) + ".")
    if far:
        notes.append("Gaps not in your plan: " + ", ".join(far)
                     + ". Don't claim them; apply only if fit is still 50+.")
    if rep.eligible == "unclear":
        notes.append("Location is unclear: ask the recruiter whether candidates in Türkiye can be hired "
                     "directly or as a contractor (e.g. through an employer-of-record).")
    if rep.timezone == "hard":
        notes.append("Time-zone overlap is short: state your working hours in UTC in the cover note.")
    if rep.requires_enrollment:
        notes.append("Requires current enrollment: apply before your graduation in January 2027.")
    if rep.seniority in ("mid", "senior"):
        notes.append("Asks for more experience than you have; apply only if everything else fits.")
    return notes


def check(text: str, profile: dict, title: str = "") -> Report:
    e = rules.eligibility(text)
    tz = rules.timezone(text, profile.get("home_utc_offset", 3), profile.get("min_overlap_hours", 4))
    s = rules.seniority(text, title)
    matched, missing = skills.match(text, profile)
    fit, why = score(e.verdict, s.level, tz.verdict, matched, missing)
    rep = Report(title or text.strip().splitlines()[0][:80], e.verdict, e.evidence, tz.verdict,
                 tz.overlap_hours, tz.evidence, s.level, s.min_years, s.requires_enrollment,
                 matched, missing, fit, why, [])
    rep.tailor = tailoring(rep, profile)
    return rep

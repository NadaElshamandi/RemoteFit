"""Command line: `python -m remotefit check ...` and `python -m remotefit eval ...`."""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

from . import core, llm, skills
from .evaluate import run_eval


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag in ("p", "br", "li", "div", "h1", "h2", "h3", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    p = _Text()
    p.feed(html)
    lines = (" ".join(l.split()) for l in "".join(p.parts).splitlines())
    return "\n".join(l for l in lines if l)


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (remotefit)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")
    return html_to_text(raw) if "<html" in raw[:2000].lower() else raw


def render(rep: core.Report) -> str:
    mark = {"yes": "YES", "no": "NO", "unclear": "UNCLEAR"}[rep.eligible]
    out = [f"{rep.title}",
           f"  Eligible from Türkiye/Egypt: {mark}  ({rep.source})",
           f"    evidence: {rep.eligibility_evidence or '— no location line found'}",
           f"  Time zone: {rep.timezone}"
           + (f", {rep.overlap_hours:g} h overlap" if rep.overlap_hours is not None else ""),
           f"  Level: {rep.seniority}"
           + (f", {rep.min_years}+ years" if rep.min_years is not None else "")
           + (", REQUIRES ENROLLMENT" if rep.requires_enrollment else ""),
           f"  Skills matched: {', '.join(rep.matched_skills) or '—'}",
           f"  Skills missing: {', '.join(rep.missing_skills) or '—'}",
           f"  Fit: {rep.fit_score}/100  ({rep.fit_reason})",
           "  Tailor:"]
    out += [f"    - {t}" for t in rep.tailor] or ["    - nothing specific"]
    return "\n".join(out)


def cmd_check(a) -> int:
    profile = skills.load_profile(a.profile)
    if a.url:
        try:
            text = fetch(a.url)
        except Exception as exc:
            print(f"Could not fetch {a.url}: {exc}. Save the listing text to a file instead.", file=sys.stderr)
            return 2
    elif a.file and a.file != "-":
        text = Path(a.file).read_text(encoding="utf-8")
    else:
        text = sys.stdin.read()
    if not text.strip():
        print("No listing text. Pass a file, --url, or pipe text in.", file=sys.stderr)
        return 2
    rep = core.check(text, profile, a.title or "")
    if a.llm:
        if not llm.configured():
            print("LLM mode needs REMOTEFIT_LLM_BASE_URL, _API_KEY and _MODEL; using rules.", file=sys.stderr)
        else:
            try:
                d = llm.extract(text)
                rep.eligible, rep.eligibility_evidence = d["eligible"], d.get("evidence", "")
                rep.seniority = d.get("seniority", rep.seniority)
                rep.source = "llm"
                rep.fit_score, rep.fit_reason = core.score(rep.eligible, rep.seniority, rep.timezone,
                                                           rep.matched_skills, rep.missing_skills)
                rep.tailor = core.tailoring(rep, profile)
            except Exception as exc:  # network, quota, bad JSON, invented evidence
                print(f"LLM answer rejected ({exc}); using rules.", file=sys.stderr)
    print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2) if a.json else render(rep))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="remotefit",
                                 description="Check whether a job listing is open to you, and how well you fit.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check one listing")
    c.add_argument("file", nargs="?", help="text file with the listing ('-' or nothing = stdin)")
    c.add_argument("--url", help="fetch the listing from a URL (pages built with JavaScript may come back empty)")
    c.add_argument("--title", help="job title, if the text doesn't start with it")
    c.add_argument("--profile", help="path to your profile.json (default: the bundled one)")
    c.add_argument("--llm", action="store_true", help="use an OpenAI-compatible LLM for eligibility")
    c.add_argument("--json", action="store_true", help="print JSON instead of text")
    c.set_defaults(func=cmd_check)
    e = sub.add_parser("eval", help="score the extractor against labelled listings (JSONL)")
    e.add_argument("labels", help="JSONL file: one {id, text, eligible, seniority} per line")
    e.add_argument("--llm", action="store_true", help="evaluate LLM mode instead of rules")
    e.add_argument("--show-errors", action="store_true")
    e.set_defaults(func=lambda a: run_eval(a.labels, a.llm, a.show_errors))
    a = ap.parse_args(argv)
    return a.func(a)

"""Optional LLM extraction through any OpenAI-compatible /chat/completions endpoint.

Set REMOTEFIT_LLM_BASE_URL, REMOTEFIT_LLM_API_KEY and REMOTEFIT_LLM_MODEL.
The model's evidence must be a quote from the listing; if it is not, the answer is
rejected and the rules result is kept. That guard is the point: an LLM that invents
an eligibility line is worse than no LLM.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request

PROMPT = """You read job listings for a candidate who lives in Türkiye (UTC+3) and can only
work from Türkiye or Egypt. Return JSON only, with these keys:
  "eligible": "yes" | "no" | "unclear"   (can she apply from Türkiye/Egypt?)
  "evidence": the exact sentence from the listing that decides it, copied word for word, or "" if none
  "seniority": "intern" | "junior" | "mid" | "senior" | "unspecified"
Rules: "US only", "must reside in X" (X not Türkiye/Egypt/EMEA/worldwide), or "authorized to work in X"
mean "no". "Anywhere", "worldwide", "EMEA" or naming Türkiye/Egypt mean "yes". "Europe" alone is "unclear".

LISTING:
"""


class LLMError(RuntimeError):
    pass


def configured() -> bool:
    return all(os.environ.get(k) for k in
               ("REMOTEFIT_LLM_BASE_URL", "REMOTEFIT_LLM_API_KEY", "REMOTEFIT_LLM_MODEL"))


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def parse(content: str, listing: str) -> dict:
    """Parse the model reply and check the evidence is really in the listing."""
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        raise LLMError("no JSON object in reply")
    data = json.loads(m.group(0))
    if data.get("eligible") not in ("yes", "no", "unclear"):
        raise LLMError(f"bad 'eligible' value: {data.get('eligible')!r}")
    ev = data.get("evidence") or ""
    if ev and _norm(ev) not in _norm(listing):
        raise LLMError("evidence is not a quote from the listing")
    if data["eligible"] != "unclear" and not ev:
        raise LLMError("a yes/no verdict needs evidence")
    return data


def extract(listing: str, timeout: float = 30) -> dict:
    base = os.environ["REMOTEFIT_LLM_BASE_URL"].rstrip("/")
    body = json.dumps({
        "model": os.environ["REMOTEFIT_LLM_MODEL"],
        "temperature": 0,
        "messages": [{"role": "user", "content": PROMPT + listing[:12000]}],
    }).encode()
    req = urllib.request.Request(base + "/chat/completions", data=body, headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer " + os.environ["REMOTEFIT_LLM_API_KEY"],
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        reply = json.load(resp)
    return parse(reply["choices"][0]["message"]["content"], listing)

"""Measure extraction accuracy on a labelled JSONL file."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from . import llm, rules

LABELS = ("yes", "no", "unclear")


def predict(text: str, use_llm: bool) -> tuple[str, str]:
    if use_llm:
        try:
            d = llm.extract(text)
            return d["eligible"], d.get("seniority", "unspecified")
        except Exception:
            return "unclear", "unspecified"   # count failures as misses, not crashes
    return rules.eligibility(text).verdict, rules.seniority(text).level


def run_eval(path: str, use_llm: bool = False, show_errors: bool = False) -> int:
    rows = [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
    if use_llm and not llm.configured():
        print("LLM mode needs REMOTEFIT_LLM_BASE_URL, _API_KEY and _MODEL.")
        return 2
    confusion: Counter = Counter()
    sen_ok = sen_n = 0
    errors = []
    for r in rows:
        elig, level = predict(r["text"], use_llm)
        confusion[(r["eligible"], elig)] += 1
        if elig != r["eligible"]:
            errors.append((r["id"], r["eligible"], elig))
        if "seniority" in r:
            sen_n += 1
            sen_ok += level == r["seniority"]
    n = len(rows)
    correct = sum(v for (gold, pred), v in confusion.items() if gold == pred)
    # The costly mistake: saying "yes" to a listing you cannot take.
    false_yes = sum(v for (gold, pred), v in confusion.items() if pred == "yes" and gold != "yes")
    print(f"Mode: {'llm' if use_llm else 'rules'}   Listings: {n}")
    print(f"Eligibility accuracy: {correct}/{n} = {correct / n:.0%}")
    print(f"False 'yes' (would waste an application): {false_yes}")
    if sen_n:
        print(f"Seniority accuracy: {sen_ok}/{sen_n} = {sen_ok / sen_n:.0%}")
    print("\n| gold \\ predicted | " + " | ".join(LABELS) + " |")
    print("|---|" + "---|" * len(LABELS))
    for g in LABELS:
        print(f"| {g} | " + " | ".join(str(confusion[(g, p)]) for p in LABELS) + " |")
    if show_errors and errors:
        print("\nMisses:")
        for i, g, p in errors:
            print(f"  {i}: expected {g}, got {p}")
    return 0

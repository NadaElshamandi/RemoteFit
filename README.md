# RemoteFit

**Is this job listing actually open to me, and how well do I fit it?**

Most "remote" jobs are limited to one country. RemoteFit reads a job listing and tells you:

- whether you can apply from **Türkiye or Egypt**, quoting the exact sentence that decides it
- how many working hours you would share with the team's time zone (from UTC+3)
- the seniority it asks for, and whether it requires current university enrollment
- which of your skills it asks for and which it lacks
- a 0–100 fit score and what to tailor in your application

It runs on Python 3.10+ with **no dependencies**. An optional LLM mode uses any OpenAI-compatible API. It's guarded so the model can't invent an eligibility line.

```text
$ python -m remotefit check data/examples/us_only_backend.txt
Backend Engineer
  Eligible from Türkiye/Egypt: NO  (rules)
    evidence: Remote - US only.
  Time zone: hard, 1 h overlap
  Level: mid, 3+ years
  Skills matched: python
  Skills missing: aws
  Fit: 0/100  (Location rule excludes Türkiye/Egypt.)
  Tailor:
    - Skip: the listing's location rule excludes you (see evidence).
```

## Quick start

```bash
git clone https://github.com/NadaElshamandi/remotefit.git && cd remotefit
python -m remotefit check data/examples/emea_junior_fullstack.txt   # a file
pbpaste | python -m remotefit check                                 # text you copied (macOS)
python -m remotefit check --url "https://example.com/jobs/123"      # a page (JS-only pages come back empty)
python -m remotefit check listing.txt --json                        # machine-readable
python -m unittest discover -s tests                                # 31 tests
```

Edit `remotefit/profile.json` to change your skills, your UTC offset, your working window and the minimum overlap.

## How it works

```
listing text ──► rules.py ─┬─ eligibility: sentences → location patterns → yes / no / unclear + evidence
                           ├─ time zone:   tz names / UTC offsets → overlap hours with 09:00–21:00 UTC+3
                           └─ seniority:   title words, "N+ years", enrollment phrases
             ──► skills.py ── listing skills ∩ profile.json
             ──► core.py ──── fit score + tailoring notes
   (optional) llm.py ─────── OpenAI-compatible call → JSON → evidence must be a quote from the listing,
                             or the answer is rejected and the rules result is kept
```

The precedence for eligibility is: an explicit mention of Türkiye/Egypt > a restriction to another place > worldwide/EMEA > "Europe" (unclear).

## Evaluation

`python -m remotefit eval <labels.jsonl>` prints accuracy, a confusion table, and the number of **false "yes"** answers. A false "yes" is the expensive mistake: it sends you to a job you can't take.

| Set | Listings | Eligibility accuracy | False "yes" |
| --- | --- | --- | --- |
| `data/synthetic_labels.jsonl` (written alongside the rules) | 20 | 100% | 0 |
| `data/holdout_synthetic.jsonl` (written after, not used for tuning) | 10 | 70% | 0 |
| Real listings you label (`data/real_labels.jsonl`) | — | *to do* | — |

The 100% figure means little: the same person wrote those cases and the rules. The held-out 70% is the honest baseline. Its misses are "people living in North America", "work authorization in Germany" (a place word outside the patterns) and "UTC-3 to UTC+3" (a time-zone range used as a location rule). **Next step:** label 40 real listings, report rules vs LLM mode on them, and put that table here.

## LLM mode (optional)

```bash
export REMOTEFIT_LLM_BASE_URL="https://api.groq.com/openai/v1"   # or another OpenAI-compatible endpoint
export REMOTEFIT_LLM_API_KEY="..."
export REMOTEFIT_LLM_MODEL="..."                                  # copy an exact model ID from the provider console
python -m remotefit check listing.txt --llm
python -m remotefit eval data/real_labels.jsonl --llm
```

Free tiers and their limits change often, so check the provider's console before relying on one. Don't send personal data to a free tier that may use inputs for training.

## Limits

- Rules are English-only. Turkish listings ("Türkiye'de ikamet", "uzaktan") are not handled yet.
- Daylight-saving time is ignored (standard offsets are used).
- `--url` reads the HTML the server sends; listings rendered by JavaScript come back empty. Paste the text instead.
- Skill matching is keyword-based. "Experience with modern frontends" won't match "react".

## Project layout

```
remotefit/   rules.py  skills.py  core.py  llm.py  evaluate.py  cli.py  profile.json
tests/       test_remotefit.py   (31 tests, incl. a local stub of an OpenAI-compatible server)
data/        examples/*.txt  synthetic_labels.jsonl  holdout_synthetic.jsonl   (all synthetic)
```

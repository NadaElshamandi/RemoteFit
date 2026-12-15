"""Rule-based extraction: location eligibility, time zone, seniority, enrollment.

Every verdict carries the sentence it came from, so you can check it by eye.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Places the candidate can legally work from (lower case).
HOME_PLACES = ["türkiye", "turkiye", "turkey", "istanbul", "ankara", "izmir",
               "egypt", "cairo", "alexandria"]
# Regions that normally include Türkiye and Egypt.
HOME_REGIONS = ["emea", "mena", "middle east", "europe, middle east and africa",
                "europe, the middle east and africa"]
WORLDWIDE = ["anywhere in the world", "work from anywhere", "worldwide", "globally",
             "any country", "any location", "location: anywhere", "remote (anywhere)",
             "remote - anywhere", "fully distributed across the globe"]
# Countries/regions that exclude the candidate when a listing is limited to them.
OTHER_PLACES = [
    "united states", "usa", "u.s.", "us", "canada", "united kingdom", "uk", "ireland",
    "germany", "france", "spain", "portugal", "netherlands", "poland", "romania",
    "india", "pakistan", "philippines", "brazil", "mexico", "latin america", "latam",
    "australia", "new zealand", "singapore", "malaysia", "indonesia", "japan",
    "european union", "eu", "eea", "north america", "americas", "apac", "asia",
    "uae", "united arab emirates", "saudi arabia", "israel", "nigeria", "kenya",
    "south africa", "argentina", "colombia", "chile", "sweden", "denmark", "norway",
    "finland", "italy", "switzerland", "austria", "belgium", "czech republic",
]
AMBIGUOUS_REGIONS = ["europe", "cet", "european time zones"]

# Standard (non-DST) UTC offsets for common time-zone names.
TZ_OFFSETS = {
    "pst": -8, "pt": -8, "pacific": -8, "mst": -7, "mountain": -7,
    "cst": -6, "central time": -6, "est": -5, "et": -5, "eastern": -5,
    "gmt": 0, "utc": 0, "bst": 1, "cet": 1, "cest": 2, "central european": 1,
    "eet": 2, "eastern european": 2, "trt": 3, "turkey time": 3,
    "gst": 4, "gulf": 4, "ist": 5.5, "sgt": 8, "aest": 10,
}

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_SPLIT.split(text) if s.strip()]


def _has_word(haystack: str, needle: str) -> bool:
    """Whole-word / whole-phrase match, so 'us' does not match 'focus'."""
    return re.search(r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])", haystack) is not None


def _places_in(fragment: str) -> tuple[bool, bool]:
    """Return (mentions home place or region or worldwide, mentions another place)."""
    home = any(_has_word(fragment, p) for p in HOME_PLACES + HOME_REGIONS) or any(
        w in fragment for w in WORLDWIDE)
    other = any(_has_word(fragment, p) for p in OTHER_PLACES)
    return home, other


@dataclass
class Signal:
    kind: str        # "home", "worldwide", "region", "restricted", "ambiguous"
    sentence: str


@dataclass
class Eligibility:
    verdict: str                 # "yes", "no", "unclear"
    evidence: str                # the sentence that decided it ("" if none)
    signals: list[Signal] = field(default_factory=list)


RESTRICT_PATTERNS = [
    # "must reside in X", "must be based in X", "candidates located in X"
    re.compile(r"(?:must|need to|required to|should)\s+(?:currently\s+)?(?:be\s+)?"
               r"(?:reside|live|be based|based|be located|located|be a resident)\s+(?:in|within)\s+(?P<place>[^.;\n]+)"),
    re.compile(r"(?:open|available)\s+(?:only\s+)?to\s+(?:candidates|applicants|people|residents)\s+"
               r"(?:who are\s+)?(?:based|located|residing|living)?\s*(?:in|across|from|within)\s+(?P<place>[^.;\n]+)"),
    re.compile(r"(?:authori[sz]ed|eligible|legally able|right|permission|permit)\s+to\s+work\s+in\s+(?P<place>[^.;\n]+)"),
    re.compile(r"(?P<place>[a-z. ]{2,30})\s+work\s+(?:authori[sz]ation|permit)\s+(?:is\s+)?required"),
    re.compile(r"(?P<place>[a-z. ]{2,25})[- ]only\b"),
    re.compile(r"(?:location|hiring in|we hire in|open to candidates in)\s*:?\s*(?P<place>[^.;\n]+)"),
    re.compile(r"remote\s*[-–—(:,/]\s*(?P<place>[a-z .,/&]+)"),
]


NEGATION = r"(?:\bnot\b|\bexcept\b|\bexcluding\b|\bexcludes\b|\bcannot\b|\bcan't\b|\bunable to\b|\bno longer\b)"


def _negated(sent: str, places: list[str]) -> bool:
    """True when a negation word comes shortly before a home place ("not hiring in Egypt")."""
    return any(re.search(NEGATION + r"[^.;]{0,40}?(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])", sent)
               for p in places)


def eligibility(text: str) -> Eligibility:
    signals: list[Signal] = []
    for orig in _sentences(text):
        sent = orig.lower()
        if any(w in sent for w in WORLDWIDE):
            signals.append(Signal("worldwide", orig))
        for pat in RESTRICT_PATTERNS:
            for m in pat.finditer(sent):
                place = m.group("place")
                home, other = _places_in(place)
                if home and _negated(sent, HOME_PLACES + HOME_REGIONS):
                    signals.append(Signal("restricted", orig))
                elif home:
                    kind = "home" if any(_has_word(place, p) for p in HOME_PLACES) else "region"
                    if any(w in place for w in WORLDWIDE):
                        kind = "worldwide"
                    signals.append(Signal(kind, orig))
                elif other:
                    signals.append(Signal("restricted", orig))
                elif any(_has_word(place, a) for a in AMBIGUOUS_REGIONS):
                    signals.append(Signal("ambiguous", orig))
        # Plain mentions of home places/regions anywhere in a sentence about location.
        if re.search(r"remote|hybrid|on-?site|office|location|based|hire|hiring|time ?zone|countr|region|candidates|applicants|open to", sent):
            if _negated(sent, HOME_PLACES + HOME_REGIONS):
                signals.append(Signal("restricted", orig))
            elif any(_has_word(sent, p) for p in HOME_PLACES):
                signals.append(Signal("home", orig))
            elif any(_has_word(sent, r) for r in HOME_REGIONS):
                signals.append(Signal("region", orig))
            elif any(_has_word(sent, a) for a in AMBIGUOUS_REGIONS):
                signals.append(Signal("ambiguous", orig))

    def first(kind: str) -> Signal | None:
        return next((s for s in signals if s.kind == kind), None)

    # Precedence: explicit home > restriction > worldwide/region > ambiguous.
    for kind, verdict in (("home", "yes"), ("restricted", "no"), ("worldwide", "yes"),
                          ("region", "yes"), ("ambiguous", "unclear")):
        s = first(kind)
        if s:
            return Eligibility(verdict, s.sentence, signals)
    return Eligibility("unclear", "", signals)


# ---------------------------------------------------------------- time zone
TZ_RANGE = re.compile(r"(?:±|\+/-|plus or minus|within)\s*(?P<n>\d+)\s*hours?\s*(?:of|from)\s*"
                      r"(?P<tz>[a-z ]+?)(?:\s*\(|[.,;\n]|$)")
UTC_OFFSET = re.compile(r"\b(?:utc|gmt)\s*(?P<sign>[+-−])\s*(?P<h>\d{1,2})(?::?(?P<m>\d{2}))?")
OVERLAP_HOURS = re.compile(r"(?P<n>\d+)\+?\s*hours?\s*(?:of\s+)?overlap")


@dataclass
class TimeZone:
    verdict: str          # "ok", "hard", "unknown"
    overlap_hours: float | None
    evidence: str


def _offset_for(name: str) -> float | None:
    name = name.strip()
    m = UTC_OFFSET.search(name)
    if m:
        sign = -1 if m.group("sign") in "-−" else 1
        return sign * (int(m.group("h")) + int(m.group("m") or 0) / 60)
    for key, off in TZ_OFFSETS.items():
        if _has_word(name, key):
            return off
    return None


def overlap(employer_offset: float, home_offset: float = 3.0,
            employer_day=(9, 17), home_day=(9, 21)) -> float:
    """Hours both sides are working, in UTC."""
    e0, e1 = employer_day[0] - employer_offset, employer_day[1] - employer_offset
    h0, h1 = home_day[0] - home_offset, home_day[1] - home_offset
    return max(0.0, min(e1, h1) - max(e0, h0))


def timezone(text: str, home_offset: float = 3.0, min_overlap: float = 4.0) -> TimeZone:
    for orig in _sentences(text):
        sent = orig.lower()
        m = TZ_RANGE.search(sent)
        if m:
            off = _offset_for(m.group("tz"))
            if off is not None:
                ok = abs(home_offset - off) <= int(m.group("n"))
                return TimeZone("ok" if ok else "hard", overlap(off, home_offset), orig)
    for orig in _sentences(text):
        sent = orig.lower()
        if not re.search(r"time ?zone|hours|overlap|work(ing)? (hours|day)|business hours|\b(?:utc|gmt)\b", sent):
            continue
        offs = []
        m = UTC_OFFSET.search(sent)
        if m:
            offs.append(_offset_for(m.group(0)))
        offs += [o for k, o in TZ_OFFSETS.items() if _has_word(sent, k)]
        offs = [o for o in offs if o is not None]
        if offs:
            worst = min(overlap(o, home_offset) for o in offs)
            need = OVERLAP_HOURS.search(sent)
            needed = float(need.group("n")) if need else min_overlap
            return TimeZone("ok" if worst >= needed else "hard", worst, orig)
    return TimeZone("unknown", None, "")


# ---------------------------------------------------------------- seniority
YEARS = re.compile(r"(?P<n>\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:years|yrs)")


@dataclass
class Seniority:
    level: str            # "intern", "junior", "mid", "senior", "unspecified"
    min_years: int | None
    requires_enrollment: bool
    evidence: str


def seniority(text: str, title: str = "") -> Seniority:
    low = text.lower()
    head = (title or low[:200]).lower()
    years = [int(m.group("n")) for m in YEARS.finditer(low) if int(m.group("n")) <= 15]
    min_years = min(years) if years else None
    enroll = bool(re.search(r"currently enrolled|pursuing a (?:bachelor|master|degree)|"
                            r"enrolled in a (?:bachelor|master|degree|university)|"
                            r"must be a (?:current )?student|returning to (?:school|university)", low))
    if re.search(r"\bintern(ship)?\b|\bstaj", head):
        level = "intern"
    elif re.search(r"\b(senior|sr\.?|staff|principal|lead|head of)\b", head):
        level = "senior"
    elif re.search(r"\b(junior|jr\.?|entry[- ]level|graduate|new grad|associate)\b", head):
        level = "junior"
    elif min_years is not None:
        level = "junior" if min_years <= 1 else ("mid" if min_years <= 3 else "senior")
    else:
        level = "unspecified"
    if level == "junior" and min_years is not None and min_years >= 3:
        level = "mid"
    ev = next((s for s in _sentences(low) if YEARS.search(s)), head.strip()[:120])
    return Seniority(level, min_years, enroll, ev)

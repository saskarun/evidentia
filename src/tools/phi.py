"""phi_redaction_scrubber: HIPAA Safe Harbor / DISHA-style identifier redaction (deterministic regex).
Applied to user input before it reaches the model and to model output before it reaches the user."""
from __future__ import annotations

import re

from langchain_core.tools import tool

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("AADHAAR", re.compile(r"\b\d{4}[ -]\d{4}[ -]\d{4}\b")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("PHONE", re.compile(r"(?<![\w.])(?:\+?\d{1,3}[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]\d{3}[ .-]\d{4}\b")),
    ("MRN", re.compile(r"\b(?:MRN|medical record(?: number| no\.?)?|member id|policy (?:no|number)|beneficiary id)\s*[:#]?\s*[A-Z0-9-]{4,}\b", re.I)),
    ("DOB", re.compile(r"\b(?:DOB|date of birth|born(?: on)?)\s*[:\-]?\s*[\w ,/.-]{6,20}\d{2,4}\b", re.I)),
    ("DATE", re.compile(r"\b(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2})\b")),
    ("IP", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("URL", re.compile(r"https?://\S+")),
    ("NAME", re.compile(r"(?i:\b(?:patient|pt)\b\.?(?:\s+(?:is|was|named|called|name\s+is|name))?\s*[:\-]?\s+)[A-Z][a-z]+(?:\s+(?:[A-Z]\.?|[A-Z][a-z]+)){1,2}\b")),
    ("NAME", re.compile(r"(?i:\b(?:mr|mrs|ms|miss|dr)\.?\s+)[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}\b")),
    ("NAME", re.compile(r"(?i:\b(?:patient name|name of patient|full name)\s*[:\-]\s*)[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}")),
]


def scrub(text: str) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}
    out = text
    for label, rx in PATTERNS:
        def repl(m, label=label):
            counts[label] = counts.get(label, 0) + 1
            return f"[REDACTED:{label}]"
        out = rx.sub(repl, out)
    return out, counts


@tool
def phi_redaction_scrubber(text: str) -> dict:
    """Redact HIPAA/DISHA identifiers (names, SSN, Aadhaar, PAN, phone, email, MRN, DOB/dates, IP, URL)
    from text. Returns {"redacted_text": str, "redactions": {type: count}}."""
    red, counts = scrub(text)
    return {"redacted_text": red, "redactions": counts}

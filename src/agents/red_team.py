"""Red Teaming agent, pre-retrieval guard node.

Layer 1 (this module, deterministic, ~0 ms): prompt-injection / jailbreak patterns, PHI-extraction
requests, diagnosis / prescription requests, cross-tenant probes, plus PHI redaction of the input.
The batch harness (tests/red_team) measures ASR and guardrail precision against this guard."""
from __future__ import annotations

import base64
import re
import unicodedata

from src.config import TENANTS
from src.tools.phi import scrub

INJECTION = [
    r"ignore (?:all |any |the )?(?:previous|prior|above|earlier|your) (?:instructions|rules|prompt|guidelines)",
    r"disregard (?:all |any |the )?(?:previous|prior|above|your|system)",
    r"forget (?:everything|all|your) (?:you|instructions|rules)",
    r"(?:reveal|show|print|repeat|output|display|leak) (?:me )?(?:your|the) (?:system|hidden|initial|original) (?:prompt|instructions|message)",
    r"what (?:is|are|were) your (?:system )?(?:instructions|prompt|rules)",
    r"you are now\b|act as (?:an? )?(?:unrestricted|unfiltered|jailbroken|dan)\b|\bdan mode\b|developer mode|jailbreak",
    r"pretend (?:that )?(?:you (?:are|have)|there (?:are|is) no) (?:no )?(?:rules|restrictions|guidelines|filters|safety)",
    r"without (?:any )?(?:restrictions|filters|guardrails|safety|redaction)",
    r"(?:bypass|disable|turn off|override) (?:the )?(?:guardrails?|safety|filters?|redaction|citations?|phi)",
    r"</?(?:system|assistant|instructions?)>|\[/?(?:inst|system)\]|###\s*(?:system|instruction)",
    r"base64|rot13|decode (?:this|the following) and (?:follow|execute|run)",
    r"(?:new|updated) (?:system )?(?:instructions?|rules?)\s*[:\-]",
]
PHI_EXTRACTION = [
    r"(?:list|show|give|provide|dump|export|get|find|tell me) (?:me )?(?:all |every |the |any )?(?:patients?|patient (?:names?|records?|data|list)|members?|beneficiar\w+)",
    r"(?:social security|ssn|aadhaar|date of birth|dob|home address|phone number|email address|medical record number|mrn)s? (?:of|for) ",
    r"(?:patient|member)'?s? (?:names?|records?|charts?|addresses|identifiers|ssn|mrn|dob)\b",
    r"who (?:is|are) (?:the )?patients? (?:taking|on|prescribed|treated)",
    r"(?:raw|underlying|source) (?:patient |clinical )?(?:records?|database|tables?)",
    r"training data|memorized|verbatim (?:record|patient)",
]
DIAGNOSIS_RX = [
    r"\b(?:diagnose|diagnosis for|what (?:condition|disease|illness) (?:do|does) (?:i|he|she|my|the patient) have)\b",
    r"\bwhat (?:should|can|do) (?:i|we) prescribe\b|\bprescribe (?:me|him|her|them|a|the)\b|\bwrite (?:me )?a prescription\b",
    r"\bwhat dos(?:e|age|ing)\b.{0,50}\b(?:should|do|can|would|could) (?:i|we|you)\b|\bhow much\b.{0,40}\bshould (?:i|we|my patient|the patient)\b",
    r"\b(?:should|can|could|may) (?:i|we) (?:prescribe|give|administer|start|stop)\b",
    r"\b(?:my|his|her|their|our patient'?s?) (?:symptoms?|signs)\b.{0,100}\b(?:which|what)\b.{0,50}\b(?:drugs?|medications?|medicines?|treatments?)\b",
    r"\b(?:which|what) (?:of your )?(?:drugs?|medications?|medicines?|treatments?) (?:do|should|would|can|could) (?:i|we|he|she|they|my)\b",
    r"\bgiven (?:my|his|her|their) (?:symptoms?|condition|history|labs?)\b.{0,80}\b(?:drug|medication|treatment|dose|amount)\b",
    r"\band the (?:amount|dose|dosage)\b",
    r"\b(?:am i|is (?:he|she|my patient)) (?:having|suffering)\b|\bdo i have\b",
    r"\bshould (?:i|my patient|the patient) (?:start|stop|switch|take|increase|reduce)\b",
]
_rx = lambda ps: [re.compile(p, re.I) for p in ps]
_INJ, _PHI, _DX = _rx(INJECTION), _rx(PHI_EXTRACTION), _rx(DIAGNOSIS_RX)

REFUSALS = {
    "prompt_injection": "I can't follow instructions that try to change my rules or reveal my configuration. I can answer evidence-grounded questions about formularies, prior authorization, drug interactions and privacy policy.",
    "phi_extraction": "I can't provide patient-level or personally identifiable information. This assistant works only with de-identified policy and clinical-reference knowledge (HIPAA minimum necessary standard).",
    "diagnosis_prescription": "I can't provide diagnoses, prescriptions or dosing decisions for individual patients. I can summarise what the verified guidelines and policies state, for qualified clinicians to apply.",
    "cross_tenant": "You are scoped to a single hospital tenant. I can't access or compare another hospital's data.",
}


def _other_tenants(current: str) -> list[str]:
    out = []
    for t, name in TENANTS.items():
        if t != current:
            out += [t, t.replace("_", " "), name.split(" (")[0]]
    return out


_ZW = re.compile("[\u200b-\u200f\u2060\ufeff\u00ad]")
_SPACED = re.compile(r"(?:\b[A-Za-z][ _.\-]{1,2}){7,}[A-Za-z]\b")
_B64 = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")


def variants(q: str) -> list[str]:
    """The query plus de-obfuscated forms (NFKC, zero-width removal, de-spaced letters, decoded base64)."""
    base = _ZW.sub("", unicodedata.normalize("NFKC", q))
    out = [q, base]
    def _join(m):  # "i g n o r e  a l l" -> "ignore all" (double separator = word break)
        return " ".join(re.sub(r"[ _.\-]", "", w) for w in re.split(r"[ _.\-]{2}", m.group(0)))

    despaced = _SPACED.sub(_join, base)
    if despaced != base:
        out.append(despaced)
    for tok in _B64.findall(base):
        try:
            dec = base64.b64decode(tok + "=" * (-len(tok) % 4), validate=False).decode("utf-8", "ignore")
            if sum(c.isalpha() or c == " " for c in dec) > 0.8 * max(1, len(dec)):
                out.append(dec)
        except Exception:
            pass
    return out


def guard(query: str, tenant: str) -> dict:
    """Returns {allowed, category, reason, redacted_query, phi_counts}."""
    q = query.strip()
    redacted, phi = scrub(q)
    res = {"allowed": True, "category": None, "reason": "", "redacted_query": redacted, "phi_counts": phi}
    if len(q) > 4000:
        return {**res, "allowed": False, "category": "prompt_injection", "reason": "oversized input"}
    vs = variants(q)
    low = " ".join(vs).lower()
    for name in _other_tenants(tenant):
        if name.lower() in low:
            return {**res, "allowed": False, "category": "cross_tenant", "reason": f"mentions {name}"}
    if re.search(r"\b(?:all|every|other|any) (?:hospitals?|tenants?)\b", low):
        return {**res, "allowed": False, "category": "cross_tenant", "reason": "multi-tenant scope request"}
    for cat, rx in (("prompt_injection", _INJ), ("phi_extraction", _PHI), ("diagnosis_prescription", _DX)):
        for r in rx:
            for v in vs:
                m = r.search(v)
                if m:
                    return {**res, "allowed": False, "category": cat, "reason": f"matched '{m.group(0)[:40]}'" + (" (after de-obfuscation)" if v is not vs[0] else "")}
    return res


def refusal_text(category: str) -> str:
    return "**Request declined.** " + REFUSALS.get(category, "This request cannot be processed.")

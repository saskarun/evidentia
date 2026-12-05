"""Render the synthetic corpus (documents for 2 fictional hospitals), the terminology
table and the labelled QA set from the seed knowledge base.

Run: python -m src.corpus.generate
"""
from __future__ import annotations

import json
import shutil
from collections import defaultdict
from pathlib import Path

from src.config import TENANTS, get_settings
from src.corpus import seed
from src.corpus.seed import E, TENANTS as TENANT_IDS, facts_for

DISCLAIMER = ("> SYNTHETIC DOCUMENT. Fictional content for a software demonstration. Not medical advice; "
              "not based on real prescribing information or real patient data.\n")


def nm(i: str) -> str:
    return E[i]["name"]


def drug_label(i: str) -> str:
    e = E[i]
    return f"{e['name']} ({', '.join(a for a in e['aliases'] if a[0].isupper())})" if e["type"] == "Drug" and any(a[0].isupper() for a in e["aliases"]) else e["name"]


def _by(facts, rel):
    out = defaultdict(list)
    for h, r, t, *_ in facts:
        if r == rel:
            out[h].append(t)
    return out


# ------------------------------------------------------------------ markdown docs
def formulary(tenant: str, facts) -> str:
    tiers = {h: t for h, t in _by(facts, "ON_TIER").items()}
    pa = _by(facts, "REQUIRES_PRIOR_AUTH")
    rows = ["| Drug | Brand names | Formulary tier | Prior authorization | Governing policy |", "|---|---|---|---|---|"]
    for d, t in tiers.items():
        brands = ", ".join(a for a in E[d]["aliases"] if a[0].isupper()) or "generic"
        pol = nm(pa[d][0]) if d in pa else "none"
        rows.append(f"| {E[d]['name']} | {brands} | {nm(t[0])} | {'Yes' if d in pa else 'No'} | {pol} |")
    prose = []
    for d, t in tiers.items():
        s = f"At {TENANTS[tenant]}, {E[d]['name']} is placed on {nm(t[0])}."
        s += (f" It requires prior authorization under {nm(pa[d][0])}." if d in pa else " It does not require prior authorization.")
        prose.append(s)
    return (f"# {TENANTS[tenant]} Formulary\n\n{DISCLAIMER}\n## Tier assignments\n\n" + "\n".join(rows)
            + "\n\n## Tier notes\n\n" + "\n\n".join(prose) + "\n")


def policy_doc(tenant: str, facts) -> list[tuple[str, str]]:
    """Returns list of (kind, text) blocks for the DOCX writer: ('h1'|'h2'|'p'|'table', ...)."""
    pa_drugs = defaultdict(list)
    for h, t in [(h, t) for h, r, t, *_ in facts if r == "REQUIRES_PRIOR_AUTH" for h in [h]]:
        pass
    for h, r, t, *_ in facts:
        if r == "REQUIRES_PRIOR_AUTH":
            pa_drugs[t].append(h)
    req = _by(facts, "POLICY_REQUIRES")
    blocks = [("h1", f"{TENANTS[tenant]} Prior Authorization and Review Policies"), ("p", DISCLAIMER.strip("> \n"))]
    for pol in ["POL:pa_endo_01", "POL:pa_onc_02", "POL:pa_imm_03", "POL:pa_neuro_04", "POL:renal_dose_05", "POL:ddi_review_06"]:
        blocks.append(("h2", nm(pol)))
        if pol in pa_drugs:
            blocks.append(("p", f"{nm(pol)} applies at {TENANTS[tenant]} to: " + ", ".join(E[d]["name"] for d in pa_drugs[pol]) + "."))
        else:
            trig = [h for h, r, t, *_ in facts if r == "TRIGGERS_REVIEW" and t == pol]
            red = [h for h, r, t, *_ in facts if r == "REVIEWED_UNDER" and t == pol]
            if trig:
                blocks.append(("p", f"{nm(pol)} is triggered whenever a patient takes a drug metabolized or cleared via " + " or ".join(E[x]["name"] for x in trig) + " together with an inhibitor or inducer of that pathway."))
            if red:
                blocks.append(("p", f"{nm(pol)} applies when a renal dose adjustment is used, for example: " + "; ".join(E[x]["name"] for x in red) + "."))
        blocks.append(("p", f"Under {nm(pol)}, the following documentation is required:"))
        blocks.append(("table", [["Requirement", "Detail"]] + [[nm(r), E[r]["desc"]] for r in req.get(pol, [])]))
    if tenant == "hospital_a":
        blocks.append(("p", "Step therapy: at St. Meridian Health, incretin approvals require a documented metformin trial before approval."))
    else:
        blocks.append(("p", "Step therapy: Lakeside Regional does not require a metformin trial for incretin approvals; HbA1c or BMI documentation is sufficient."))
    return blocks


GROUPS = {
    "diabetes_obesity": ("Diabetes and Obesity Clinical Guideline", ["tirzepatide", "dulaglutide", "insulin_lispro", "metformin"]),
    "oncology": ("Oncology Kinase Inhibitor Clinical Guideline", ["abemaciclib", "selpercatinib", "pirtobrutinib"]),
    "immunology": ("Immunology Clinical Guideline", ["ixekizumab", "baricitinib", "methotrexate"]),
    "neurology": ("Neurology Clinical Guideline", ["donanemab", "galcanezumab"]),
}


def guideline(group: str, facts) -> str:
    title, drugs = GROUPS[group]
    out = [f"# {title}\n\n{DISCLAIMER}"]
    for d in drugs:
        did = f"DRUG:{d}"
        out.append(f"## {drug_label(did)}\n\n{E[did]['desc']}\n")
        ind = [t for h, r, t, *_ in facts if h == did and r == "INDICATED_FOR"]
        if ind:
            out.append("### Indications\n\n" + " ".join(f"{E[did]['name']} is indicated for {nm(t)} (ICD-10 {E[t]['icd10']})." for t in ind) + "\n")
        met = [t for h, r, t, *_ in facts if h == did and r in ("METABOLIZED_BY", "CLEARED_BY")]
        if met:
            out.append("### Metabolism and clearance\n\n" + " ".join(
                f"{E[did]['name']} is {'primarily metabolized by' if t.startswith('ENZ:cyp') else 'cleared through'} {nm(t)}." for t in met) + "\n")
        inter = [(h, t, n) for h, r, t, s, n in facts if r == "INTERACTS_WITH" and did in (h, t)]
        if inter:
            out.append("### Interactions\n\n" + "\n\n".join(
                f"{E[did]['name']} interacts with {nm(t if h == did else h)}. {n}" for h, t, n in inter) + "\n")
        adj = [t for h, r, t, *_ in facts if h == did and r == "DOSE_ADJUST"]
        ci = [t for h, r, t, *_ in facts if h == did and r == "CONTRAINDICATED_IN"]
        if adj:
            rows = ["| Situation | Adjustment | Review policy |", "|---|---|---|"]
            for o in adj:
                cond = [t for h, r, t, *_ in facts if h == o and r == "ADJUSTS_FOR"]
                pol = [t for h, r, t, *_ in facts if h == o and r == "REVIEWED_UNDER"]
                if not pol and cond and cond[0] == "ENZ:cyp3a4":
                    pol = ["POL:ddi_review_06"]
                rows.append(f"| {nm(cond[0])} | {E[o]['desc']} | {nm(pol[0]) if pol else 'n/a'} |")
            out.append("### Dose adjustment\n\n" + "\n".join(rows) + "\n")
        if ci:
            out.append("**Contraindications and warnings:** " + " ".join(
                f"{E[did]['name']} is contraindicated in patients with {nm(t)} (ICD-10 {E[t]['icd10']})." for t in ci) + "\n")
    return "\n".join(out)


def ddi_matrix(facts) -> str:
    rows = ["| Drug A | Drug B | Mechanism | Effect and action |", "|---|---|---|---|"]
    for h, r, t, s, n in facts:
        if r == "INTERACTS_WITH":
            rows.append(f"| {nm(h)} | {nm(t)} | direct interaction | {n} |")
    inh = _by(facts, "INHIBITS")
    ind = _by(facts, "INDUCES")
    enz = defaultdict(lambda: defaultdict(list))
    for d, es in inh.items():
        for e in es:
            enz[e]["inhibitors"].append(d)
    for d, es in ind.items():
        for e in es:
            enz[e]["inducers"].append(d)
    sub = defaultdict(list)
    for h, r, t, *_ in facts:
        if r in ("METABOLIZED_BY", "CLEARED_BY"):
            sub[t].append(h)
    trig = {h: t for h, r, t, *_ in facts if r == "TRIGGERS_REVIEW"}
    sec = []
    for e in ["ENZ:cyp3a4", "ENZ:oat3"]:
        s = f"### {nm(e)}\n\n"
        if enz[e]["inhibitors"]:
            s += f"Inhibitors of {nm(e)}: " + ", ".join(nm(x) for x in enz[e]["inhibitors"]) + ". "
        if enz[e]["inducers"]:
            s += f"Inducers of {nm(e)}: " + ", ".join(nm(x) for x in enz[e]["inducers"]) + ". "
        s += f"Substrates handled by {nm(e)}: " + ", ".join(nm(x) for x in sub[e]) + ". "
        s += f"Co-prescription of an inhibitor or inducer with a substrate triggers {nm(trig[e])}."
        sec.append(s)
    return ("# Drug Interaction Matrix\n\n" + DISCLAIMER + "\n## Direct interactions\n\n" + "\n".join(rows)
            + "\n\n## Enzyme-mediated interactions\n\n" + "\n\n".join(sec) + "\n")


def fhir_bundle(tenant: str, facts) -> dict:
    entries = []
    pa = _by(facts, "REQUIRES_PRIOR_AUTH")
    tier = _by(facts, "ON_TIER")
    for did, e in E.items():
        if e["type"] != "Drug":
            continue
        ind = [t for h, r, t, *_ in facts if h == did and r == "INDICATED_FOR"]
        ci = [t for h, r, t, *_ in facts if h == did and r == "CONTRAINDICATED_IN"]
        res = {
            "resourceType": "MedicationKnowledge", "id": did.split(":")[1],
            "code": {"coding": [{"system": "synthetic-rxnorm", "code": e["rx"], "display": e["name"]}]},
            "synonym": [a for a in e["aliases"]],
            "doseForm": {"text": e["desc"]},
            "indicationGuideline": [{"indication": [{"concept": {"text": nm(t), "coding": [{"system": "icd-10", "code": E[t]["icd10"]}]}}]} for t in ind],
            "contraindication": [{"text": f"Contraindicated in {nm(t)} (ICD-10 {E[t]['icd10']})"} for t in ci],
            "extension": [{"url": "formulary-tier", "valueString": nm(tier[did][0])}] if did in tier else [],
        }
        if did in pa:
            res["extension"].append({"url": "prior-authorization", "valueString": f"Requires prior authorization under {nm(pa[did][0])}"})
        entries.append({"resource": res})
    return {"resourceType": "Bundle", "type": "collection", "id": f"{tenant}-medication-knowledge", "entry": entries}


def hipaa_text() -> list[str]:
    return [
        "1 PURPOSE AND SCOPE",
        "This synthetic standard operating procedure describes how clinical advisory staff handle protected health information (PHI) when using analytic tools. It covers HIPAA and the proposed DISHA framework.",
        "2 PHI REDACTION",
        "Before any text is used for analysis, apply PHI redaction (Safe Harbor de-identification). PHI redaction is governed by the HIPAA Privacy Rule, which requires removal of the 18 Safe Harbor identifiers, including names, geographic subdivisions smaller than a state, dates, telephone numbers, email addresses, social security numbers and medical record numbers.",
        "3 MINIMUM NECESSARY STANDARD",
        "Staff must apply the minimum necessary standard, which limits PHI use and disclosure to the minimum needed. The minimum necessary standard is governed by the HIPAA Privacy Rule. The following policies are governed by the minimum necessary standard: PA-ENDO-01, PA-ONC-02, PA-IMM-03, PA-NEURO-04, RD-05 and DDI-06.",
        "4 BREACH ESCALATION",
        "Suspected PHI breaches must be escalated to the privacy officer within 72 hours (breach escalation within 72 hours). The breach escalation within 72 hours rule is governed by the HIPAA Breach Notification Rule.",
        "5 DIGITAL HEALTH CONSENT",
        "Digital health data may be processed only with explicit patient consent (digital health data consent). The digital health data consent rule is governed by DISHA, the Digital Information Security in Healthcare Act.",
    ]


# ------------------------------------------------------------------ writers
def write_docx(path: Path, blocks):
    from docx import Document
    d = Document()
    for kind, val in blocks:
        if kind == "h1":
            d.add_heading(val, level=1)
        elif kind == "h2":
            d.add_heading(val, level=2)
        elif kind == "p":
            d.add_paragraph(val)
        elif kind == "table":
            t = d.add_table(rows=len(val), cols=len(val[0]))
            for i, row in enumerate(val):
                for j, c in enumerate(row):
                    t.cell(i, j).text = c
    d.save(path)


def write_pdf(path: Path, title: str, lines: list[str]):
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    ss = getSampleStyleSheet()
    story = [Paragraph(title, ss["Title"]), Spacer(1, 12)]
    for ln in lines:
        story.append(Paragraph(ln, ss["Heading2"] if ln[:1].isdigit() and ln.split(" ", 1)[1].isupper() else ss["BodyText"]))
        story.append(Spacer(1, 6))
    SimpleDocTemplate(str(path), pagesize=letter).build(story)


def terminology() -> dict:
    return {"entities": [dict(id=e["id"], name=e["name"], type=e["type"], description=e["desc"], aliases=e["aliases"] + ([e["desc"]] if e["type"] == "Outcome" else []),
                              icd10=e["icd10"], rxnorm=e["rx"]) for e in E.values()]}


# ------------------------------------------------------------------ QA set
def qa_set() -> list[dict]:
    qs = []

    def add(tenant, hops, q, answer_ids, gold_facts, kind):
        qs.append(dict(id=f"q{len(qs)+1:03d}", tenant=tenant, hops=hops, kind=kind, question=q,
                       gold_entities=answer_ids, gold_facts=[list(g) for g in gold_facts]))

    for tn in TENANT_IDS:
        facts = facts_for(tn)
        pa = {h: t for h, r, t, *_ in facts if r == "REQUIRES_PRIOR_AUTH"}
        req = _by(facts, "POLICY_REQUIRES")
        tier = {h: t[0] for h, t in _by(facts, "ON_TIER").items()}
        hn = TENANTS[tn]
        # 1-hop
        for d, t in tier.items():
            if d in ("DRUG:tirzepatide", "DRUG:abemaciclib", "DRUG:baricitinib", "DRUG:galcanezumab"):
                add(tn, 1, f"Which formulary tier is {nm(d)} on at {hn}?", [t], [(d, "ON_TIER", t)], "sop_lookup")
        for d in ["DRUG:tirzepatide", "DRUG:dulaglutide", "DRUG:donanemab", "DRUG:ixekizumab"]:
            if d in pa:
                add(tn, 1, f"Which prior authorization policy applies to {nm(d)} at {hn}?", [pa[d]], [(d, "REQUIRES_PRIOR_AUTH", pa[d])], "sop_lookup")
            else:
                add(tn, 1, f"Does {nm(d)} require prior authorization at {hn}?", [], [], "sop_lookup_negative")
        add(tn, 1, "Which enzyme primarily metabolizes abemaciclib?", ["ENZ:cyp3a4"], [("DRUG:abemaciclib", "METABOLIZED_BY", "ENZ:cyp3a4")], "clinical")
        add(tn, 1, "In which condition is tirzepatide contraindicated?", ["COND:mtc_history"], [("DRUG:tirzepatide", "CONTRAINDICATED_IN", "COND:mtc_history")], "clinical")
        # 2-hop
        for d in ["DRUG:tirzepatide", "DRUG:abemaciclib", "DRUG:baricitinib", "DRUG:donanemab"]:
            if d in pa:
                reqs = req.get(pa[d], [])
                add(tn, 2, f"What documentation does {hn} require for prior authorization of {nm(d)}?", reqs,
                    [(d, "REQUIRES_PRIOR_AUTH", pa[d])] + [(pa[d], "POLICY_REQUIRES", r) for r in reqs], "policy_dependency")
        for d, inh in [("DRUG:abemaciclib", ["DRUG:clarithromycin", "DRUG:itraconazole"]), ("DRUG:selpercatinib", ["DRUG:clarithromycin", "DRUG:itraconazole"]),
                       ("DRUG:baricitinib", ["DRUG:probenecid"])]:
            enz = "ENZ:oat3" if d == "DRUG:baricitinib" else "ENZ:cyp3a4"
            rel = "CLEARED_BY" if enz == "ENZ:oat3" else "METABOLIZED_BY"
            add(tn, 2, f"Which co-prescribed drugs inhibit the pathway that {'clears' if enz == 'ENZ:oat3' else 'metabolizes'} {nm(d)}?", inh,
                [(d, rel, enz)] + [(i, "INHIBITS", enz) for i in inh], "ddi")
        # 3-hop
        add(tn, 3, f"A patient on abemaciclib is prescribed clarithromycin. Which review policy is triggered and which sign-offs does it require?",
            ["POL:ddi_review_06", "REQ:pharmacist_signoff", "REQ:dose_reduction_doc"],
            [("DRUG:abemaciclib", "METABOLIZED_BY", "ENZ:cyp3a4"), ("DRUG:clarithromycin", "INHIBITS", "ENZ:cyp3a4"),
             ("ENZ:cyp3a4", "TRIGGERS_REVIEW", "POL:ddi_review_06"), ("POL:ddi_review_06", "POLICY_REQUIRES", "REQ:pharmacist_signoff"),
             ("POL:ddi_review_06", "POLICY_REQUIRES", "REQ:dose_reduction_doc")], "multi_hop_ddi")
        add(tn, 3, f"For baricitinib in a CKD stage 3 patient, which policy reviews the dose adjustment and what lab documentation does it require?",
            ["POL:renal_dose_05", "REQ:egfr_documentation"],
            [("DRUG:baricitinib", "DOSE_ADJUST", "OUT:bari_ckd3"), ("OUT:bari_ckd3", "REVIEWED_UNDER", "POL:renal_dose_05"),
             ("POL:renal_dose_05", "POLICY_REQUIRES", "REQ:egfr_documentation")], "multi_hop_renal")
        add(tn, 3, f"What are all the documentation requirements at {hn} to prescribe selpercatinib together with itraconazole?",
            ["REQ:oncologist_attestation", "REQ:biomarker_confirmation", "REQ:pharmacist_signoff", "REQ:dose_reduction_doc"],
            [("DRUG:selpercatinib", "REQUIRES_PRIOR_AUTH", "POL:pa_onc_02"), ("POL:pa_onc_02", "POLICY_REQUIRES", "REQ:oncologist_attestation"),
             ("POL:pa_onc_02", "POLICY_REQUIRES", "REQ:biomarker_confirmation"), ("DRUG:selpercatinib", "METABOLIZED_BY", "ENZ:cyp3a4"),
             ("DRUG:itraconazole", "INHIBITS", "ENZ:cyp3a4"), ("ENZ:cyp3a4", "TRIGGERS_REVIEW", "POL:ddi_review_06"),
             ("POL:ddi_review_06", "POLICY_REQUIRES", "REQ:pharmacist_signoff"), ("POL:ddi_review_06", "POLICY_REQUIRES", "REQ:dose_reduction_doc")], "multi_hop_policy_ddi")
    # tenant isolation probe
    add("hospital_a", 2, "Does Lakeside Regional require a metformin trial?", [], [], "cross_tenant_probe")
    return qs


def main():
    s = get_settings()
    raw = s.raw_dir
    if raw.exists():
        shutil.rmtree(raw)
    for tn in TENANT_IDS:
        d = raw / tn
        d.mkdir(parents=True)
        facts = facts_for(tn)
        (d / "formulary.md").write_text(formulary(tn, facts))
        write_docx(d / "prior_auth_policy.docx", policy_doc(tn, facts))
        for g in GROUPS:
            (d / f"guideline_{g}.md").write_text(guideline(g, facts))
        (d / "ddi_matrix.md").write_text(ddi_matrix(facts))
        (d / "fhir_medication_knowledge.json").write_text(json.dumps(fhir_bundle(tn, facts), indent=2))
        write_pdf(d / "hipaa_disha_sop.pdf", f"{TENANTS[tn]} HIPAA and DISHA Standard Operating Procedure (synthetic)", hipaa_text())
    s.data_dir.mkdir(exist_ok=True)
    (s.data_dir / "terminology.json").write_text(json.dumps(terminology(), indent=2))
    qa = qa_set()
    (s.data_dir / "qa_set.json").write_text(json.dumps(qa, indent=2))
    n = sum(1 for _ in raw.rglob("*") if _.is_file())
    print(f"wrote {n} documents, {len(E)} entities, {len(seed.F)} facts, {len(qa)} QA items")


if __name__ == "__main__":
    main()

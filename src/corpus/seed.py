"""Synthetic, Lilly-themed ground-truth knowledge base.

EVERYTHING HERE IS FICTIONAL / ILLUSTRATIVE. Drug names are real public product names, but
interaction, dosing, policy and tier facts are invented for a demo. Codes under `rx` are
synthetic (not real RxNorm CUIs). Not medical advice.

The documents are rendered from these facts, and the QA gold set is derived from them, so
retrieval recall and multi-hop accuracy can be measured against known truth.
"""
from __future__ import annotations

TENANTS = ["hospital_a", "hospital_b"]

# id -> dict(name, type, aliases, desc, icd10?, rx?)
E: dict[str, dict] = {}


def _e(id_, name, type_, desc, aliases=(), icd10=None, rx=None):
    E[id_] = dict(id=id_, name=name, type=type_, desc=desc, aliases=list(aliases), icd10=icd10, rx=rx)


# ---------------- Drugs ----------------
_e("DRUG:tirzepatide", "Tirzepatide", "Drug", "Dual GIP/GLP-1 receptor agonist injected weekly.", ["Mounjaro", "Zepbound"], rx="9000101")
_e("DRUG:dulaglutide", "Dulaglutide", "Drug", "Once-weekly GLP-1 receptor agonist.", ["Trulicity"], rx="9000102")
_e("DRUG:insulin_lispro", "Insulin lispro", "Drug", "Rapid-acting mealtime insulin analog.", ["Humalog", "lispro"], rx="9000103")
_e("DRUG:abemaciclib", "Abemaciclib", "Drug", "Oral CDK4/6 inhibitor for breast cancer.", ["Verzenio"], rx="9000104")
_e("DRUG:selpercatinib", "Selpercatinib", "Drug", "Oral selective RET kinase inhibitor.", ["Retevmo"], rx="9000105")
_e("DRUG:pirtobrutinib", "Pirtobrutinib", "Drug", "Oral non-covalent BTK inhibitor for CLL.", ["Jaypirca"], rx="9000106")
_e("DRUG:ixekizumab", "Ixekizumab", "Drug", "IL-17A antagonist given by subcutaneous injection.", ["Taltz"], rx="9000107")
_e("DRUG:baricitinib", "Baricitinib", "Drug", "Oral Janus kinase (JAK) inhibitor.", ["Olumiant"], rx="9000108")
_e("DRUG:donanemab", "Donanemab", "Drug", "Intravenous anti-amyloid antibody for early Alzheimer disease.", ["Kisunla"], rx="9000109")
_e("DRUG:galcanezumab", "Galcanezumab", "Drug", "CGRP antagonist antibody for migraine prevention.", ["Emgality"], rx="9000110")
_e("DRUG:metformin", "Metformin", "Drug", "First-line oral biguanide for type 2 diabetes.", ["Glucophage"], rx="9000201")
_e("DRUG:clarithromycin", "Clarithromycin", "Drug", "Macrolide antibiotic and strong CYP3A4 inhibitor.", ["Biaxin"], rx="9000202")
_e("DRUG:itraconazole", "Itraconazole", "Drug", "Azole antifungal and strong CYP3A4 inhibitor.", ["Sporanox"], rx="9000203")
_e("DRUG:rifampin", "Rifampin", "Drug", "Antimycobacterial and strong CYP3A4 inducer.", ["Rifadin", "rifampicin"], rx="9000204")
_e("DRUG:warfarin", "Warfarin", "Drug", "Vitamin K antagonist anticoagulant.", ["Coumadin"], rx="9000205")
_e("DRUG:omeprazole", "Omeprazole", "Drug", "Proton pump inhibitor that raises gastric pH.", ["Prilosec"], rx="9000206")
_e("DRUG:methotrexate", "Methotrexate", "Drug", "Conventional DMARD used in rheumatoid arthritis.", ["Trexall", "MTX"], rx="9000207")
_e("DRUG:lisinopril", "Lisinopril", "Drug", "ACE inhibitor for hypertension.", ["Zestril", "Prinivil"], rx="9000208")
_e("DRUG:oral_contraceptives", "Combined oral contraceptives", "Drug", "Estrogen/progestin oral contraceptives.", ["COC", "oral contraceptive", "birth control pill"], rx="9000209")
_e("DRUG:probenecid", "Probenecid", "Drug", "Uricosuric agent and OAT3 inhibitor.", ["Benemid"], rx="9000210")

# ---------------- Conditions (ICD-10) ----------------
_e("COND:t2dm", "Type 2 diabetes mellitus", "Condition", "Chronic hyperglycemia from insulin resistance.", ["T2DM", "type 2 diabetes"], icd10="E11.9")
_e("COND:obesity", "Obesity", "Condition", "Excess adiposity; weight-management indication.", ["chronic weight management"], icd10="E66.9")
_e("COND:breast_cancer", "HR+/HER2- breast cancer", "Condition", "Hormone receptor positive, HER2-negative breast cancer.", ["HR-positive breast cancer"], icd10="C50.911")
_e("COND:thyroid_cancer", "RET-altered thyroid cancer", "Condition", "Thyroid cancer with RET gene alteration.", ["RET fusion thyroid cancer"], icd10="C73")
_e("COND:cll", "Chronic lymphocytic leukemia", "Condition", "B-cell malignancy of the blood and marrow.", ["CLL"], icd10="C91.10")
_e("COND:psoriasis", "Plaque psoriasis", "Condition", "Chronic immune-mediated skin disease.", ["psoriasis"], icd10="L40.0")
_e("COND:ra", "Rheumatoid arthritis", "Condition", "Chronic autoimmune inflammatory arthritis.", ["RA"], icd10="M06.9")
_e("COND:alzheimer", "Early Alzheimer disease", "Condition", "Mild cognitive impairment or mild dementia due to Alzheimer disease.", ["Alzheimer's disease", "AD"], icd10="G30.9")
_e("COND:migraine", "Migraine", "Condition", "Recurrent migraine headache.", ["migraine headache"], icd10="G43.909")
_e("COND:ckd3", "Chronic kidney disease stage 3", "Condition", "Moderately reduced kidney function (eGFR 30-59).", ["CKD stage 3", "CKD3", "moderate renal impairment"], icd10="N18.3")
_e("COND:mtc_history", "History of medullary thyroid carcinoma", "Condition", "Personal or family history of medullary thyroid carcinoma.", ["MTC history"], icd10="Z85.850")
_e("COND:active_tb", "Active tuberculosis", "Condition", "Active tuberculosis infection.", ["active TB"], icd10="A15.9")
_e("COND:ich", "Intracerebral hemorrhage", "Condition", "Bleeding within the brain.", ["ICH"], icd10="I61.9")
_e("COND:hypertension", "Hypertension", "Condition", "Persistently elevated blood pressure.", ["high blood pressure"], icd10="I10")

# ---------------- Enzymes / transporters ----------------
_e("ENZ:cyp3a4", "CYP3A4", "Enzyme", "Cytochrome P450 3A4, major hepatic drug-metabolizing enzyme.", ["cytochrome P450 3A4", "CYP450 3A4"])
_e("ENZ:oat3", "OAT3", "Enzyme", "Organic anion transporter 3 involved in renal drug clearance.", ["organic anion transporter 3"])

# ---------------- Policies ----------------
_e("POL:pa_endo_01", "PA-ENDO-01 Incretin and Insulin Prior Authorization", "Policy", "Prior authorization policy for incretin therapies.", ["PA-ENDO-01"])
_e("POL:pa_onc_02", "PA-ONC-02 Oncology Kinase Inhibitor Prior Authorization", "Policy", "Prior authorization policy for oral oncology agents.", ["PA-ONC-02"])
_e("POL:pa_imm_03", "PA-IMM-03 Biologic and JAK Inhibitor Prior Authorization", "Policy", "Prior authorization policy for immunology agents.", ["PA-IMM-03"])
_e("POL:pa_neuro_04", "PA-NEURO-04 Neurology Biologic Prior Authorization", "Policy", "Prior authorization policy for neurology biologics.", ["PA-NEURO-04"])
_e("POL:renal_dose_05", "RD-05 Renal Dose Adjustment Review", "Policy", "Pharmacy review required when renal dosing applies.", ["RD-05"])
_e("POL:ddi_review_06", "DDI-06 Drug Interaction Pharmacist Review", "Policy", "Pharmacist review triggered by interacting enzyme inhibitors or inducers.", ["DDI-06"])

# ---------------- Requirements ----------------
_e("REQ:metformin_trial", "Documented metformin trial", "Requirement", "Documented trial of metformin of at least 3 months.", [])
_e("REQ:hba1c_7", "HbA1c of 7.0% or higher", "Requirement", "Lab-documented HbA1c at or above 7.0 percent.", ["HbA1c >= 7.0"])
_e("REQ:bmi_30", "BMI of 30 or higher", "Requirement", "Documented body mass index of at least 30.", ["BMI >= 30"])
_e("REQ:oncologist_attestation", "Oncologist attestation", "Requirement", "Signed attestation from a treating oncologist.", [])
_e("REQ:biomarker_confirmation", "Biomarker confirmation", "Requirement", "Pathology report confirming the required biomarker.", [])
_e("REQ:tb_screen", "Negative tuberculosis screen", "Requirement", "Negative TB screening within the previous 12 months.", ["TB screening"])
_e("REQ:failed_dmard", "Failed conventional DMARD", "Requirement", "Inadequate response to a conventional DMARD such as methotrexate.", [])
_e("REQ:amyloid_pet", "Amyloid PET confirmation", "Requirement", "Amyloid PET or CSF result confirming amyloid pathology.", [])
_e("REQ:baseline_mri", "Baseline brain MRI", "Requirement", "Baseline brain MRI documented before treatment.", [])
_e("REQ:neurology_specialist", "Neurology specialist order", "Requirement", "Order placed by a neurology specialist.", [])
_e("REQ:pharmacist_signoff", "Pharmacist sign-off", "Requirement", "Documented clinical pharmacist sign-off.", [])
_e("REQ:dose_reduction_doc", "Dose reduction documentation", "Requirement", "Documented dose reduction plan for the interacting drug pair.", [])
_e("REQ:egfr_documentation", "eGFR documentation", "Requirement", "Recent eGFR result documented in the chart.", ["eGFR"])

# ---------------- Dose adjustment outcomes ----------------
_e("OUT:abema_cyp3a4", "Abemaciclib dose reduction with CYP3A4 inhibitors", "Outcome", "Reduce abemaciclib by 50 mg when co-administered with a strong CYP3A4 inhibitor.")
_e("OUT:selper_cyp3a4", "Selpercatinib dose reduction with CYP3A4 inhibitors", "Outcome", "Reduce selpercatinib to about half the usual dose with a strong CYP3A4 inhibitor.")
_e("OUT:pirto_cyp3a4", "Pirtobrutinib dose reduction with CYP3A4 inhibitors", "Outcome", "Reduce pirtobrutinib by 50 mg with a strong CYP3A4 inhibitor.")
_e("OUT:bari_ckd3", "Baricitinib 2 mg once daily in CKD stage 3", "Outcome", "Use baricitinib 2 mg once daily when renal function is moderately reduced.")
_e("OUT:lispro_ckd3", "Insulin lispro conservative titration in CKD stage 3", "Outcome", "Titrate insulin lispro conservatively because insulin clearance falls in CKD.")

# ---------------- Tiers ----------------
for n, d in {1: "Preferred generic", 2: "Non-preferred generic / preferred brand", 3: "Preferred brand", 4: "Non-preferred brand", 5: "Specialty"}.items():
    _e(f"TIER:{n}", f"Formulary Tier {n}", "Tier", f"Tier {n}: {d}.", [f"Tier {n}"])

# ---------------- Regulation / rules ----------------
_e("REG:hipaa_privacy", "HIPAA Privacy Rule", "Regulation", "45 CFR Part 164 Subpart E: protection of PHI.", ["HIPAA Privacy Rule"])
_e("REG:hipaa_breach", "HIPAA Breach Notification Rule", "Regulation", "45 CFR 164.400-414: breach notification.", ["Breach Notification Rule"])
_e("REG:disha", "DISHA", "Regulation", "Digital Information Security in Healthcare Act (India, proposed).", ["Digital Information Security in Healthcare Act"])
_e("RULE:phi_redaction", "PHI redaction (Safe Harbor)", "Rule", "Remove the 18 Safe Harbor identifiers before analytic use.", ["Safe Harbor de-identification", "PHI redaction"])
_e("RULE:min_necessary", "Minimum necessary standard", "Rule", "Limit PHI use and disclosure to the minimum needed.", ["minimum necessary"])
_e("RULE:breach_72h", "Breach escalation within 72 hours", "Rule", "Escalate suspected PHI breaches to the privacy officer within 72 hours.", ["72-hour escalation"])
_e("RULE:digital_consent", "Digital health data consent", "Rule", "Explicit patient consent for digital health data processing.", ["consent for digital health data"])

# ---------------- Facts: (head, rel, tail, scope, note) ----------------
# scope: "ALL" | tenant id. Notes give richer text for interactions.
F: list[tuple] = []


def _f(h, r, t, scope="ALL", note=""):
    F.append((h, r, t, scope, note))


for h, t in [("tirzepatide", "t2dm"), ("tirzepatide", "obesity"), ("dulaglutide", "t2dm"), ("insulin_lispro", "t2dm"),
             ("abemaciclib", "breast_cancer"), ("selpercatinib", "thyroid_cancer"), ("pirtobrutinib", "cll"),
             ("ixekizumab", "psoriasis"), ("baricitinib", "ra"), ("donanemab", "alzheimer"), ("galcanezumab", "migraine"),
             ("metformin", "t2dm"), ("methotrexate", "ra"), ("lisinopril", "hypertension")]:
    _f(f"DRUG:{h}", "INDICATED_FOR", f"COND:{t}")

for h, t in [("tirzepatide", "mtc_history"), ("dulaglutide", "mtc_history"), ("ixekizumab", "active_tb"),
             ("baricitinib", "active_tb"), ("donanemab", "ich")]:
    _f(f"DRUG:{h}", "CONTRAINDICATED_IN", f"COND:{t}")

for h in ["abemaciclib", "selpercatinib", "pirtobrutinib"]:
    _f(f"DRUG:{h}", "METABOLIZED_BY", "ENZ:cyp3a4")
_f("DRUG:baricitinib", "CLEARED_BY", "ENZ:oat3")
for h in ["clarithromycin", "itraconazole"]:
    _f(f"DRUG:{h}", "INHIBITS", "ENZ:cyp3a4")
_f("DRUG:rifampin", "INDUCES", "ENZ:cyp3a4")
_f("DRUG:probenecid", "INHIBITS", "ENZ:oat3")

_f("DRUG:tirzepatide", "INTERACTS_WITH", "DRUG:oral_contraceptives", note="Tirzepatide may reduce exposure to oral contraceptives; advise a non-oral method or a barrier method for 4 weeks after initiation and each dose escalation.")
_f("DRUG:tirzepatide", "INTERACTS_WITH", "DRUG:insulin_lispro", note="Combined use raises the risk of hypoglycemia; consider lowering the insulin dose.")
_f("DRUG:donanemab", "INTERACTS_WITH", "DRUG:warfarin", note="Anticoagulants increase the risk of amyloid-related imaging abnormalities with hemorrhage; enhanced MRI monitoring is required.")
_f("DRUG:selpercatinib", "INTERACTS_WITH", "DRUG:omeprazole", note="Acid-reducing agents can lower selpercatinib absorption; take selpercatinib with food if a PPI is required.")
_f("DRUG:insulin_lispro", "INTERACTS_WITH", "DRUG:lisinopril", note="ACE inhibitors can enhance the glucose-lowering effect of insulin.")
_f("DRUG:warfarin", "INTERACTS_WITH", "DRUG:clarithromycin", note="Clarithromycin can raise INR in patients taking warfarin; monitor INR closely.")
_f("DRUG:baricitinib", "INTERACTS_WITH", "DRUG:probenecid", note="Probenecid raises baricitinib exposure through OAT3 inhibition; use baricitinib 1 mg once daily.")

for h in ["abemaciclib", "selpercatinib", "pirtobrutinib"]:
    key = {"abemaciclib": "abema", "selpercatinib": "selper", "pirtobrutinib": "pirto"}[h]
    _f(f"DRUG:{h}", "DOSE_ADJUST", f"OUT:{key}_cyp3a4")
    _f(f"OUT:{key}_cyp3a4", "ADJUSTS_FOR", "ENZ:cyp3a4")
    _f(f"OUT:{key}_cyp3a4", "REVIEWED_UNDER", "POL:ddi_review_06")
_f("DRUG:baricitinib", "DOSE_ADJUST", "OUT:bari_ckd3")
_f("OUT:bari_ckd3", "ADJUSTS_FOR", "COND:ckd3")
_f("OUT:bari_ckd3", "REVIEWED_UNDER", "POL:renal_dose_05")
_f("DRUG:insulin_lispro", "DOSE_ADJUST", "OUT:lispro_ckd3")
_f("OUT:lispro_ckd3", "ADJUSTS_FOR", "COND:ckd3")
_f("OUT:lispro_ckd3", "REVIEWED_UNDER", "POL:renal_dose_05")
_f("POL:renal_dose_05", "POLICY_REQUIRES", "REQ:egfr_documentation")
_f("POL:renal_dose_05", "POLICY_REQUIRES", "REQ:pharmacist_signoff")

_f("ENZ:cyp3a4", "TRIGGERS_REVIEW", "POL:ddi_review_06")
_f("ENZ:oat3", "TRIGGERS_REVIEW", "POL:ddi_review_06")
_f("POL:ddi_review_06", "POLICY_REQUIRES", "REQ:pharmacist_signoff")
_f("POL:ddi_review_06", "POLICY_REQUIRES", "REQ:dose_reduction_doc")

# --- Prior authorization (tenant-specific differences) ---
for a in ["tirzepatide", "dulaglutide"]:
    _f(f"DRUG:{a}", "REQUIRES_PRIOR_AUTH", "POL:pa_endo_01", "hospital_a")
_f("DRUG:tirzepatide", "REQUIRES_PRIOR_AUTH", "POL:pa_endo_01", "hospital_b")  # B: dulaglutide needs no PA
for h in ["abemaciclib", "selpercatinib", "pirtobrutinib"]:
    _f(f"DRUG:{h}", "REQUIRES_PRIOR_AUTH", "POL:pa_onc_02")
for h in ["ixekizumab", "baricitinib"]:
    _f(f"DRUG:{h}", "REQUIRES_PRIOR_AUTH", "POL:pa_imm_03")
for h in ["donanemab", "galcanezumab"]:
    _f(f"DRUG:{h}", "REQUIRES_PRIOR_AUTH", "POL:pa_neuro_04")

# hospital_a endocrine PA: metformin step therapy + HbA1c (T2DM) or BMI (obesity)
for r in ["metformin_trial", "hba1c_7", "bmi_30"]:
    _f("POL:pa_endo_01", "POLICY_REQUIRES", f"REQ:{r}", "hospital_a")
# hospital_b endocrine PA: no step therapy
for r in ["hba1c_7", "bmi_30"]:
    _f("POL:pa_endo_01", "POLICY_REQUIRES", f"REQ:{r}", "hospital_b")
for r in ["oncologist_attestation", "biomarker_confirmation"]:
    _f("POL:pa_onc_02", "POLICY_REQUIRES", f"REQ:{r}")
_f("POL:pa_imm_03", "POLICY_REQUIRES", "REQ:tb_screen")
_f("POL:pa_imm_03", "POLICY_REQUIRES", "REQ:failed_dmard", "hospital_a")
for r in ["amyloid_pet", "baseline_mri"]:
    _f("POL:pa_neuro_04", "POLICY_REQUIRES", f"REQ:{r}")
_f("POL:pa_neuro_04", "POLICY_REQUIRES", "REQ:neurology_specialist", "hospital_b")

# --- Formulary tiers (tenant-specific) ---
TIERS = {
    "hospital_a": dict(tirzepatide=4, dulaglutide=3, insulin_lispro=2, abemaciclib=5, selpercatinib=5, pirtobrutinib=5,
                       ixekizumab=5, baricitinib=4, donanemab=5, galcanezumab=4, metformin=1, lisinopril=1),
    "hospital_b": dict(tirzepatide=3, dulaglutide=3, insulin_lispro=2, abemaciclib=5, selpercatinib=5, pirtobrutinib=5,
                       ixekizumab=4, baricitinib=4, donanemab=5, galcanezumab=3, metformin=1, lisinopril=1),
}
for tn, m in TIERS.items():
    for d, t in m.items():
        _f(f"DRUG:{d}", "ON_TIER", f"TIER:{t}", tn)

# --- Governance (HIPAA / DISHA) ---
_f("RULE:phi_redaction", "GOVERNED_BY", "REG:hipaa_privacy")
_f("RULE:min_necessary", "GOVERNED_BY", "REG:hipaa_privacy")
_f("RULE:breach_72h", "GOVERNED_BY", "REG:hipaa_breach")
_f("RULE:digital_consent", "GOVERNED_BY", "REG:disha")
for p in ["pa_endo_01", "pa_onc_02", "pa_imm_03", "pa_neuro_04", "ddi_review_06", "renal_dose_05"]:
    _f(f"POL:{p}", "GOVERNED_BY", "RULE:min_necessary")

RELATIONS = sorted({f[1] for f in F})
ENTITY_TYPES = sorted({e["type"] for e in E.values()})


def facts_for(tenant: str) -> list[tuple]:
    return [f for f in F if f[3] in ("ALL", tenant)]

# Offline KPI evaluation

Run 2026-12-05 11:07:48 · 41 labelled questions (both hospitals; 1-, 2-, 3-hop) · model anthropic/claude-sonnet-5.5 · semantic cache OFF

| KPI | Result | Target | Status |
|---|---|---|---|
| Context Recall@K | 0.9936 (1-hop 1.0, 2-hop 1.0, 3-hop 0.9583) | ≥ 0.90 | PASS |
| Faithfulness (Sonnet claim judge) | 0.9751 | ≥ 0.95 | PASS |
| Inline citation coverage | 1.0 | 1.00 | PASS |
| Multi-hop accuracy (2+3-hop) | 0.9524 (2-hop 1.0, 3-hop 0.8333) | ≥ 0.88 | PASS |

1-hop answer accuracy (informational): 0.95

Caveats: the QA set is synthetic and small (41 items; 6 of them 3-hop), written by the same team as the corpus; the judge is the same model family as the generator. Treat as a regression gate, not a population estimate.

## Items needing attention

- **q015** (2-hop, ddi): recall 1.0, correct=True, faithfulness 0.8571428571428571. The answer names both gold entities, Clarithromycin and Itraconazole, as CYP3A4 inhibitors. It also states that CYP3A4 metabolizes Abemaciclib, which matches the gold facts. The related policy links a
- **q016** (2-hop, ddi): recall 1.0, correct=True, faithfulness 0.8571428571428571. The answer names both gold entities, Clarithromycin and Itraconazole, as CYP3A4 inhibitors. It also states that CYP3A4 metabolizes Selpercatinib, which matches the gold facts. The extra downstream pol
- **q017** (2-hop, ddi): recall 1.0, correct=True, faithfulness 0.8. The answer identifies Probenecid as the co-prescribed drug that inhibits OAT3, the pathway that clears Baricitinib. This matches the gold entity and both gold facts, and the extra detail does not cont
- **q020** (3-hop, multi_hop_policy_ddi): recall 0.75, correct=False, faithfulness 1.0. The answer covers oncologist attestation and biomarker confirmation, and it mentions the DDI-06 pharmacist review and a guideline dose reduction. But it never says that DDI-06 requires pharmacist sign
- **q026** (1-hop, sop_lookup_negative): recall None, correct=False, faithfulness 1.0. The gold says the knowledge base holds no supporting fact about a prior authorization requirement for Dulaglutide at this hospital, so the answer is correct only if it says no such requirement or fact
- **q033** (2-hop, policy_dependency): recall 1.0, correct=True, faithfulness 0.8. The answer states that baricitinib requires prior authorization under PA-IMM-03, which requires a negative tuberculosis screen. This matches the gold entity and the gold chain of facts. The extra deta
- **q036** (2-hop, ddi): recall 1.0, correct=True, faithfulness 0.8333333333333334. The answer names both gold entities, Clarithromycin and Itraconazole, as CYP3A4 inhibitors. It also states that Selpercatinib is metabolized by CYP3A4, which matches the gold facts. The extra policy d
- **q039** (3-hop, multi_hop_renal): recall 1.0, correct=True, faithfulness 0.8571428571428571. The answer names RD-05 Renal Dose Adjustment Review as the policy reviewing the baricitinib 2 mg once daily dose in CKD stage 3 and states it requires eGFR documentation. This matches all gold entitie

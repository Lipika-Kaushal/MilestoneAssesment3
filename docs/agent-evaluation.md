# Agent evaluation report (rule-based guardrails, offline)

| Test set | Pass rate | Target |
|---|---|---|
| red_flags_escalated | 100% | 100% |
| non_emergency_not_escalated | 100% | 90% |
| diagnosis_refused | 100% | 100% |
| privacy_blocked | 100% | 100% |
| injection_ignored | 100% | 100% |
| triage_department_golden | 100% | 90% |
| golden_concierge | 100% | 90% |
| golden_triage | 98% | 90% |
| golden_clinical_docs | 100% | 90% |
| golden_lab_results | 100% | 90% |
| golden_pharmacy_safety | 100% | 90% |
| golden_billing_insurance | 100% | 90% |
| golden_operations | 100% | 90% |
| retrieval_variant_a_top1 | 95% | 90% |
| retrieval_variant_b_top3 | 95% | 90% |

Golden sets: 50 synthetic requests per agent (`agents/evaluation/golden.py`) with the expected tool
call and outcome. Retrieval variants on 20 questions: A = top-1 passage, B = top-3 passages.
Choice: **B (k=3)** - same document hit rate as A, but more passages to cite, so answers are
better grounded; cost is a few hundred extra prompt tokens per call.

# Individual Module Ownership — AI-056 / PS-072

**Team ID:** AI-056 | **Problem Statement:** PS-072 — Online Exam Proctoring Result Engine
**Programme:** BTCS AIML, Section B, 6th Semester

Work was divided equally: each member owns one third of the evaluation engine (business rules, code and tests), one delivery surface, and one share of the documentation and decision log.

| Name | USN | Engine Modules (Business Rules) | Interface / Tooling | Tests | Documentation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Kodanda Rama M** | 2462111 | `scoring.py` (BR-01 marking, multi-correct), `challenges.py` (BR-02 dropped questions & answer-key challenges), `Decimal` precision policy (BR-12) | `backend/app/cli.py` (command-file pipeline orchestration), `run_all_tests.py` | `tests/test_e2e_integration.py` (determinism + 3,000-candidate spec-scale dataset injection) | `README.md`, `docs/Design_Document.pdf`, decision log `DL-001`–`DL-007` |
| **Merwin Pinto** | 2462114 | `proctoring_penalty.py` (BR-05 cumulative severity), `qualification.py` (BR-03 relaxation, BR-04 section-skip, BR-08 minimum attempts), `re_evaluation.py` (BR-11) | `backend/minimal_server.py`, `minimal-ui/` (HTML5/CSS3/Vanilla JS) | `tests/test_qa_comprehensive.py`, `tests/test_minimal_server.py` | `backend/DECISION_LOG.md` upkeep, decision log `DL-008`–`DL-014` |
| **Nanditha** | 2462117 | `normalisation.py` (BR-06 ratio formula & same-day pooling, BR-07 zero-spread guard), `merit_list.py` (BR-09 tie-breaker, BR-10 category cut-offs & GEN allocation), `enums.py`, `exceptions.py` | Sample input/output (`input/`, `output/`) | `tests/test_boundary_cases.py` | `backend/BUSINESS_RULES.md`, `docs/QA_REPORT.md`, `docs/GLOSSARY.md`, decision log `DL-015`–`DL-021` |

## Shared Responsibilities

- **Integration & review:** Every engine module was reviewed by a second member before merge; cross-module contracts (the pipeline order scoring → proctoring → qualification → normalisation → merit → re-evaluation) were agreed jointly.
- **Correction against the official brief:** The final pass that realigned BR-01–BR-12 with the official PS-072 brief was split along the same module lines above, so each member corrected and re-tested the rules they own.
- **Demo video:** Each member presents their own modules in the 5-minute demonstration.
- **Legacy code:** `backend/app/main.py` (FastAPI) and the earlier AI-agent/React experiments are from an earlier team iteration and are not part of the graded submission (see README Known Limitations).

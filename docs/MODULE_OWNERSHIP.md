# Individual Module Ownership — AI-056 / PS-072

**Team ID:** AI-056 | **Problem Statement:** PS-072 — Online Exam Proctoring Result Engine
**Programme:** BTCS AIML, Section B, 6th Semester

| Name | USN | Owned Module(s) | Responsibility |
| :--- | :--- | :--- | :--- |
| **Merwin Pinto** | 2462114 | `backend/app/engines/` (scoring, proctoring_penalty, qualification, normalisation, merit_list, re_evaluation), `backend/app/models/`, `backend/app/schemas/`, `backend/app/main.py` (FastAPI REST layer), database migrations | Designed and implemented the deterministic PS-072 evaluation engine (Business Rules BR-01–BR-12), the SQLAlchemy data model, and the FastAPI backend that exposes it. Authored `backend/BUSINESS_RULES.md` and the first revision of `backend/DECISION_LOG.md`. |
| **Kodanda Rama M** | 2462111 | `minimal-ui/` (HTML5/CSS3/Vanilla JS), `backend/minimal_server.py`, `backend/app/cli.py`, test suite consolidation (`run_all_tests.py`), submission packaging (`README.md`, `docs/QA_REPORT.md`, `docs/Design_Document.pdf`, Docker/Nginx integration) | Built the dependency-free minimal frontend and its Python-stdlib HTTP server against the shared engine code, the standalone file-driven CLI pipeline, and the single-command test runner. Finalised the project for academic submission: QA audit, defect fixes, documentation, and repository packaging. |
| **Nanditha** | 2462117 | `ai-agent/` module (Llama-based conversational agent, RAG retrieval, PDF/OCR document intelligence) — exploratory extension, not part of the final submitted pipeline | Designed and implemented an AI copilot/analytics agent as an exploratory extension on top of the evaluation engine. This module was **descoped from the final minimal submission** (see [Known Limitations](../README.md#8-known-limitations)) to keep the submitted codebase strictly aligned with the mandatory PS-072 scope, but its design and code remain in earlier Git history (commit `1f89c32`). |

## Shared Responsibilities

- **Testing:** Boundary-case tests (`tests/test_boundary_cases.py`), QA/precision/fault-tolerance tests (`tests/test_qa_comprehensive.py`), and end-to-end integration tests (`tests/test_e2e_integration.py`) were authored jointly during the integration and QA cycle, building on the engine contracts defined by Merwin Pinto.
- **Decision Log:** `backend/DECISION_LOG.md` entries `DL-001`–`DL-007` were logged during initial engine design (Merwin Pinto); entries `DL-008`–`DL-020` were logged during the final QA and submission-hardening pass (Kodanda Rama M), recording ambiguity resolutions discovered while auditing the existing implementation.

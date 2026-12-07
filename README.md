# Online Exam Proctoring Result Engine

**Team ID:** AI-056  
**Problem Statement:** PS-072 — Online Exam Proctoring Result Engine with Negative Marking, Sectional Cut-offs and Shift Normalisation  
**Repository:** `AI-056-PS-072` (`https://github.com/rajkaran126/AI-056-PS-072.git`)

**Team Members (BTCS AIML, Section B, 6th Semester):**

| Name | USN |
| :--- | :--- |
| Kodanda Rama M | 2462111 |
| Merwin Pinto | 2462114 |
| Nanditha | 2462118 |

A deterministic, 28-digit `Decimal`-precision Python examination evaluation engine with a minimal HTML5, CSS3, and Vanilla JavaScript interface served via Python's standard library.

### Problem Statement & Objective

Build a deterministic back-end engine that evaluates online examination responses and produces a final merit list, correctly implementing: positive/negative marking and dropped-question handling, proctoring-severity-based score penalties and disqualification, category-relaxed sectional cut-offs and a minimum attempt threshold, shift-wise statistical normalisation (with small-shift pooling and a zero-variance guard), a deterministic five-tier merit tie-breaker with GEN/reserved-category allocation, and a single, auditable re-evaluation path — all without premature rounding (`Decimal`, 28-digit precision internally).

---

## 1. Directory Structure

```text
AI-056-PS-072/
├── backend/
│   ├── app/
│   │   ├── cli.py                  # Standalone file-driven CLI pipeline (the graded deliverable)
│   │   ├── main.py                 # FastAPI REST backend (legacy, see Known Limitations)
│   │   ├── core/                   # Configuration & DB session setup (used only by app/main.py)
│   │   ├── engines/                # Deterministic PS-072 calculation engines
│   │   │   ├── enums.py            # Category/status/decision enumerations
│   │   │   ├── exceptions.py       # Engine-specific exception types
│   │   │   ├── scoring.py          # BR-01/02/04/12: marking, dropped questions, section-skip
│   │   │   ├── challenges.py       # BR-02: answer-key challenge (KEY_CHANGE/DROP) resolution
│   │   │   ├── proctoring_penalty.py # BR-05: cumulative severity deductions & disqualification
│   │   │   ├── qualification.py    # BR-03/04/08: category-relaxed cut-offs & attempt threshold
│   │   │   ├── normalisation.py    # BR-06/07: shift pooling, ratio formula, zero-variance guard
│   │   │   ├── merit_list.py       # BR-09/10: 5-tier tie-breaker, GEN/reserved allocation & cut-offs
│   │   │   └── re_evaluation.py    # BR-11: one-time re-evaluation & version control
│   │   ├── models/                 # SQLAlchemy ORM models (used only by app/main.py)
│   │   └── schemas/                # Pydantic schemas (used only by app/main.py)
│   ├── minimal_server.py           # Python stdlib HTTP server for minimal-ui (calls app.cli directly)
│   ├── BUSINESS_RULES.md           # Official Business Rule Register (BR-01..BR-12 traceability)
│   ├── DECISION_LOG.md             # Implementation decision log (DL-001..DL-021)
│   └── tests/                      # 44 pytest unit, boundary, E2E & QA tests
├── minimal-ui/                     # Pure HTML5, CSS3, Vanilla JS interface
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── input/
│   └── sample_input.json           # Sample PS-072 evaluation request
├── output/
│   └── sample_output.json          # Corresponding output produced by `app.cli` for the sample above
├── docs/
│   ├── QA_REPORT.md                # Comprehensive QA, benchmark & compliance report
│   ├── GLOSSARY.md                 # Domain glossary
│   ├── MODULE_OWNERSHIP.md         # Individual module ownership detail
│   └── Design_Document.pdf         # Final design document
├── README.md
└── run_all_tests.py                # Single-command automated test runner
```

---

## 2. Diagrams

### Class Diagram (Core Evaluation Pipeline)
```mermaid
classDiagram
    class CandidateRawScoreResult {
        +String candidate_id
        +int total_questions
        +int attempted_questions
        +int correct_answers
        +int incorrect_answers
        +Decimal raw_score
        +List~SectionScoreResult~ section_results
    }
    class ProctoringPenaltyDecision {
        +String candidate_id
        +int max_severity
        +bool is_malpractice
        +bool is_disqualified
        +Decimal penalty_percentage
        +Decimal penalty_marks
        +Decimal score_after_penalty
    }
    class QualificationDecisionResult {
        +String candidate_id
        +Decimal attempt_percentage
        +bool attempt_requirement_met
        +bool all_sections_qualified
        +bool overall_qualified
        +String final_status
    }
    class NormalisationOutput {
        +String candidate_id
        +String shift_id
        +Decimal raw_or_penalized_score
        +Decimal normalised_score
        +bool no_normalisation
    }
    class CandidateMeritRecord {
        +String candidate_id
        +String category
        +Decimal raw_score
        +Decimal normalised_score
        +Decimal tie_breaker_section_score
        +int wrong_count
        +bool qualified
    }
    class RankedMeritEntry {
        +int rank
        +int category_rank
        +String candidate_id
        +Decimal total_marks
        +Decimal normalised_score
        +bool is_selected
        +bool allocated_under_gen
        +bool tie_unresolved
    }
    CandidateRawScoreResult --> ProctoringPenaltyDecision : feeds raw_score
    ProctoringPenaltyDecision --> QualificationDecisionResult : feeds disqualification
    ProctoringPenaltyDecision --> NormalisationOutput : feeds score_after_penalty
    NormalisationOutput --> CandidateMeritRecord : feeds normalised_score
    QualificationDecisionResult --> CandidateMeritRecord : feeds qualified
    CandidateMeritRecord --> RankedMeritEntry : ranked by compare_merit_records
```

### State Diagram (Candidate Evaluation & Re-evaluation Lifecycle)
```mermaid
stateDiagram-v2
    [*] --> REGISTERED
    REGISTERED --> APPEARED : Exam Submitted
    APPEARED --> SCORED : Challenges Applied, Raw & Dropped Scoring
    SCORED --> PENALISED : Cumulative Proctoring Severity Applied
    PENALISED --> DISQUALIFIED : Severity >= 10 or Malpractice
    PENALISED --> NOT_QUALIFIED : Attempts < 10%, Section Skipped, or Cut-off Failed
    PENALISED --> QUALIFIED : Attempts >= 10% and All Sections/Overall Cleared
    QUALIFIED --> NORMALISED : Shift Pooling & Ratio-Formula Normalisation
    DISQUALIFIED --> MERIT_RANKED : Excluded from Normalisation, Listed Unselected
    NOT_QUALIFIED --> MERIT_RANKED : Listed Unselected
    NORMALISED --> MERIT_RANKED : 5-Tier Tie-Breaker & GEN/Reserved Allocation
    MERIT_RANKED --> RE_EVALUATION : One-Time Request (Rule 11)
    RE_EVALUATION --> MERIT_RANKED : Version+1 & Dependent Recalculation
```

---

## 3. Business Rule Register (`BR-01` – `BR-12`)

| Rule ID | Rule Summary | Implementation |
| :--- | :--- | :--- |
| **BR-01** | Positive marking per question; negative marking is a fraction (1/3, or 1/4 if flagged) of a single-correct question's marks; zero penalty for `NOT_ATTEMPTED`; a multi-correct-option question needs an exact set match for full marks and scores 0 with **no** negative marking otherwise | `scoring.py::evaluate_question` |
| **BR-02** | Answer-key challenges resolve to `KEY_CHANGE` (key corrected, every candidate re-scored), `DROP` (full marks if attempted, else 0), or `REJECTED` (no change) | `challenges.py::apply_challenges`, `scoring.py::evaluate_question` |
| **BR-03** | Category relaxation applied to sectional and overall cut-offs: `OBC`/`EWS` +5pp, `SC`/`ST` +10pp, `PwD` +5pp cumulative; comparison uses the unrounded `Decimal` score | `qualification.py::get_category_relaxation_percentage` |
| **BR-04** | A late response becomes `NOT_ATTEMPTED`; a section with zero attempts is `section_skipped` and automatically fails its cut-off | `scoring.py`, `qualification.py` |
| **BR-05** | Cumulative proctoring severity across confirmed events: `4–6` = 5% deduction, `7–9` = 15% deduction, `>=10` or confirmed malpractice = Disqualified | `proctoring_penalty.py::calculate_proctoring_penalty` |
| **BR-06** | Shift normalisation: `normalised = ((GT-GA)/(ST-SA)) * (raw-SA) + GA`; a shift under 100 candidates is pooled with the next shift of the same calendar day | `normalisation.py::normalise_examination_scores`, `pool_shifts_by_same_day` |
| **BR-07** | Normalisation guard: if a group's `ST - SA` is zero (no spread), the group is flagged `no_normalisation` and keeps raw scores instead of dividing by zero | `normalisation.py::normalise_examination_scores` |
| **BR-08** | Minimum attempt threshold: `>= 10.00%` of total questions required (inclusive) | `qualification.py::evaluate_candidate_qualification` |
| **BR-09** | 5-tier merit tie-breaker (Normalised score → tie-breaker section score → fewer wrong → older DOB → alphabetical → `tie_unresolved`) | `merit_list.py::compare_merit_records` |
| **BR-10** | Reserved-category candidates ranking within the GEN quota are allocated to `GEN` without consuming reserved vacancies; category cut-off = normalised score at rank `vacancies x 10` in that category's qualified pool | `merit_list.py::generate_merit_list_entries`, `compute_category_cutoffs` |
| **BR-11** | One re-evaluation per candidate; duplicate rejected; version increments and the pipeline's dependent results regenerate on the next run | `re_evaluation.py::check_and_execute_re_evaluation` |
| **BR-12** | 28-digit `Decimal` precision internally, no premature rounding; raw/section scores displayed to 2 dp, normalised scores to 5 dp | `scoring.py`, `normalisation.py`, `merit_list.py` |

---

## 4. Normalisation Formula & Worked Example

This is **not** a Z-score / standard-deviation normalisation. The official formula is a ratio mapping between each shift-group's own statistics and the examination-wide statistics:

$$S_{normalised} = \left(\frac{GT - GA}{ST - SA}\right) \times (S_{raw} - SA) + GA$$

Where, for the candidate's pooled shift-group: `SA` = group mean score, `ST` = mean score of the group's top 0.1% (ceil, minimum 1) of candidates. Globally, across every non-disqualified candidate: `GA` = overall mean, `GT` = overall top-0.1% mean. A shift with fewer than 100 candidates is pooled with the next shift of the same calendar day before `SA`/`ST` are computed.

**Worked Example** (illustrative small cohort; mirrors `tests/test_boundary_cases.py::test_case_16b_worked_normalisation_example`, which uses the same engine on a larger cohort):
- Shift A (5 candidates: `40, 50, 60, 70, 100`): mean `SA = 64.00`; top 0.1% is minimum-1 → the single highest score → `ST = 100.00`
- Shift B (5 candidates: `30, 40, 50, 60, 90`): `SA = 54.00`, `ST = 90.00`
- Global (both shifts' 10 candidates combined): `GA = 59.00`, top 0.1% (minimum-1 → the single highest score, `100`) → `GT = 100.00`
- A Shift B candidate with raw score `60.00`:
  $$S_{normalised} = \left(\frac{100.00 - 59.00}{90.00 - 54.00}\right) \times (60.00 - 54.00) + 59.00 = 1.13\overline{8} \times 6.00 + 59.00 = \mathbf{65.83333}$$

---

## 5. Installation, Execution & Testing

### Install Python Dependencies
```bash
pip install -r backend/requirements.txt
```

### Run Automated Test Suite (Single Command)
```bash
python run_all_tests.py
```

### Run Standalone CLI Pipeline (No UI)
```bash
cd backend
python -m app.cli --input <input.json> --output <output.json>
```

### Run Minimal Web Interface (Python Stdlib + HTML5/CSS3/Vanilla JS)
```bash
cd backend
python minimal_server.py --host 127.0.0.1 --port 8090
```
Open `http://127.0.0.1:8090/` in your browser.

---

## 6. Sample Input and Output

`input/sample_input.json` is a self-contained 5-candidate, 2-section, 2-shift PS-072 request — sections, shifts, answer keys, one answer-key challenge (a dropped question), candidate responses and proctoring events (also served live by `minimal_server.py` at `GET /api/minimal/sample`). `output/sample_output.json` is the exact, unmodified result of running it through the real pipeline:

```bash
cd backend
python -m app.cli --input ../input/sample_input.json --output ../output/sample_output.json
```

The output contains the challenge audit log, per-shift statistics (group mean/top-mean, pooling flag), per-candidate raw/penalised/normalised scores and qualification status with `failure_reasons`, the final ranked merit list, per-category merit lists, and category cut-offs.

The spec-scale synthetic dataset described in `tests/test_e2e_integration.py` (4 sections, 100 questions, 6 shifts, 3,000 candidates, 400 proctoring flags, 15 challenges) is generated and injected through this same pipeline on every test run — no official PS-072 sample dataset was ever supplied, so this is the engine's full-scale validation path (see Known Limitations below and `docs/QA_REPORT.md`).

---

## 7. Individual Module Responsibilities

Work was divided equally — each member owns one third of the engine, one delivery surface, one test file set, and one share of the documentation.

| Member | Engine Modules (Rules) | Interface / Tests | Documentation |
| :--- | :--- | :--- | :--- |
| **Kodanda Rama M** (2462111) | `scoring.py`, `challenges.py` (BR-01, BR-02, BR-12) | `app/cli.py`, `run_all_tests.py`; `test_e2e_integration.py` | `README.md`, `Design_Document.pdf`, DL-001–DL-007 |
| **Merwin Pinto** (2462114) | `proctoring_penalty.py`, `qualification.py`, `re_evaluation.py` (BR-03, BR-04, BR-05, BR-08, BR-11) | `minimal_server.py`, `minimal-ui/`; `test_qa_comprehensive.py`, `test_minimal_server.py` | `DECISION_LOG.md`, DL-008–DL-014 |
| **Nanditha** (2462117) | `normalisation.py`, `merit_list.py` (BR-06, BR-07, BR-09, BR-10) | sample input/output; `test_boundary_cases.py` | `BUSINESS_RULES.md`, `QA_REPORT.md`, `GLOSSARY.md`, DL-015–DL-021 |

Full detail and shared responsibilities: [docs/MODULE_OWNERSHIP.md](docs/MODULE_OWNERSHIP.md).

---

## 8. Glossary & Business Rule Register

- Domain terms: [docs/GLOSSARY.md](docs/GLOSSARY.md)
- Full rule-to-code-to-test traceability: `backend/BUSINESS_RULES.md` and Section 3 above.
- Implementation decision log (21 entries, `DL-001`–`DL-021`): `backend/DECISION_LOG.md`.

---

## 9. Known Limitations

- **No official dataset was ever provided.** No official PS-072 sample input/expected-output files were supplied to the team. The engine is instead verified against hand-calculated boundary cases for every BR-01..BR-12 rule (`test_boundary_cases.py`, `test_qa_comprehensive.py`), an independent seeded-random oracle (`test_hidden_simulation_seeded_random_independent_oracle`), and a synthetic dataset built to the brief's own stated benchmark scale — 4 sections/100 questions, 6 shifts, 3,000 candidates, 400 proctoring flags, 15 challenges — injected through the real pipeline with hand-computed cross-checks (`test_spec_scale_dataset_injection_and_cross_check`). See `docs/QA_REPORT.md`.
- **`app/main.py` (FastAPI REST backend) is legacy and not maintained.** It predates the BR-01..BR-12 correction against the official brief, still calls the engine modules with their pre-correction signatures, and will raise if started. The official brief is explicitly "command-file driven; no UI," so effort was spent correcting and testing `app/cli.py` (the graded deliverable) and `minimal_server.py` (the documented minimal UI demo) rather than reworking the unrequired REST/database layer. It remains in the repository as a record of an earlier iteration.
- **No persistence for the CLI/minimal-UI path.** `minimal_server.py` and `app.cli` run the engines in-memory/file-to-file on each invocation; there is no database-backed history of prior runs outside the legacy FastAPI layer.
- **AI-agent module descoped.** An earlier Llama/RAG-based conversational analytics agent (Git history commit `1f89c32`) and the full React dashboard (commit `d9c5e74`) were removed from this final submission to keep the codebase strictly scoped to the mandatory PS-072 engine and a minimal HTML/CSS/JS interface, per the Week 4 submission brief.
- **Single-process, single-run evaluation.** The engines are pure functions over an in-memory candidate list; there is no distributed/batch processing beyond what was benchmarked (3,000 candidates in under 10 seconds, see `docs/QA_REPORT.md`).

---

## 10. Quality Assurance & Audit

See [docs/QA_REPORT.md](docs/QA_REPORT.md) for the complete QA report, traceability matrix, performance benchmarks (`100` to `10,000` candidates), and submission checklist.

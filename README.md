# Online Exam Proctoring Result Engine

**Team ID:** AI-056  
**Problem Statement:** PS-072 — Online Exam Proctoring Result Engine with Negative Marking, Sectional Cut-offs and Shift Normalisation  
**Repository:** `AI-056-PS-072` (`https://github.com/rajkaran126/AI-056-PS-072.git`)

A deterministic, 28-digit `Decimal`-precision Python examination evaluation engine with a minimal HTML5, CSS3, and Vanilla JavaScript interface served via Python's standard library.

---

## 1. Directory Structure

```text
AI-056-PS-072/
├── backend/
│   ├── app/
│   │   ├── cli.py                  # Standalone file-driven CLI pipeline
│   │   ├── main.py                 # FastAPI REST backend
│   │   ├── core/                   # Configuration & DB session setup
│   │   ├── engines/                # Deterministic PS-072 calculation engines
│   │   │   ├── scoring.py          # Positive/negative marking, dropped questions
│   │   │   ├── proctoring_penalty.py # Cumulative severity deductions & disqualification
│   │   │   ├── qualification.py    # 10% attempt threshold & category-relaxed cut-offs
│   │   │   ├── normalisation.py    # Shift pooling (<100), Z-score mapping & SD guard
│   │   │   ├── merit_list.py       # 5-tier tie-breaker, GEN/reserved allocation & cut-offs
│   │   │   └── re_evaluation.py    # One-time re-evaluation & version control
│   │   ├── models/                 # SQLAlchemy ORM models
│   │   └── schemas/                # Pydantic schemas
│   ├── minimal_server.py           # Python stdlib HTTP server for minimal-ui
│   ├── BUSINESS_RULES.md           # Official Business Rule Register
│   ├── DECISION_LOG.md             # Implementation decision log
│   └── tests/                      # 40 pytest unit, boundary, E2E, QA & benchmark tests
├── minimal-ui/                     # Pure HTML5, CSS3, Vanilla JS interface
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── docs/
│   └── QA_REPORT.md                # Comprehensive QA, benchmark & compliance report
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
    NormalisationOutput --> RankedMeritEntry : feeds normalised_score
    QualificationDecisionResult --> RankedMeritEntry : feeds qualified
```

### State Diagram (Candidate Evaluation & Re-evaluation Lifecycle)
```mermaid
stateDiagram-v2
    [*] --> REGISTERED
    REGISTERED --> APPEARED : Exam Submitted
    APPEARED --> SCORED : Raw & Dropped Scoring
    SCORED --> PENALISED : Cumulative Proctoring Severity Applied
    PENALISED --> DISQUALIFIED : Severity >= 10 or Malpractice
    PENALISED --> NOT_QUALIFIED : Attempts < 10% or Sectional Cut-off Failed
    PENALISED --> QUALIFIED : Attempts >= 10% and All Sections Cleared
    QUALIFIED --> NORMALISED : Shift Pooling & Z-Score Normalisation
    NORMALISED --> MERIT_RANKED : 5-Tier Tie-Breaker & GEN/Reserved Allocation
    MERIT_RANKED --> RE_EVALUATION : One-Time Request (Rule 11)
    RE_EVALUATION --> MERIT_RANKED : Version+1 & Dependent Recalculation
```

---

## 3. Business Rule Register (`BR-01` – `BR-12`)

| Rule ID | Rule Summary | Implementation |
| :--- | :--- | :--- |
| **BR-01** | Positive/negative marking, zero penalty for `NOT_ATTEMPTED`, exact set match for multi-correct | `scoring.py::evaluate_question` |
| **BR-02** | Dropped questions (`AWARD_ALL`, `AWARD_NONE`, `AWARD_CORRECT_ONLY`); `MARKED_FOR_REVIEW` without option = `NOT_ATTEMPTED` | `scoring.py::evaluate_question` |
| **BR-03** | Category relaxation: `OBC`/`EWS` -5pp, `SC`/`ST` -10pp, `PwD` -5pp cumulative; unrounded `>=` comparison | `qualification.py::get_category_relaxation_percentage` |
| **BR-04** | Late responses become `NOT_ATTEMPTED`; skipped sections fail sectional qualification | `scoring.py`, `qualification.py` |
| **BR-05** | Cumulative proctoring severity: `4–6` = 5% deduction, `7–9` = 15% deduction, `>=10` or malpractice = Disqualified | `proctoring_penalty.py::calculate_proctoring_penalty` |
| **BR-06** | Shift normalisation & small-shift pooling (`<100` pooled; `==100` not pooled); Top 0.1% ceiling (`1500 -> 2`) | `normalisation.py::normalise_examination_scores` |
| **BR-07** | Normalisation denominator guard: `SD_j <= 0` raises `NormalisationGuardError` | `normalisation.py::normalise_examination_scores` |
| **BR-08** | Minimum attempt threshold: `>= 10.00%` of total questions required | `qualification.py::evaluate_candidate_qualification` |
| **BR-09** | 5-tier merit tie-breaker (Normalised → Section 1 → Fewer wrong → Older DOB → Alphabetical → `tie_unresolved`) | `merit_list.py::compare_merit_records` |
| **BR-10** | Reserved-category candidates scoring `>= GEN` cut-off allocated to `GEN` without consuming reserved vacancies | `merit_list.py::generate_merit_list_entries` |
| **BR-11** | One re-evaluation per candidate; duplicate rejected; version increments and dependent results regenerate | `re_evaluation.py::check_and_execute_re_evaluation` |
| **BR-12** | 28-digit `Decimal` precision internally; raw scores displayed to 2 dp, normalised scores to 5 dp | `scoring.py`, `normalisation.py`, `minimal-ui/app.js` |

---

## 4. Normalisation Formula & Worked Example

$$S_{nij} = \left(\frac{S_{ij} - M_j}{SD_j}\right) \times SD_g + M_g$$

**Worked Example:**
- Shift 1 (`N = 100`, 50×`60.00`, 50×`80.00`): $M_1 = 70.00$, $SD_1 = 10.00$
- Shift 2 (`N = 100`, 50×`50.00`, 50×`70.00`): $M_2 = 60.00$, $SD_2 = 10.00$
- Global (`N = 200`): $M_g = 65.00$, $SD_g = \sqrt{125} \approx 11.1803398875$
- Candidate in Shift 2 with $S_{i2} = 70.00$:
  $$S_{ni2} = \left(\frac{70.00 - 60.00}{10.00}\right) \times 11.1803398875 + 65.00 = 76.1803398875 \rightarrow \mathbf{76.18034}$$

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

## 6. Quality Assurance & Audit

See [docs/QA_REPORT.md](docs/QA_REPORT.md) for the complete QA report, traceability matrix, performance benchmarks (`100` to `10,000` candidates), and submission checklist.

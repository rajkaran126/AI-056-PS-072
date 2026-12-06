# Online Exam Proctoring Result Engine — Official Business Rule Register
**Project:** AI-056
**Problem Statement:** PS-072 – Online Exam Proctoring Result Engine with Negative Marking, Sectional Cut-offs and Shift Normalisation.

This register maps each rule in the official PS-072 brief (BR-01 through
BR-12) to its implementation and its automated test coverage. It reflects
the engine as corrected against the official brief, not the earlier,
pre-correction implementation.

---

## Strict Rule Register & Implementation Mapping

### BR-01 – Scoring
- **Description:** A correct response earns the question's configured `marks_per_correct`. A wrong response on a single-correct-option question deducts a fraction of that mark (1/3 by default, 1/4 in a section flagged `negative_marking_quarter`). Not-attempted earns zero with no penalty. A question with more than one correct option in the key requires an **exact set match** for full marks; any partial/incorrect selection on such a question scores **zero with no negative marking**.
- **Implementation:** [app/engines/scoring.py](app/engines/scoring.py) `evaluate_question`, `score_candidate_responses`
- **Test Coverage:** `test_boundary_cases.py::test_case_11_multiple_correct_options_exact_match`, `test_case_11b_multiple_correct_options_partial_no_penalty`, `test_case_11c_single_correct_negative_is_a_fraction_of_marks`

### BR-02 – Dropped Questions & Answer-Key Challenges
- **Description:** A challenge against a question resolves to one of three decisions: `KEY_CHANGE` (the correct option(s) are overridden and every candidate of the affected paper is re-scored against the corrected key), `DROP` (the question is removed from scoring — every candidate receives full marks for it **only if they attempted it**, otherwise zero; the section's maximum marks are unchanged), or `REJECTED` (no change). Challenges are applied before scoring so the effective key/drop-set is used uniformly.
- **Implementation:** [app/engines/challenges.py](app/engines/challenges.py) `apply_challenges`; [app/engines/scoring.py](app/engines/scoring.py) `evaluate_question` (`DROPPED_FULL` / `DROPPED_ZERO`)
- **Test Coverage:** `test_boundary_cases.py::test_case_10_dropped_question_marked_review_no_option`, `test_case_10b_dropped_question_attempted_gets_full_marks`, `test_case_12_key_change_challenge_rescoring`, `test_case_12b_key_change_missing_options_raises`

### BR-03 – Category Relaxation
- **Description:** Category relaxation is applied to the cut-off percentage, both sectional and overall:
  - OBC / EWS: +5 percentage points
  - SC / ST: +10 percentage points
  - PwD: an additional +5 percentage points, cumulative with the category's own relaxation
- **Implementation:** [app/engines/qualification.py](app/engines/qualification.py) `get_category_relaxation_percentage`, `evaluate_candidate_qualification`
- **Test Coverage:** `test_boundary_cases.py::test_case_01_exact_sectional_cut_off`, `test_case_02_one_mark_below_cut_off`, `test_case_03_category_relaxed_cut_off_boundary`

### BR-04 – Late Responses & Section Skipped
- **Description:** A response recorded after the section's time window closed (`is_late`) is treated as `NOT_ATTEMPTED`. A section in which the candidate attempted zero questions is flagged `section_skipped` and automatically fails that section's cut-off regardless of relaxation.
- **Implementation:** [app/engines/scoring.py](app/engines/scoring.py) `evaluate_question`, `score_candidate_responses` (`section_skipped`); [app/engines/qualification.py](app/engines/qualification.py) `evaluate_candidate_qualification`
- **Test Coverage:** `test_boundary_cases.py::test_case_20b_section_skipped_fails_cutoff_automatically`, `test_case_20c_late_response_is_not_attempted`

### BR-05 – Proctoring Penalties
- **Description:** Proctoring severity is **cumulative** across a candidate's confirmed events:
  - Cumulative severity 4–6: 5% score deduction
  - Cumulative severity 7–9: 15% score deduction
  - Cumulative severity ≥ 10, **or** any event flagged confirmed malpractice: immediate disqualification (score forced to 0)
- **Implementation:** [app/engines/proctoring_penalty.py](app/engines/proctoring_penalty.py) `calculate_proctoring_penalty`
- **Test Coverage:** `test_boundary_cases.py::test_case_06_severity_6_penalty`, `test_case_07_severity_7_penalty`, `test_case_08_severity_9_penalty`, `test_case_09_severity_10_disqualifies`, `test_case_09b_confirmed_malpractice_disqualifies_regardless_of_severity`

### BR-06 – Shift Normalisation Formula & Pooling
- **Description:** Normalisation is **not** a Z-score. Each candidate's score is converted with:

  `normalised = ((GT − GA) / (ST − SA)) × (raw − SA) + GA`

  where `GA`/`GT` are the global mean and global top-0.1%-mean (across every non-disqualified candidate of the examination), and `SA`/`ST` are the same two statistics computed over the candidate's own shift (or pooled shift-group). A shift with fewer than 100 candidates is pooled with the **next shift of the same calendar day** (cascading forward until the pooled group reaches 100 or no further same-day shift remains). Disqualified candidates are excluded from normalisation entirely.
- **Implementation:** [app/engines/normalisation.py](app/engines/normalisation.py) `normalise_examination_scores`, `pool_shifts_by_same_day`, `calculate_top_percentile_count`
- **Test Coverage:** `test_boundary_cases.py::test_case_13_shift_exactly_100_candidates_not_pooled`, `test_case_14_shift_with_99_candidates_pools_with_next_same_day_shift`, `test_case_14b_undersized_shift_on_different_days_is_not_pooled_together`, `test_case_15_top_0_1_percent_of_1500_is_2`, `test_case_15b_top_percentile_minimum_is_1`, `test_case_16b_worked_normalisation_example`

### BR-07 – Normalisation Guard (Zero Variance)
- **Description:** If a shift/group's top-mean equals its mean (`ST == SA`, i.e. every candidate scored identically — zero spread), the ratio formula's denominator is zero. Rather than raising or dividing by zero, the engine sets `no_normalisation=True` for that group and falls back to each candidate's raw (post-penalty) score unchanged.
- **Implementation:** [app/engines/normalisation.py](app/engines/normalisation.py) `normalise_examination_scores` (`no_normalisation` flag on `ShiftStats` / `NormalisationOutput`)
- **Test Coverage:** `test_boundary_cases.py::test_case_16_zero_variance_falls_back_to_raw_no_normalisation_flag`

### BR-08 – Minimum Attempts Threshold
- **Description:** A candidate who attempts fewer than 10% of the total examination questions fails qualification outright. Exactly 10.00% is an inclusive pass.
- **Implementation:** [app/engines/qualification.py](app/engines/qualification.py) `evaluate_candidate_qualification` (`NOT_QUALIFIED_MIN_ATTEMPT`)
- **Test Coverage:** `test_boundary_cases.py::test_case_04_exactly_10_percent_attempts`, `test_case_05_below_10_percent_attempts`

### BR-09 – Merit List Tie-Breaking
- **Description:** Candidates are ranked by, in order:
  1. Higher normalised score (descending)
  2. Higher score in the exam's designated tie-breaker section (descending)
  3. Fewer incorrect answers overall (ascending)
  4. Older date of birth (ascending)
  5. Alphabetical name (ascending)

  If all five criteria match, `tie_unresolved=True` is recorded rather than applying an arbitrary hidden rule.
- **Implementation:** [app/engines/merit_list.py](app/engines/merit_list.py) `compare_merit_records`, `generate_merit_list_entries`, `build_category_merit_list`
- **Test Coverage:** `test_boundary_cases.py::test_case_17_full_merit_list_tie`

### BR-10 – Category Cut-offs & GEN Allocation
- **Description:** A reserved-category (OBC/SC/ST/EWS) candidate who ranks within the GEN quota is allocated against the **GEN** quota and does not consume a reserved-category vacancy. A category's cut-off is the normalised score of the candidate at rank `vacancies × 10` within that category's own qualified pool (the GEN pool is every qualified candidate); if the pool has fewer candidates than that window, the cut-off falls back to the weakest candidate in the pool.
- **Implementation:** [app/engines/merit_list.py](app/engines/merit_list.py) `generate_merit_list_entries`, `compute_category_cutoffs`
- **Test Coverage:** `test_boundary_cases.py::test_case_18_sc_candidate_above_gen_threshold_and_category_cutoff`

### BR-11 – Re-Evaluation Restriction
- **Description:** Exactly ONE re-evaluation is allowed per candidate. A second request is rejected outright. An accepted request increments the result version and preserves the prior result and a full audit trail; the operation is strictly transactional (no partial state).
- **Implementation:** [app/engines/re_evaluation.py](app/engines/re_evaluation.py) `check_and_execute_re_evaluation`
- **Test Coverage:** `test_boundary_cases.py::test_case_19_second_re_evaluation_attempt_rejected`, `test_case_19b_first_re_evaluation_accepted_and_versions`

### BR-12 – Precision & Rounding
- **Description:** All arithmetic is performed in Python `Decimal` with 28-digit precision; nothing is rounded until final presentation. Raw/section scores are displayed to 2 decimal places; normalised scores are displayed to 5 decimal places. Qualification and cut-off comparisons are performed on the full-precision Decimal values, never on the rounded display strings.
- **Implementation:** [app/engines/scoring.py](app/engines/scoring.py), [app/engines/normalisation.py](app/engines/normalisation.py), [app/engines/merit_list.py](app/engines/merit_list.py)
- **Test Coverage:** `test_boundary_cases.py::test_case_20_score_precision_and_rounding`; `test_qa_comprehensive.py::test_precision_unrounded_cutoff_comparison`

---

## Overall Qualification Status Priority

When more than one failure condition applies simultaneously to a candidate,
`evaluate_candidate_qualification` reports them in this fixed priority order
(highest first): `DISQUALIFIED` (proctoring) > `NOT_QUALIFIED_MIN_ATTEMPT`
(BR-06) > `NOT_QUALIFIED_SECTIONAL` (BR-03/BR-04) > `NOT_QUALIFIED_OVERALL`
(overall cut-off) > `QUALIFIED`.

## Pipeline Order (app/cli.py)

challenges (BR-02) → scoring (BR-01) → proctoring penalty (BR-05) →
qualification (BR-03/BR-04/BR-08) → shift normalisation (BR-06/BR-07) →
merit list & category cut-offs (BR-09/BR-10) → re-evaluation (BR-11).

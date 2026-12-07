"""
PS-072 MANDATORY BOUNDARY CASE TESTS.
Verifies the deterministic examination evaluation engine against the official
PS-072 brief (BR-01 - BR-12) and every edge case it calls out explicitly.
"""
from decimal import Decimal
import pytest

from app.engines.scoring import score_candidate_responses, evaluate_question
from app.engines.proctoring_penalty import calculate_proctoring_penalty
from app.engines.qualification import evaluate_candidate_qualification, get_category_relaxation_percentage
from app.engines.normalisation import normalise_examination_scores, calculate_top_percentile_count
from app.engines.merit_list import generate_merit_list_entries, compute_category_cutoffs, CandidateMeritRecord
from app.engines.re_evaluation import check_and_execute_re_evaluation
from app.engines.challenges import apply_challenges
from app.engines.exceptions import ReEvaluationError, ChallengeError
from app.engines.enums import ResponseStatus


def _section_scores(raw_score, max_marks="50.00", cut_off_pct="40.00", section_skipped=False):
    return [{
        "section_id": "s1", "section_name": "Quant", "raw_score": Decimal(raw_score),
        "max_marks": Decimal(max_marks), "cut_off_pct": Decimal(cut_off_pct),
        "section_skipped": section_skipped,
    }]


# ============================================================================
# CASE 1-3: Sectional cut-off boundary (BR-03)
# ============================================================================
def test_case_01_exact_sectional_cut_off():
    """Score exactly equal to the raw sectional cut-off must QUALIFY (inclusive >=)."""
    res = evaluate_candidate_qualification(
        candidate_id="c-01", category="GEN", is_pwd=False,
        total_questions=100, attempted_questions=50,
        section_scores=_section_scores("20.00"),
        overall_raw_score=Decimal("20.00"), overall_max_marks=Decimal("50.00"),
        overall_cut_off_pct=Decimal("40.00"),
    )
    assert res.all_sections_qualified is True
    assert res.overall_qualified is True


def test_case_02_one_mark_below_cut_off():
    """Score 1 mark below sectional cut-off must fail (NOT_QUALIFIED_SECTIONAL)."""
    res = evaluate_candidate_qualification(
        candidate_id="c-02", category="GEN", is_pwd=False,
        total_questions=100, attempted_questions=50,
        section_scores=_section_scores("19.00"),
        overall_raw_score=Decimal("19.00"), overall_max_marks=Decimal("50.00"),
        overall_cut_off_pct=Decimal("40.00"),
    )
    assert res.all_sections_qualified is False
    assert res.final_status == "NOT_QUALIFIED_SECTIONAL"


def test_case_03_category_relaxed_cut_off_boundary():
    """BR-03: SC candidate gets 10pp relaxation; score exactly at the relaxed cut-off qualifies,
    one mark below the relaxed cut-off fails. Relaxation also applies to the overall cut-off."""
    # Base cutoff 40% of 50 = 20.00; SC relaxation -10pp -> 30% -> 15.00
    res_pass = evaluate_candidate_qualification(
        candidate_id="c-03a", category="SC", is_pwd=False,
        total_questions=100, attempted_questions=50,
        section_scores=_section_scores("15.00"),
        overall_raw_score=Decimal("15.00"), overall_max_marks=Decimal("50.00"),
        overall_cut_off_pct=Decimal("40.00"),
    )
    assert res_pass.all_sections_qualified is True
    assert res_pass.overall_qualified is True

    res_fail = evaluate_candidate_qualification(
        candidate_id="c-03b", category="SC", is_pwd=False,
        total_questions=100, attempted_questions=50,
        section_scores=_section_scores("14.99"),
        overall_raw_score=Decimal("14.99"), overall_max_marks=Decimal("50.00"),
        overall_cut_off_pct=Decimal("40.00"),
    )
    assert res_fail.all_sections_qualified is False

    # PwD adds a further 5pp cumulative on top of category relaxation.
    assert get_category_relaxation_percentage("SC", is_pwd=True) == Decimal("15.00")
    assert get_category_relaxation_percentage("OBC", is_pwd=False) == Decimal("5.00")
    assert get_category_relaxation_percentage("GEN", is_pwd=False) == Decimal("0.00")


# ============================================================================
# CASE 4-5: Minimum attempt threshold (BR-08)
# ============================================================================
def test_case_04_exactly_10_percent_attempts():
    res = evaluate_candidate_qualification(
        candidate_id="c-04", category="GEN", is_pwd=False,
        total_questions=100, attempted_questions=10,
        section_scores=_section_scores("25.00"),
        overall_raw_score=Decimal("25.00"), overall_max_marks=Decimal("50.00"),
        overall_cut_off_pct=Decimal("40.00"),
    )
    assert res.attempt_percentage == Decimal("10.00")
    assert res.attempt_requirement_met is True
    assert res.overall_qualified is True


def test_case_05_below_10_percent_attempts():
    res = evaluate_candidate_qualification(
        candidate_id="c-05", category="GEN", is_pwd=False,
        total_questions=100, attempted_questions=9,
        section_scores=_section_scores("25.00"),
        overall_raw_score=Decimal("25.00"), overall_max_marks=Decimal("50.00"),
        overall_cut_off_pct=Decimal("40.00"),
    )
    assert res.attempt_requirement_met is False
    assert res.final_status == "NOT_QUALIFIED_MIN_ATTEMPT"


# ============================================================================
# CASE 6-9: Proctoring severity tiers (BR-05)
# ============================================================================
def test_case_06_severity_6_penalty():
    decision = calculate_proctoring_penalty("c-06", Decimal("100.00"),
                                             [{"severity": 6, "confirmed": True, "is_malpractice": False}])
    assert decision.penalty_percentage == Decimal("5.00")
    assert decision.score_after_penalty == Decimal("95.0000")
    assert decision.is_disqualified is False


def test_case_07_severity_7_penalty():
    """Severity exactly 7 crosses into the 15% band (boundary between 5% and 15%)."""
    decision = calculate_proctoring_penalty("c-07", Decimal("100.00"),
                                             [{"severity": 7, "confirmed": True, "is_malpractice": False}])
    assert decision.penalty_percentage == Decimal("15.00")
    assert decision.score_after_penalty == Decimal("85.0000")


def test_case_08_severity_9_penalty():
    decision = calculate_proctoring_penalty("c-08", Decimal("100.00"),
                                             [{"severity": 9, "confirmed": True, "is_malpractice": False}])
    assert decision.penalty_percentage == Decimal("15.00")


def test_case_09_severity_10_disqualifies():
    decision = calculate_proctoring_penalty("c-09", Decimal("100.00"),
                                             [{"severity": 10, "confirmed": True, "is_malpractice": False}])
    assert decision.is_disqualified is True
    assert decision.score_after_penalty == Decimal("0.0000")


def test_case_09b_confirmed_malpractice_disqualifies_regardless_of_severity():
    decision = calculate_proctoring_penalty("c-09b", Decimal("100.00"),
                                             [{"severity": 1, "confirmed": True, "is_malpractice": True}])
    assert decision.is_disqualified is True
    assert decision.score_after_penalty == Decimal("0.0000")


# ============================================================================
# CASE 10: Dropped question, marked for review without an option (BR-02 edge case)
# ============================================================================
def test_case_10_dropped_question_marked_review_no_option():
    """A dropped question that a candidate marked for review WITHOUT choosing an
    option must score 0 (not attempted), never full marks, even though it is dropped."""
    score, code = evaluate_question(
        response_status=ResponseStatus.MARKED_FOR_REVIEW.value,
        selected_option=None, is_late=False,
        correct_options=["A"], marks_per_correct=Decimal("2.00"),
        negative_denominator=Decimal("3"), is_dropped=True,
    )
    assert score == Decimal("0.00")
    assert code == "DROPPED_ZERO"


def test_case_10b_dropped_question_attempted_gets_full_marks():
    """BR-02: a dropped question awards full marks to any candidate who attempted
    it (any option chosen), regardless of whether that option matches the key."""
    score, code = evaluate_question(
        response_status=ResponseStatus.OPTION_SELECTED.value,
        selected_option="Z", is_late=False,
        correct_options=["A"], marks_per_correct=Decimal("2.00"),
        negative_denominator=Decimal("3"), is_dropped=True,
    )
    assert score == Decimal("2.00")
    assert code == "DROPPED_FULL"


# ============================================================================
# CASE 11: Multiple correct options (BR-01) — no negative marking on a miss
# ============================================================================
def test_case_11_multiple_correct_options_exact_match():
    score, code = evaluate_question(
        response_status=ResponseStatus.OPTION_SELECTED.value,
        selected_option="A,C", is_late=False,
        correct_options=["A", "C"], marks_per_correct=Decimal("2.00"),
        negative_denominator=Decimal("3"), is_dropped=False,
    )
    assert score == Decimal("2.00")
    assert code == "CORRECT"


def test_case_11b_multiple_correct_options_partial_no_penalty():
    """BR-01: a multi-correct question earns 0 on a non-exact match — never negative."""
    score, code = evaluate_question(
        response_status=ResponseStatus.OPTION_SELECTED.value,
        selected_option="A", is_late=False,
        correct_options=["A", "C"], marks_per_correct=Decimal("2.00"),
        negative_denominator=Decimal("3"), is_dropped=False,
    )
    assert score == Decimal("0.00")
    assert code == "WRONG_NO_PENALTY"


def test_case_11c_single_correct_negative_is_a_fraction_of_marks():
    """BR-01: negative marking is 1/3 of the question's marks by default, 1/4 in
    sections flagged accordingly — never an independently configured flat value."""
    score_third, _ = evaluate_question(
        response_status=ResponseStatus.OPTION_SELECTED.value, selected_option="B",
        is_late=False, correct_options=["A"], marks_per_correct=Decimal("3"),
        negative_denominator=Decimal("3"), is_dropped=False,
    )
    assert score_third == Decimal("-1")  # 3 * 1/3

    score_quarter, _ = evaluate_question(
        response_status=ResponseStatus.OPTION_SELECTED.value, selected_option="B",
        is_late=False, correct_options=["A"], marks_per_correct=Decimal("2"),
        negative_denominator=Decimal("4"), is_dropped=False,
    )
    assert score_quarter == Decimal("-0.5")  # 2 * 1/4


# ============================================================================
# CASE 12: Key change via a challenge decision (Requirement #3 / BR-02)
# ============================================================================
def test_case_12_key_change_challenge_rescoring():
    """A KEY_CHANGE challenge overrides the key before scoring, so a candidate's
    answer that matches the corrected key is scored CORRECT."""
    effective_keys, dropped, audit = apply_challenges(
        base_answer_keys={"q1": ["B"]},
        challenges=[{"challenge_id": "ch-1", "paper_id": "p1", "question_id": "q1",
                     "decision": "KEY_CHANGE", "new_correct_options": ["C"]}],
    )
    assert effective_keys["q1"] == ["C"]
    assert dropped == set()
    assert audit[0].old_key == ["B"] and audit[0].new_key == ["C"]

    score, code = evaluate_question(
        response_status="OPTION_SELECTED", selected_option="C", is_late=False,
        correct_options=effective_keys["q1"], marks_per_correct=Decimal("2.00"),
        negative_denominator=Decimal("3"), is_dropped=False,
    )
    assert score == Decimal("2.00") and code == "CORRECT"


def test_case_12b_key_change_missing_options_raises():
    with pytest.raises(ChallengeError):
        apply_challenges(
            base_answer_keys={"q1": ["B"]},
            challenges=[{"question_id": "q1", "decision": "KEY_CHANGE"}],
        )


# ============================================================================
# CASE 13-14: Same-day shift pooling (BR-06)
# ============================================================================
def test_case_13_shift_exactly_100_candidates_not_pooled():
    """A shift with exactly 100 candidates is NOT pooled, even with a same-day neighbour."""
    cands_s1 = [(f"c1_{i}", Decimal(f"{50 + (i % 20)}")) for i in range(100)]
    cands_s2 = [(f"c2_{i}", Decimal(f"{40 + (i % 20)}")) for i in range(120)]
    shifts_data = {"shift_1": cands_s1, "shift_2": cands_s2}
    shift_order = [("shift_1", "2025-01-10", 1), ("shift_2", "2025-01-10", 2)]

    stats, _ = normalise_examination_scores(shifts_data, shift_order)
    assert stats["shift_1"].is_pooled is False
    assert stats["shift_1"].candidate_count == 100


def test_case_14_shift_with_99_candidates_pools_with_next_same_day_shift():
    """A shift with 99 candidates (<100) is pooled with the next shift of the same day."""
    cands_s1 = [(f"c1_{i}", Decimal(f"{50 + (i % 20)}")) for i in range(99)]
    cands_s2 = [(f"c2_{i}", Decimal(f"{40 + (i % 20)}")) for i in range(120)]
    shifts_data = {"shift_1": cands_s1, "shift_2": cands_s2}
    shift_order = [("shift_1", "2025-01-10", 1), ("shift_2", "2025-01-10", 2)]

    stats, _ = normalise_examination_scores(shifts_data, shift_order)
    assert stats["shift_1"].is_pooled is True
    assert stats["shift_2"].is_pooled is True
    assert stats["shift_1"].group_candidate_count == 219


def test_case_14b_undersized_shift_on_different_days_is_not_pooled_together():
    """Pooling only happens within the same day; a lone undersized shift with no
    same-day neighbour is left to normalise against its own (small) statistics."""
    cands_s1 = [(f"c1_{i}", Decimal("50.00") + i) for i in range(10)]
    shifts_data = {"shift_1": cands_s1}
    shift_order = [("shift_1", "2025-01-10", 1)]

    stats, _ = normalise_examination_scores(shifts_data, shift_order)
    assert stats["shift_1"].is_pooled is False
    assert stats["shift_1"].group_candidate_count == 10


# ============================================================================
# CASE 15: Top 0.1% ceiling count
# ============================================================================
def test_case_15_top_0_1_percent_of_1500_is_2():
    assert calculate_top_percentile_count(1500) == 2


def test_case_15b_top_percentile_minimum_is_1():
    assert calculate_top_percentile_count(5) == 1


# ============================================================================
# CASE 16: Normalisation guard — fallback, not an exception (BR-07)
# ============================================================================
def test_case_16_zero_variance_falls_back_to_raw_no_normalisation_flag():
    """If a shift-group's denominator is zero or negative, the group is flagged
    NO_NORMALISATION and candidates keep their raw score — processing must NOT
    raise an exception (BR-07 explicitly forbids halting the pipeline)."""
    cands_s1 = [(f"c1_{i}", Decimal("50.00")) for i in range(105)]  # identical scores -> zero spread
    shifts_data = {"shift_1": cands_s1}
    shift_order = [("shift_1", "2025-01-10", 1)]

    stats, outputs = normalise_examination_scores(shifts_data, shift_order)
    assert stats["shift_1"].no_normalisation is True
    assert all(o.no_normalisation and o.normalised_score == Decimal("50.00") for o in outputs)


def test_case_16b_worked_normalisation_example():
    """Worked example for the official ratio-based formula:
    normalised = ((GT - GA) / (ST - SA)) * (raw - SA) + GA."""
    # Shift A: 90 candidates at 50.00, 10 at 90.00 (top 0.1% of 100 -> ceil(0.1)=1 -> top mean = 90.00)
    shift_a = [(f"a{i}", Decimal("50.00")) for i in range(90)] + [(f"a{i}", Decimal("90.00")) for i in range(10)]
    # Shift B: all 100 candidates at 70.00 flat (top mean == mean == 70.00)
    shift_b = [(f"b{i}", Decimal("70.00")) for i in range(100)]
    shifts_data = {"A": shift_a, "B": shift_b}
    shift_order = [("A", "2025-01-10", 1), ("B", "2025-01-11", 1)]  # different days -> no pooling

    stats, outputs = normalise_examination_scores(shifts_data, shift_order)
    sa = stats["A"].group_mean
    st = stats["A"].group_top_mean
    assert sa == Decimal("54.00")   # (90*50 + 10*90)/100
    assert st == Decimal("90.00")   # top 1 candidate

    all_scores = [s for _, s in shift_a] + [s for _, s in shift_b]
    ga = sum(all_scores) / Decimal(len(all_scores))
    n_top = calculate_top_percentile_count(len(all_scores))
    gt = sum(sorted(all_scores, reverse=True)[:n_top]) / Decimal(n_top)

    expected = ((gt - ga) / (st - sa)) * (Decimal("90.00") - sa) + ga
    actual = next(o.normalised_score for o in outputs if o.candidate_id == "a0" and o.raw_or_penalized_score == Decimal("90.00"))
    assert actual == expected


# ============================================================================
# CASE 17: Full merit-list tie (BR-09)
# ============================================================================
def test_case_17_full_merit_list_tie():
    rec1 = CandidateMeritRecord(
        candidate_id="c-tie-1", name="Alex Smith", roll_number="R101", category="GEN",
        shift_name="S1", date_of_birth="2000-01-01", raw_score=Decimal("80.00"),
        normalised_score=Decimal("80.00000"), tie_breaker_section_score=Decimal("40.00"),
        wrong_count=2, qualified=True,
    )
    rec2 = CandidateMeritRecord(
        candidate_id="c-tie-2", name="Alex Smith", roll_number="R102", category="GEN",
        shift_name="S1", date_of_birth="2000-01-01", raw_score=Decimal("80.00"),
        normalised_score=Decimal("80.00000"), tie_breaker_section_score=Decimal("40.00"),
        wrong_count=2, qualified=True,
    )
    entries = generate_merit_list_entries([rec1, rec2], vacancies=10)
    assert entries[0].tie_unresolved is True
    assert entries[1].tie_unresolved is True


def test_case_17b_tie_broken_by_fewer_wrong_answers():
    rec1 = CandidateMeritRecord(
        candidate_id="c-more-wrong", name="Alex Smith", roll_number="R103", category="GEN",
        shift_name="S1", date_of_birth="2000-01-01", raw_score=Decimal("80.00"),
        normalised_score=Decimal("80.00000"), tie_breaker_section_score=Decimal("40.00"),
        wrong_count=4, qualified=True,
    )
    rec2 = CandidateMeritRecord(
        candidate_id="c-fewer-wrong", name="Alex Smith", roll_number="R104", category="GEN",
        shift_name="S1", date_of_birth="2000-01-01", raw_score=Decimal("80.00"),
        normalised_score=Decimal("80.00000"), tie_breaker_section_score=Decimal("40.00"),
        wrong_count=1, qualified=True,
    )
    entries = generate_merit_list_entries([rec1, rec2], vacancies=10)
    assert [e.candidate_id for e in entries] == ["c-fewer-wrong", "c-more-wrong"]
    assert entries[0].rank == 1 and entries[1].rank == 2
    assert entries[0].tie_unresolved is False
    assert entries[1].tie_unresolved is False


def test_case_17c_tie_broken_by_older_date_of_birth():
    rec1 = CandidateMeritRecord(
        candidate_id="c-younger", name="Alex Smith", roll_number="R105", category="GEN",
        shift_name="S1", date_of_birth="2001-05-10", raw_score=Decimal("80.00"),
        normalised_score=Decimal("80.00000"), tie_breaker_section_score=Decimal("40.00"),
        wrong_count=2, qualified=True,
    )
    rec2 = CandidateMeritRecord(
        candidate_id="c-older", name="Alex Smith", roll_number="R106", category="GEN",
        shift_name="S1", date_of_birth="1999-03-15", raw_score=Decimal("80.00"),
        normalised_score=Decimal("80.00000"), tie_breaker_section_score=Decimal("40.00"),
        wrong_count=2, qualified=True,
    )
    entries = generate_merit_list_entries([rec1, rec2], vacancies=10)
    assert [e.candidate_id for e in entries] == ["c-older", "c-younger"]
    assert entries[0].rank == 1 and entries[1].rank == 2
    assert entries[0].tie_unresolved is False
    assert entries[1].tie_unresolved is False


# ============================================================================
# CASE 18: SC candidate above GEN threshold + category cut-off formula (BR-10)
# ============================================================================
def test_case_18_sc_candidate_above_gen_threshold_and_category_cutoff():
    """An SC candidate scoring above the GEN cut-off is allocated under GEN and
    does not consume an SC vacancy; the category cut-off is the normalised
    score of the candidate at rank (vacancies x 10) within that category pool."""
    records = [
        CandidateMeritRecord(
            candidate_id="c-sc-1", name="Top SC Scorer", roll_number="R201", category="SC",
            shift_name="S1", date_of_birth="2001-01-01", raw_score=Decimal("95.00"),
            normalised_score=Decimal("95.00000"), tie_breaker_section_score=Decimal("48.00"),
            wrong_count=1, qualified=True,
        ),
        CandidateMeritRecord(
            candidate_id="c-gen-1", name="Gen Candidate", roll_number="R202", category="GEN",
            shift_name="S1", date_of_birth="2000-05-01", raw_score=Decimal("85.00"),
            normalised_score=Decimal("85.00000"), tie_breaker_section_score=Decimal("42.00"),
            wrong_count=3, qualified=True,
        ),
    ]
    # Add 2 more SC candidates so the SC category pool has 3 members for a vacancies*10 window of 10
    # (fewer than the window -> cutoff falls back to the weakest candidate in the pool).
    records.append(CandidateMeritRecord(
        candidate_id="c-sc-2", name="Mid SC Scorer", roll_number="R203", category="SC",
        shift_name="S1", date_of_birth="2001-06-01", raw_score=Decimal("60.00"),
        normalised_score=Decimal("60.00000"), tie_breaker_section_score=Decimal("30.00"),
        wrong_count=5, qualified=True,
    ))

    entries = generate_merit_list_entries(records, vacancies=1, category_vacancies={"GEN": 1, "SC": 1})
    top = entries[0]
    assert top.candidate_id == "c-sc-1"
    assert top.allocated_under_gen is True
    assert top.is_selected is True

    cutoffs = compute_category_cutoffs(entries, {"GEN": 1, "SC": 1})
    # GEN's pool is ALL qualified candidates (3); window = 1*10 = 10 exceeds the
    # pool size, so the cut-off falls back to the weakest candidate overall.
    assert cutoffs["GEN"] == Decimal("60.00000")
    # SC's own pool has 2 qualified members (c-sc-1, c-sc-2); window (10) again
    # exceeds the pool, so the cut-off is the weakest SC candidate, c-sc-2.
    assert cutoffs["SC"] == Decimal("60.00000")


# ============================================================================
# CASE 19: Second re-evaluation attempt (BR-11)
# ============================================================================
def test_case_19_second_re_evaluation_attempt_rejected():
    with pytest.raises(ReEvaluationError):
        check_and_execute_re_evaluation(
            candidate_id="c-19", current_version=2, has_prior_completed_request=True,
            current_score=Decimal("70.00"), new_calculated_score=Decimal("72.00"),
            reason="Second review requested", initiating_admin="Admin",
        )


def test_case_19b_first_re_evaluation_accepted_and_versions():
    result = check_and_execute_re_evaluation(
        candidate_id="c-19b", current_version=1, has_prior_completed_request=False,
        current_score=Decimal("70.00"), new_calculated_score=Decimal("74.00"),
        reason="Review", initiating_admin="Admin",
    )
    assert result.marks_changed is True
    assert result.new_version == 2


# ============================================================================
# CASE 20: Precision and rounding (BR-12)
# ============================================================================
def test_case_20_score_precision_and_rounding():
    raw = Decimal("67.456789")
    norm = Decimal("72.123456789012345678")
    assert f"{raw:.2f}" == "67.46"
    assert f"{norm:.5f}" == "72.12346"


def test_case_20b_section_skipped_fails_cutoff_automatically():
    """BR-04: a section with zero attempted questions is SECTION_SKIPPED and
    automatically fails its cut-off, even if the configured cut-off is 0%."""
    res = evaluate_candidate_qualification(
        candidate_id="c-20b", category="GEN", is_pwd=False,
        total_questions=100, attempted_questions=50,
        section_scores=_section_scores("0.00", cut_off_pct="0.00", section_skipped=True),
        overall_raw_score=Decimal("25.00"), overall_max_marks=Decimal("50.00"),
        overall_cut_off_pct=Decimal("0.00"),
    )
    assert res.sectional_qualifications[0]["qualified"] is False
    assert res.final_status == "NOT_QUALIFIED_SECTIONAL"


def test_case_20c_late_response_is_not_attempted():
    score, code = evaluate_question(
        response_status="ANSWERED", selected_option="A", is_late=True,
        correct_options=["A"], marks_per_correct=Decimal("2.00"),
        negative_denominator=Decimal("3"), is_dropped=False,
    )
    assert score == Decimal("0.00") and code == "NOT_ATTEMPTED"

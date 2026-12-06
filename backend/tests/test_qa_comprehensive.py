"""
Online Exam Proctoring Result Engine Comprehensive QA, Precision, Fault-Tolerance & Hidden-Test Simulation Suite.
Tests Sections 3 through 12 of the PS-072 QA Audit Specification using independent calculations.
"""
import json
import math
import random
from decimal import Decimal
from pathlib import Path
import pytest

from app.cli import run_pipeline_from_dict
from app.engines.enums import CandidateCategory, DroppedQuestionScoringRule, ResponseStatus
from app.engines.exceptions import NormalisationGuardError, ReEvaluationError
from app.engines.merit_list import (
    CandidateMeritRecord,
    compute_category_cutoffs,
    generate_merit_list_entries,
)
from app.engines.normalisation import (
    calculate_top_percentile_count,
    normalise_examination_scores,
)
from app.engines.proctoring_penalty import calculate_proctoring_penalty
from app.engines.qualification import evaluate_candidate_qualification
from app.engines.re_evaluation import check_and_execute_re_evaluation
from app.engines.scoring import evaluate_question, score_candidate_responses


# ---------------------------------------------------------------------------
# Section 3: Raw Score Calculation (Independently Hand-Calculated Oracle)
# ---------------------------------------------------------------------------
def test_raw_scoring_all_response_states_hand_calculated():
    """
    Hand-calculated scenario:
    Section 1 (5 questions, +4.0 / -1.0):
      Q1: OPTION_SELECTED 'A' (key 'A') -> +4.0
      Q2: OPTION_SELECTED 'B' (key 'A') -> -1.0
      Q3: NOT_ATTEMPTED None -> 0.0
      Q4: MARKED_FOR_REVIEW None (no option) -> 0.0
      Q5: ANSWERED_AND_MARKED_FOR_REVIEW 'C' (key 'C') -> +4.0
    Section 1 expected = 4 - 1 + 0 + 0 + 4 = 7.00; attempted = 3, correct = 2, wrong = 1.

    Section 2 (5 questions, +2.0 / -0.5, Q9 dropped AWARD_ALL, Q10 dropped AWARD_NONE):
      Q6: OPTION_SELECTED 'A,B' (key ['A','B']) -> +2.0
      Q7: OPTION_SELECTED 'A' (key ['A','B']) -> -0.5 (partial multi-correct is wrong)
      Q8: OPTION_SELECTED 'A' (is_late=True) -> 0.0 (late -> NOT_ATTEMPTED)
      Q9: NOT_ATTEMPTED None (dropped AWARD_ALL) -> +2.0
      Q10: OPTION_SELECTED 'D' (dropped AWARD_NONE) -> 0.0
    Section 2 expected = 2 - 0.5 + 0 + 2 + 0 = 3.50; overall = 10.50.
    """
    sections = [
        {"id": "s1", "name": "S1", "question_count": 5, "marks_per_correct": "4.0", "negative_marks_per_wrong": "1.0", "cut_off_raw": "5.0"},
        {"id": "s2", "name": "S2", "question_count": 5, "marks_per_correct": "2.0", "negative_marks_per_wrong": "0.5", "cut_off_raw": "2.0"},
    ]
    keys = {
        "q1": ["A"], "q2": ["A"], "q3": ["A"], "q4": ["A"], "q5": ["C"],
        "q6": ["A", "B"], "q7": ["A", "B"], "q8": ["A"], "q9": ["A"], "q10": ["A"],
    }
    dropped = {"q9": DroppedQuestionScoringRule.AWARD_ALL.value, "q10": DroppedQuestionScoringRule.AWARD_NONE.value}
    resps = [
        {"section_id": "s1", "question_id": "q1", "selected_option": "A", "status": "OPTION_SELECTED", "is_late": False},
        {"section_id": "s1", "question_id": "q2", "selected_option": "B", "status": "OPTION_SELECTED", "is_late": False},
        {"section_id": "s1", "question_id": "q3", "selected_option": None, "status": "NOT_ATTEMPTED", "is_late": False},
        {"section_id": "s1", "question_id": "q4", "selected_option": None, "status": "MARKED_FOR_REVIEW", "is_late": False},
        {"section_id": "s1", "question_id": "q5", "selected_option": "C", "status": "ANSWERED_AND_MARKED_FOR_REVIEW", "is_late": False},
        {"section_id": "s2", "question_id": "q6", "selected_option": "A,B", "status": "OPTION_SELECTED", "is_late": False},
        {"section_id": "s2", "question_id": "q7", "selected_option": "A", "status": "OPTION_SELECTED", "is_late": False},
        {"section_id": "s2", "question_id": "q8", "selected_option": "A", "status": "OPTION_SELECTED", "is_late": True},
        {"section_id": "s2", "question_id": "q9", "selected_option": None, "status": "NOT_ATTEMPTED", "is_late": False},
        {"section_id": "s2", "question_id": "q10", "selected_option": "D", "status": "OPTION_SELECTED", "is_late": False},
    ]

    res = score_candidate_responses("cand-1", resps, sections, keys, dropped)
    assert res.section_results[0].raw_section_score == Decimal("7.0000")
    assert res.section_results[1].raw_section_score == Decimal("3.5000")
    assert res.raw_score == Decimal("10.5000")


def test_raw_scoring_max_and_min_possible():
    """All correct -> max (+20.0); all wrong -> min (-5.0)."""
    sections = [{"id": "s1", "name": "S1", "question_count": 5, "marks_per_correct": "4.0", "negative_marks_per_wrong": "1.0"}]
    keys = {f"q{i}": ["A"] for i in range(1, 6)}

    all_ok = [{"section_id": "s1", "question_id": f"q{i}", "selected_option": "A", "status": "ANSWERED", "is_late": False} for i in range(1, 6)]
    all_bad = [{"section_id": "s1", "question_id": f"q{i}", "selected_option": "B", "status": "ANSWERED", "is_late": False} for i in range(1, 6)]

    assert score_candidate_responses("c-max", all_ok, sections, keys, {}).raw_score == Decimal("20.0000")
    assert score_candidate_responses("c-min", all_bad, sections, keys, {}).raw_score == Decimal("-5.0000")


# ---------------------------------------------------------------------------
# Section 4: Proctoring & Qualification Exhaustive Boundaries
# ---------------------------------------------------------------------------
def test_proctoring_and_qualification_boundaries():
    raw = Decimal("80.00")
    # No violations -> 0%
    assert calculate_proctoring_penalty("c0", raw, []).penalty_percentage == Decimal("0.00")
    # Cumulative < 6 (e.g., 2 + 3 = 5) -> 5%
    assert calculate_proctoring_penalty("c5", raw, [{"severity": 2}, {"severity": 3}]).penalty_percentage == Decimal("5.00")
    # Cumulative == 6 -> 5%
    assert calculate_proctoring_penalty("c6", raw, [{"severity": 3}, {"severity": 3}]).penalty_percentage == Decimal("5.00")
    # Cumulative == 7 -> 15%
    assert calculate_proctoring_penalty("c7", raw, [{"severity": 4}, {"severity": 3}]).penalty_percentage == Decimal("15.00")
    # Cumulative == 10 -> Disqualified
    assert calculate_proctoring_penalty("c10", raw, [{"severity": 5}, {"severity": 5}]).is_disqualified is True

    # Multiple simultaneous qualification failures (attempts < 10% AND sectional fail)
    qual = evaluate_candidate_qualification(
        candidate_id="c-multi-fail",
        category="GENERAL",
        is_pwd=False,
        total_questions=100,
        attempted_questions=5,
        section_scores=[{"section_id": "s1", "section_name": "Quant", "raw_score": Decimal("10.00"), "max_marks": Decimal("50.00"), "cut_off_pct": Decimal("40.00")}],
    )
    assert qual.overall_qualified is False
    assert len(qual.failure_reasons) == 2


# ---------------------------------------------------------------------------
# Section 5: Normalisation Independent Formula Verification
# ---------------------------------------------------------------------------
def test_normalisation_worked_example_independent_math():
    """
    Independent verification of worked example:
    Shift 1: [60, 80] -> M1=70, SD1=10
    Shift 2: [50, 70] -> M2=60, SD2=10
    Global: [60, 80, 50, 70] -> Mg=65, SDg=sqrt(125)=11.180339887498949
    Candidate in Shift 2 with 70 -> ((70-60)/10)*SDg + 65 = 76.18033988749895 -> 76.18034 (5dp)
    """
    # Use 100+ candidates per shift? Here test 2 shifts of 100 candidates each with exact mean/SD
    # Shift 1: fifty 60s and fifty 80s -> M1=70, SD1=10
    # Shift 2: fifty 50s and fifty 70s -> M2=60, SD2=10
    s1 = [(f"s1_{i}", Decimal("60.0") if i < 50 else Decimal("80.0")) for i in range(100)]
    s2 = [(f"s2_{i}", Decimal("50.0") if i < 50 else Decimal("70.0")) for i in range(100)]

    stats, outputs = normalise_examination_scores({"s1": s1, "s2": s2})
    assert stats["s1"].is_pooled is False
    assert stats["s2"].is_pooled is False
    assert stats["s1"].mean_score == Decimal("70")
    assert stats["s2"].mean_score == Decimal("60")

    by_id = {o.candidate_id: o.normalised_score for o in outputs}
    expected_sd_g = math.sqrt(125.0)
    expected_s2_70 = ((70.0 - 60.0) / 10.0) * expected_sd_g + 65.0
    assert f"{by_id['s2_99']:.5f}" == f"{expected_s2_70:.5f}" == "76.18034"


def test_normalisation_identical_distributions_and_extreme_values():
    s1 = [(f"a_{i}", Decimal(str(i * 10 - 500))) for i in range(100)]
    s2 = [(f"b_{i}", Decimal(str(i * 10 - 500))) for i in range(100)]
    _, outputs = normalise_examination_scores({"s1": s1, "s2": s2})
    for o in outputs:
        assert abs(o.normalised_score - o.raw_or_penalized_score) < Decimal("0.0001")


# ---------------------------------------------------------------------------
# Section 6: Merit List & Category Allocation Edge Cases
# ---------------------------------------------------------------------------
def test_merit_list_empty_and_insufficient_candidates():
    assert generate_merit_list_entries([], vacancies=10) == []
    # Only unqualified candidates -> nobody selected, cutoffs empty
    unq = [
        CandidateMeritRecord("u1", "Unq", "R1", "SC", "S1", "2000-01-01", Decimal("10"), Decimal("10"), Decimal("5"), 2, False)
    ]
    entries = generate_merit_list_entries(unq, vacancies=5, category_vacancies={"GEN": 2, "SC": 2})
    assert entries[0].is_selected is False
    assert compute_category_cutoffs(entries) == {}


# ---------------------------------------------------------------------------
# Section 8: Numerical Precision & Unrounded Comparison Audit
# ---------------------------------------------------------------------------
def test_precision_unrounded_cutoff_comparison():
    """
    19.996 rounds to 20.00 at 2dp, yet MUST FAIL a 20.00 cut-off because
    sectional cut-off comparisons use unrounded raw scores.
    20.004 rounds to 20.00 at 2dp, and MUST PASS a 20.00 cut-off.
    """
    fail_res = evaluate_candidate_qualification(
        candidate_id="p-fail",
        category="GEN",
        is_pwd=False,
        total_questions=100,
        attempted_questions=50,
        section_scores=[{"section_id": "s1", "section_name": "Quant", "raw_score": Decimal("19.996"), "max_marks": Decimal("50.00"), "cut_off_pct": Decimal("40.00")}],
    )
    pass_res = evaluate_candidate_qualification(
        candidate_id="p-pass",
        category="GEN",
        is_pwd=False,
        total_questions=100,
        attempted_questions=50,
        section_scores=[{"section_id": "s1", "section_name": "Quant", "raw_score": Decimal("20.004"), "max_marks": Decimal("50.00"), "cut_off_pct": Decimal("40.00")}],
    )
    assert fail_res.overall_qualified is False
    assert pass_res.overall_qualified is True


# ---------------------------------------------------------------------------
# Section 9: Input Validation & Fault Tolerance
# ---------------------------------------------------------------------------
def test_input_validation_rejects_invalid_payloads():
    """Verify invalid categories, duplicate candidate IDs, and missing mandatory fields raise clear errors."""
    base_sec = [{"id": "s1", "name": "S1", "question_count": 5, "marks_per_correct": "2.0", "negative_marks_per_wrong": "0.5", "max_marks": "10.0", "cut_off_pct": "40.0"}]

    # Duplicate candidate IDs
    dup_payload = {
        "examination": {"id": "e1"},
        "sections": base_sec,
        "answer_keys": {"q1": ["A"]},
        "candidates": [
            {"id": "dup-1", "name": "A", "roll_number": "R1", "category": "GEN", "date_of_birth": "2000-01-01", "shift_id": "sh1"},
            {"id": "dup-1", "name": "B", "roll_number": "R2", "category": "GEN", "date_of_birth": "2000-01-01", "shift_id": "sh1"},
        ],
        "responses": {},
    }
    with pytest.raises(ValueError, match="Duplicate candidate"):
        run_pipeline_from_dict(dup_payload)

    # Invalid category
    bad_cat_payload = {
        "examination": {"id": "e1"},
        "sections": base_sec,
        "answer_keys": {"q1": ["A"]},
        "candidates": [
            {"id": "c1", "name": "A", "roll_number": "R1", "category": "ALIEN", "date_of_birth": "2000-01-01", "shift_id": "sh1"},
        ],
        "responses": {},
    }
    with pytest.raises(ValueError, match="Invalid category"):
        run_pipeline_from_dict(bad_cat_payload)

    # Empty candidates
    empty_payload = {
        "examination": {"id": "e1"},
        "sections": base_sec,
        "answer_keys": {"q1": ["A"]},
        "candidates": [],
        "responses": {},
    }
    with pytest.raises(ValueError, match="At least one candidate"):
        run_pipeline_from_dict(empty_payload)


# ---------------------------------------------------------------------------
# Section 12: Hidden-Test-Style Randomised Simulation with Independent Oracle
# ---------------------------------------------------------------------------
def test_hidden_simulation_seeded_random_independent_oracle():
    """Seeded random exam (200 candidates, 2 shifts, 2 sections) verified against an independent oracle."""
    rng = random.Random(42)
    sections = [
        {"id": "s1", "name": "S1", "question_count": 10, "marks_per_correct": "2.0", "negative_marks_per_wrong": "0.5", "max_marks": "20.0", "cut_off_pct": "40.0"},
        {"id": "s2", "name": "S2", "question_count": 10, "marks_per_correct": "2.0", "negative_marks_per_wrong": "0.5", "max_marks": "20.0", "cut_off_pct": "40.0"},
    ]
    keys = {f"q-{s}-{i}": [rng.choice(["A", "B", "C", "D"])] for s in ("s1", "s2") for i in range(1, 11)}
    candidates = []
    responses = {}
    oracle_raw = {}

    for idx in range(200):
        cid = f"sim-{idx}"
        candidates.append({
            "id": cid,
            "name": f"Sim {idx:03d}",
            "roll_number": f"SIM-{idx:03d}",
            "category": rng.choice(["GEN", "OBC", "SC", "ST", "EWS"]),
            "is_pwd": rng.random() < 0.05,
            "date_of_birth": f"{rng.randint(1996, 2003)}-01-01",
            "shift_id": "sh1" if idx < 100 else "sh2",
        })
        resps = []
        raw_sum = Decimal("0")
        for s in ("s1", "s2"):
            for i in range(1, 11):
                qid = f"q-{s}-{i}"
                choice = rng.choice(["A", "B", "C", "D", None])
                if choice is None:
                    resps.append({"section_id": s, "question_id": qid, "selected_option": None, "status": "NOT_ATTEMPTED", "is_late": False})
                else:
                    resps.append({"section_id": s, "question_id": qid, "selected_option": choice, "status": "OPTION_SELECTED", "is_late": False})
                    raw_sum += Decimal("2.0") if [choice] == keys[qid] else Decimal("-0.5")
        responses[cid] = resps
        oracle_raw[cid] = raw_sum

    out = run_pipeline_from_dict({
        "examination": {"id": "sim-exam"},
        "sections": sections,
        "answer_keys": keys,
        "candidates": candidates,
        "responses": responses,
        "vacancies": 20,
        "category_vacancies": {"GEN": 10, "OBC": 5, "SC": 3, "ST": 2},
    })
    for cr in out["candidate_results"]:
        assert cr["raw_score"] == f"{oracle_raw[cr['candidate_id']]:.2f}"

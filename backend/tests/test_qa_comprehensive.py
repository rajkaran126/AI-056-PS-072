"""
Online Exam Proctoring Result Engine — Comprehensive QA, Precision, Fault-Tolerance
& Hidden-Test Simulation Suite, verified against the official PS-072 brief using
independent (hand- or script-computed) oracle calculations.
"""
import math
import random
from decimal import Decimal
import pytest

from app.cli import run_pipeline_from_dict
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
from app.engines.scoring import score_candidate_responses


# ---------------------------------------------------------------------------
# Raw Score Calculation (Independently Hand-Calculated Oracle)
# ---------------------------------------------------------------------------
def test_raw_scoring_all_response_states_hand_calculated():
    """
    Section 1 (5 questions, marks_per_correct=3, default 1/3 negative -> -1.00):
      Q1 ANSWERED 'A' (key 'A') -> +3
      Q2 ANSWERED 'B' (key 'A') -> -1
      Q3 NOT_ATTEMPTED -> 0
      Q4 MARKED_FOR_REVIEW, no option -> 0
      Q5 ANSWERED_AND_MARKED_FOR_REVIEW 'C' (key 'C') -> +3
    Section 1 = 3 - 1 + 0 + 0 + 3 = 5.00; attempted=3, correct=2, wrong=1.

    Section 2 (5 questions, marks_per_correct=2, negative_marking_quarter -> -0.50;
    Q9 dropped & not attempted, Q10 dropped & attempted):
      Q6 ANSWERED 'A,B' (multi-correct key ['A','B']) exact match -> +2
      Q7 ANSWERED 'A' (multi-correct key ['A','B']) partial -> 0 (BR-01: no penalty)
      Q8 ANSWERED 'A', is_late=True -> 0 (BR-04: late -> NOT_ATTEMPTED)
      Q9 NOT_ATTEMPTED, dropped -> 0 (BR-02: not attempted -> 0)
      Q10 ANSWERED 'D', dropped -> +2 (BR-02: attempted -> full marks)
    Section 2 = 2 + 0 + 0 + 0 + 2 = 4.00; overall = 9.00.
    """
    sections = [
        {"id": "s1", "name": "S1", "question_count": 5, "marks_per_correct": "3"},
        {"id": "s2", "name": "S2", "question_count": 5, "marks_per_correct": "2", "negative_marking_quarter": True},
    ]
    keys = {
        "q1": ["A"], "q2": ["A"], "q3": ["A"], "q4": ["A"], "q5": ["C"],
        "q6": ["A", "B"], "q7": ["A", "B"], "q8": ["A"], "q9": ["A"], "q10": ["A"],
    }
    dropped = {"q9", "q10"}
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
    assert res.section_results[0].raw_section_score == Decimal("5.00")
    assert res.section_results[1].raw_section_score == Decimal("4.00")
    assert res.raw_score == Decimal("9.00")
    assert res.section_results[0].attempted == 3
    assert res.section_results[1].attempted == 3


def test_raw_scoring_max_and_min_possible():
    """All correct -> max; all wrong -> min (marks_per_correct=3, default 1/3 negative = -1)."""
    sections = [{"id": "s1", "name": "S1", "question_count": 5, "marks_per_correct": "3"}]
    keys = {f"q{i}": ["A"] for i in range(1, 6)}

    all_ok = [{"section_id": "s1", "question_id": f"q{i}", "selected_option": "A", "status": "ANSWERED", "is_late": False} for i in range(1, 6)]
    all_bad = [{"section_id": "s1", "question_id": f"q{i}", "selected_option": "B", "status": "ANSWERED", "is_late": False} for i in range(1, 6)]

    assert score_candidate_responses("c-max", all_ok, sections, keys, set()).raw_score == Decimal("15.00")
    assert score_candidate_responses("c-min", all_bad, sections, keys, set()).raw_score == Decimal("-5.00")


# ---------------------------------------------------------------------------
# Proctoring & Qualification Exhaustive Boundaries
# ---------------------------------------------------------------------------
def test_proctoring_and_qualification_boundaries():
    raw = Decimal("80.00")
    assert calculate_proctoring_penalty("c0", raw, []).penalty_percentage == Decimal("0.00")
    assert calculate_proctoring_penalty("c5", raw, [{"severity": 2}, {"severity": 3}]).penalty_percentage == Decimal("5.00")
    assert calculate_proctoring_penalty("c6", raw, [{"severity": 3}, {"severity": 3}]).penalty_percentage == Decimal("5.00")
    assert calculate_proctoring_penalty("c7", raw, [{"severity": 4}, {"severity": 3}]).penalty_percentage == Decimal("15.00")
    assert calculate_proctoring_penalty("c10", raw, [{"severity": 5}, {"severity": 5}]).is_disqualified is True

    # Multiple simultaneous failures: min-attempt + sectional + overall cut-off.
    qual = evaluate_candidate_qualification(
        candidate_id="c-multi-fail", category="GENERAL", is_pwd=False,
        total_questions=100, attempted_questions=5,
        section_scores=[{"section_id": "s1", "section_name": "Quant", "raw_score": Decimal("10.00"),
                          "max_marks": Decimal("50.00"), "cut_off_pct": Decimal("40.00")}],
        overall_raw_score=Decimal("10.00"), overall_max_marks=Decimal("50.00"),
        overall_cut_off_pct=Decimal("40.00"),
    )
    assert qual.overall_qualified is False
    assert qual.final_status == "NOT_QUALIFIED_MIN_ATTEMPT"  # highest-priority failure
    assert len(qual.failure_reasons) == 3


# ---------------------------------------------------------------------------
# Normalisation Independent Formula Verification (official ratio formula)
# ---------------------------------------------------------------------------
def test_normalisation_worked_example_independent_math():
    """
    Shift 1: 90 candidates at 55.00, 10 at 95.00 (top 0.1% of 100 -> 1 candidate).
    Shift 2: 100 candidates all at 65.00 (flat -> NO_NORMALISATION for shift 2 alone,
    but shift 2 only feeds the GLOBAL mean/top-mean here, not its own guard check
    for shift 1's candidates).
    Verifies shift 1's normalised score for its top scorer against an independently
    computed GA/GT/SA/ST.
    """
    s1 = [(f"s1_{i}", Decimal("55.00") if i < 90 else Decimal("95.00")) for i in range(100)]
    s2 = [(f"s2_{i}", Decimal("65.00")) for i in range(100)]
    shift_order = [("s1", "2025-02-01", 1), ("s2", "2025-02-02", 1)]  # different days -> no pooling

    stats, outputs = normalise_examination_scores({"s1": s1, "s2": s2}, shift_order)
    assert stats["s1"].is_pooled is False
    assert stats["s1"].group_mean == Decimal("59.00")   # (90*55 + 10*95)/100
    assert stats["s1"].group_top_mean == Decimal("95.00")

    all_scores = [sc for _, sc in s1] + [sc for _, sc in s2]
    ga = sum(all_scores) / Decimal(len(all_scores))
    n_top = calculate_top_percentile_count(len(all_scores))
    gt = sum(sorted(all_scores, reverse=True)[:n_top]) / Decimal(n_top)

    sa, st = stats["s1"].group_mean, stats["s1"].group_top_mean
    expected = ((gt - ga) / (st - sa)) * (Decimal("95.00") - sa) + ga
    actual = next(o.normalised_score for o in outputs if o.candidate_id == "s1_99")
    assert actual == expected


def test_normalisation_identical_distributions_normalise_to_themselves():
    """Two shifts with an identical score distribution normalise every candidate
    to (approximately) their own raw score, since GA==SA and GT==ST in that case."""
    s1 = [(f"a_{i}", Decimal(str(i * 10 + 10))) for i in range(100)]
    s2 = [(f"b_{i}", Decimal(str(i * 10 + 10))) for i in range(100)]
    shift_order = [("s1", "2025-02-01", 1), ("s2", "2025-02-02", 1)]
    _, outputs = normalise_examination_scores({"s1": s1, "s2": s2}, shift_order)
    for o in outputs:
        assert abs(o.normalised_score - o.raw_or_penalized_score) < Decimal("0.0001")


# ---------------------------------------------------------------------------
# Merit List & Category Allocation Edge Cases
# ---------------------------------------------------------------------------
def test_merit_list_empty_and_insufficient_candidates():
    assert generate_merit_list_entries([], vacancies=10) == []
    unq = [
        CandidateMeritRecord("u1", "Unq", "R1", "SC", "S1", "2000-01-01",
                              Decimal("10"), Decimal("10"), Decimal("5"), 2, False)
    ]
    entries = generate_merit_list_entries(unq, vacancies=5, category_vacancies={"GEN": 2, "SC": 2})
    assert entries[0].is_selected is False
    assert compute_category_cutoffs(entries, {"GEN": 2, "SC": 2}) == {}


# ---------------------------------------------------------------------------
# Numerical Precision & Unrounded Comparison Audit
# ---------------------------------------------------------------------------
def test_precision_unrounded_cutoff_comparison():
    """19.996 rounds to 20.00 at 2dp yet MUST FAIL a 20.00 cut-off (unrounded
    comparison); 20.004 rounds to 20.00 too, and MUST PASS."""
    common = dict(
        category="GEN", is_pwd=False, total_questions=100, attempted_questions=50,
        overall_max_marks=Decimal("50.00"), overall_cut_off_pct=Decimal("40.00"),
    )
    fail_res = evaluate_candidate_qualification(
        candidate_id="p-fail",
        section_scores=[{"section_id": "s1", "section_name": "Quant", "raw_score": Decimal("19.996"),
                          "max_marks": Decimal("50.00"), "cut_off_pct": Decimal("40.00")}],
        overall_raw_score=Decimal("19.996"), **common,
    )
    pass_res = evaluate_candidate_qualification(
        candidate_id="p-pass",
        section_scores=[{"section_id": "s1", "section_name": "Quant", "raw_score": Decimal("20.004"),
                          "max_marks": Decimal("50.00"), "cut_off_pct": Decimal("40.00")}],
        overall_raw_score=Decimal("20.004"), **common,
    )
    assert fail_res.overall_qualified is False
    assert pass_res.overall_qualified is True


# ---------------------------------------------------------------------------
# Input Validation & Fault Tolerance
# ---------------------------------------------------------------------------
def test_input_validation_rejects_invalid_payloads():
    base_sec = [{"id": "s1", "name": "S1", "question_count": 5, "marks_per_correct": "2.0", "max_marks": "10.0", "cut_off_pct": "40.0"}]
    base_shifts = [{"id": "sh1", "name": "Morning", "date": "2025-01-10", "slot_order": 1}]

    dup_payload = {
        "examination": {"id": "e1"}, "sections": base_sec, "shifts": base_shifts,
        "answer_keys": {"q1": ["A"]},
        "candidates": [
            {"id": "dup-1", "name": "A", "roll_number": "R1", "category": "GEN", "date_of_birth": "2000-01-01", "shift_id": "sh1"},
            {"id": "dup-1", "name": "B", "roll_number": "R2", "category": "GEN", "date_of_birth": "2000-01-01", "shift_id": "sh1"},
        ],
        "responses": {},
    }
    with pytest.raises(ValueError, match="Duplicate candidate"):
        run_pipeline_from_dict(dup_payload)

    bad_cat_payload = {
        "examination": {"id": "e1"}, "sections": base_sec, "shifts": base_shifts,
        "answer_keys": {"q1": ["A"]},
        "candidates": [
            {"id": "c1", "name": "A", "roll_number": "R1", "category": "ALIEN", "date_of_birth": "2000-01-01", "shift_id": "sh1"},
        ],
        "responses": {},
    }
    with pytest.raises(ValueError, match="Invalid category"):
        run_pipeline_from_dict(bad_cat_payload)

    empty_payload = {
        "examination": {"id": "e1"}, "sections": base_sec, "shifts": base_shifts,
        "answer_keys": {"q1": ["A"]}, "candidates": [], "responses": {},
    }
    with pytest.raises(ValueError, match="At least one candidate"):
        run_pipeline_from_dict(empty_payload)

    no_shift_payload = {
        "examination": {"id": "e1"}, "sections": base_sec, "shifts": base_shifts,
        "answer_keys": {"q1": ["A"]},
        "candidates": [
            {"id": "c1", "name": "A", "roll_number": "R1", "category": "GEN", "date_of_birth": "2000-01-01", "shift_id": "unknown-shift"},
        ],
        "responses": {},
    }
    with pytest.raises(ValueError, match="unknown shift_id"):
        run_pipeline_from_dict(no_shift_payload)


# ---------------------------------------------------------------------------
# Hidden-Test-Style Randomised Simulation with Independent Oracle
# ---------------------------------------------------------------------------
def test_hidden_simulation_seeded_random_independent_oracle():
    """Seeded random exam (200 candidates, 2 shifts, 2 sections, single-correct
    questions only) verified against an independent raw-score oracle using the
    official BR-01 marking rule (marks_per_correct=3, default 1/3 negative)."""
    rng = random.Random(42)
    sections = [
        {"id": "s1", "name": "S1", "question_count": 10, "marks_per_correct": "3", "max_marks": "30.0", "cut_off_pct": "40.0"},
        {"id": "s2", "name": "S2", "question_count": 10, "marks_per_correct": "3", "max_marks": "30.0", "cut_off_pct": "40.0"},
    ]
    shifts = [
        {"id": "sh1", "name": "Shift 1", "date": "2025-03-01", "slot_order": 1},
        {"id": "sh2", "name": "Shift 2", "date": "2025-03-01", "slot_order": 2},
    ]
    keys = {f"q-{s}-{i}": [rng.choice(["A", "B", "C", "D"])] for s in ("s1", "s2") for i in range(1, 11)}
    candidates = []
    responses = {}
    oracle_raw = {}

    for idx in range(200):
        cid = f"sim-{idx}"
        candidates.append({
            "id": cid, "name": f"Sim {idx:03d}", "roll_number": f"SIM-{idx:03d}",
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
                    raw_sum += Decimal("3") if [choice] == keys[qid] else Decimal("-1")
        responses[cid] = resps
        oracle_raw[cid] = raw_sum

    out = run_pipeline_from_dict({
        "examination": {"id": "sim-exam"},
        "sections": sections,
        "shifts": shifts,
        "answer_keys": keys,
        "candidates": candidates,
        "responses": responses,
        "vacancies": 20,
        "category_vacancies": {"GEN": 10, "OBC": 5, "SC": 3, "ST": 2},
    })
    for cr in out["candidate_results"]:
        assert cr["raw_score"] == f"{oracle_raw[cr['candidate_id']]:.2f}"

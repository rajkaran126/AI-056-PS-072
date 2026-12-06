"""
Online Exam Proctoring Result Engine - CLI Determinism & Full-Scale Dataset
Validation (PS-072).

The official brief is command-file driven with no official sample dataset or
expected-output file ever supplied to the team. These tests therefore build a
synthetic dataset at the exact scale described in the brief's Section 8
Performance Benchmark (4 sections, 100 questions, 6 shifts, 3,000 candidates,
400 proctoring flags, 15 answer-key challenges) and inject it through the real
`app.cli.run_pipeline_from_dict` pipeline, cross-checking the output against
independently hand-computed expectations for a handful of representative
candidates. Edge-case coverage for every BR-01..BR-12 rule lives in
`test_boundary_cases.py` and `test_qa_comprehensive.py`; this file does not
duplicate it.
"""
import time
from decimal import Decimal

from app.cli import run_pipeline_from_dict


def test_cli_determinism_repeated_execution():
    """Repeated CLI pipeline execution with identical inputs produces identical outputs."""
    sections = [
        {"id": "s1", "name": "Sec 1", "question_count": 10, "marks_per_correct": "2.0", "max_marks": "20.0", "cut_off_pct": "40.0"},
    ]
    payload = {
        "examination": {"id": "cli-1"},
        "sections": sections,
        "shifts": [{"id": "sh1", "name": "Shift 1", "date": "2024-11-01", "slot_order": 1}],
        "answer_keys": {f"q{i}": ["A"] for i in range(1, 11)},
        "candidates": [
            {"id": "c1", "name": "Alice", "roll_number": "R1", "category": "GEN", "is_pwd": False, "date_of_birth": "2000-01-01", "shift_id": "sh1"},
            {"id": "c2", "name": "Bob", "roll_number": "R2", "category": "SC", "is_pwd": False, "date_of_birth": "2001-01-01", "shift_id": "sh1"},
        ],
        "responses": {
            "c1": [{"section_id": "s1", "question_id": f"q{i}", "selected_option": "A", "status": "OPTION_SELECTED", "is_late": False} for i in range(1, 9)],
            "c2": [{"section_id": "s1", "question_id": f"q{i}", "selected_option": "A" if i <= 5 else "B", "status": "OPTION_SELECTED", "is_late": False} for i in range(1, 9)],
        },
        "vacancies": 1,
        "category_vacancies": {"GEN": 1, "SC": 1},
    }
    out1 = run_pipeline_from_dict(payload)
    out2 = run_pipeline_from_dict(payload)
    assert out1 == out2


def _build_spec_scale_dataset() -> dict:
    """
    Builds a synthetic dataset matching the brief's Section 8 benchmark scale:
    4 sections x 25 questions (100 total), 6 shifts/papers, 3,000 candidates,
    400 confirmed proctoring flags, 15 answer-key challenges (10 key changes +
    5 drops). No official sample data exists for PS-072, so this dataset is
    generated to validate the rebuilt engine end-to-end at the described scale.
    """
    sections = [
        {
            "id": f"sec-{s}",
            "name": f"Section {s}",
            "question_count": 25,
            "marks_per_correct": "4.0",
            "max_marks": "100.0",
            "cut_off_pct": "35.0",
        }
        for s in range(1, 5)
    ]
    answer_keys = {f"q-{s}-{q}": ["A"] for s in range(1, 5) for q in range(1, 26)}

    # 15 challenges: 10 KEY_CHANGE (section 1) + 5 DROP (section 2)
    challenges = [
        {"challenge_id": f"ch-key-{q}", "question_id": f"q-1-{q}", "decision": "KEY_CHANGE", "new_correct_options": ["B"]}
        for q in range(1, 11)
    ] + [
        {"challenge_id": f"ch-drop-{q}", "question_id": f"q-2-{q}", "decision": "DROP"}
        for q in range(1, 6)
    ]
    assert len(challenges) == 15

    shifts = [
        {"id": f"shift-{i}", "name": f"Shift {i}", "date": "2024-11-0" + str(1 + (i - 1) // 3), "slot_order": i}
        for i in range(1, 7)
    ]

    candidates = []
    responses = {}
    proctoring_events = {}
    categories = ["GEN", "OBC", "SC", "ST", "EWS"]

    for idx in range(3000):
        c_id = f"bench-{idx}"
        shift_idx = (idx % 6) + 1
        # Contiguous category blocks (600 each) so the correct_limit cycle below
        # (period 14) is distributed identically across every category - the
        # only remaining difference between categories is their cutoff relaxation.
        candidates.append(
            {
                "id": c_id,
                "name": f"Candidate {idx:04d}",
                "roll_number": f"ROLL-{idx:05d}",
                "category": categories[idx // 600],
                "is_pwd": (idx % 50 == 0),
                "date_of_birth": f"{1995 + (idx % 10)}-0{(idx % 9) + 1}-15",
                "shift_id": f"shift-{shift_idx}",
            }
        )
        # Varying accuracy (10-23 correct per section out of 25) so every shift has variance.
        correct_limit = 10 + (idx % 14)
        c_resps = []
        for s in range(1, 5):
            for q in range(1, 21):  # 20 of 25 questions attempted per section
                c_resps.append(
                    {
                        "section_id": f"sec-{s}",
                        "question_id": f"q-{s}-{q}",
                        "selected_option": "A" if q <= correct_limit else "C",
                        "status": "OPTION_SELECTED",
                        "is_late": False,
                    }
                )
        responses[c_id] = c_resps
        if idx < 400:
            proctoring_events[c_id] = [
                {"severity": 4 + (idx % 5), "confirmed": True, "is_malpractice": False}
            ]

    return {
        "examination": {"id": "bench-exam"},
        "sections": sections,
        "shifts": shifts,
        "answer_keys": answer_keys,
        "challenges": challenges,
        "candidates": candidates,
        "responses": responses,
        "proctoring_events": proctoring_events,
        "vacancies": 300,
        "category_vacancies": {"GEN": 150, "OBC": 80, "SC": 45, "ST": 25},
    }


def test_spec_scale_dataset_injection_and_cross_check():
    """
    Injects the full spec-scale synthetic dataset through the real pipeline and
    cross-checks structural invariants and a hand-computed sample candidate.
    """
    payload = _build_spec_scale_dataset()

    t0 = time.perf_counter()
    result = run_pipeline_from_dict(payload)
    elapsed = time.perf_counter() - t0

    assert len(result["candidate_results"]) == 3000
    assert len(result["shift_statistics"]) == 6
    assert len(result["merit_list"]) == 3000
    assert len(result["challenge_audit"]) == 15
    assert elapsed < 10.0, f"Pipeline took too long for 3,000 candidates: {elapsed:.2f}s"

    # All 10 KEY_CHANGE and 5 DROP challenges must be reflected in the audit log.
    key_changes = [a for a in result["challenge_audit"] if a["decision"] == "KEY_CHANGE"]
    drops = [a for a in result["challenge_audit"] if a["decision"] == "DROP"]
    assert len(key_changes) == 10
    assert len(drops) == 5

    # Hand-computed cross-check for bench-0: idx=0 -> correct_limit = 10 + (0 % 14) = 10.
    # Section 1 key was changed to "B" by the challenge, so bench-0's responses
    # (all "A" for q<=10, "C" above) score 0 correct in section 1 (since the
    # key is now "B", not "A") and some correct in sections 2-4.
    # Section 2 has q-2-1..5 dropped: bench-0 attempted them (selected_option="A"
    # since q<=correct_limit=10), so DROPPED_FULL applies -> full marks on all 5.
    bench0 = next(c for c in result["candidate_results"] if c["candidate_id"] == "bench-0")
    sec1 = next(sr for sr in bench0["section_results"] if sr["section_id"] == "sec-1")
    sec2 = next(sr for sr in bench0["section_results"] if sr["section_id"] == "sec-2")
    # Section 1: key changed to "B" for q1-10 by challenge; bench-0 answers "A" for q<=10
    # and "C" for q11-20 -> 0 correct, 20 wrong (attempted), 5 unrecorded (q21-25).
    expected_sec1 = -(Decimal("20") * Decimal("4.0") / Decimal("3"))
    assert sec1["raw_score"] == f"{expected_sec1:.2f}"
    # Section 2: q1-5 dropped (bench-0 attempted -> full marks) + q6-10 correct ("A")
    # + q11-20 wrong ("C" vs key "A").
    expected_sec2 = (Decimal("5") * Decimal("4.0")) + (Decimal("5") * Decimal("4.0")) - (Decimal("10") * Decimal("4.0") / Decimal("3"))
    assert sec2["raw_score"] == f"{expected_sec2:.2f}"

    # Proctoring: bench-0 has one confirmed event with severity 4+ (0%5)=4 -> 5% deduction tier.
    assert Decimal(bench0["proctoring_penalty_marks"]) > Decimal("0")

    # Category cut-offs and merit list must be present for every configured category.
    for cat in ("GEN", "OBC", "SC", "ST"):
        assert cat in result["category_cutoffs"]
        assert cat in result["category_merit_lists"]

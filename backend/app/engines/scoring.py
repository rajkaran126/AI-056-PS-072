"""Deterministic Scoring Engine (BR-01, BR-02, BR-04, BR-12).

Implements the PS-072 scoring rules exactly as specified:

- BR-01: correct = the question's configured marks (1 or 2); wrong = deducts a
  fraction of that question's marks (1/3 by default, 1/4 in sections flagged
  ``negative_marking_quarter``); NOT_ATTEMPTED = 0; a MARKED_FOR_REVIEW
  response with an option chosen is scored as attempted; a multi-correct-option
  question (more than one correct option in the key) earns full marks only for
  an exact set match and 0 otherwise, with **no negative marking**.
- BR-02: a dropped question is removed from the paper; every candidate
  receives full marks for it **only if they attempted it** (any option
  chosen), else 0; the section maximum is unchanged. A key change simply
  substitutes the corrected answer key before scoring (handled by the caller
  supplying the post-challenge ``answer_keys`` mapping).
- BR-04: a response recorded after the section's time window closed
  (``is_late``) is treated as NOT_ATTEMPTED. A section with zero attempted
  questions is flagged SECTION_SKIPPED.
"""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional
from app.engines.enums import ResponseStatus
from app.engines.exceptions import ScoringError

DEFAULT_NEGATIVE_DENOMINATOR = Decimal("3")   # 1/3 negative marking by default
QUARTER_NEGATIVE_DENOMINATOR = Decimal("4")   # 1/4 in sections flagged as such


@dataclass
class SectionScoreResult:
    section_id: str
    section_name: str
    total_questions: int
    attempted: int
    correct_count: int
    wrong_count: int
    not_attempted_count: int
    raw_section_score: Decimal
    section_skipped: bool = False


@dataclass
class CandidateRawScoreResult:
    candidate_id: str
    total_questions: int
    attempted_questions: int
    correct_answers: int
    incorrect_answers: int
    total_positive_marks: Decimal
    total_negative_marks: Decimal
    raw_score: Decimal
    section_results: list[SectionScoreResult] = field(default_factory=list)


def evaluate_question(
    response_status: str,
    selected_option: Optional[str],
    is_late: bool,
    correct_options: list[str],
    marks_per_correct: Decimal,
    negative_denominator: Decimal,
    is_dropped: bool,
) -> tuple[Decimal, str]:
    """
    Evaluates a single question response according to PS-072 rules.
    Returns: (marks_awarded, evaluation_code)
    evaluation_code in {'CORRECT', 'WRONG', 'WRONG_NO_PENALTY', 'NOT_ATTEMPTED', 'DROPPED_FULL', 'DROPPED_ZERO'}
    """
    # BR-04: a response recorded after the section's time window closed is NOT_ATTEMPTED.
    if is_late:
        return Decimal("0.00"), "NOT_ATTEMPTED"

    has_option = bool(selected_option) and str(selected_option).strip() != ""

    # Not attempted: no option chosen (covers NOT_ATTEMPTED status, and a
    # MARKED_FOR_REVIEW response left without a selected option).
    if response_status == ResponseStatus.NOT_ATTEMPTED.value or not has_option:
        if is_dropped:
            return Decimal("0.00"), "DROPPED_ZERO"
        return Decimal("0.00"), "NOT_ATTEMPTED"

    # BR-02: dropped question — full marks if attempted (any option chosen),
    # regardless of whether the chosen option matches the (removed) key.
    if is_dropped:
        return marks_per_correct, "DROPPED_FULL"

    chosen_set = {opt.strip().upper() for opt in selected_option.split(",") if opt.strip()}
    correct_set = {opt.strip().upper() for opt in correct_options if opt.strip()}
    is_multi_correct = len(correct_set) > 1

    if chosen_set == correct_set:
        return marks_per_correct, "CORRECT"

    # BR-01: a multi-correct-option question earns 0 (no negative) on a
    # non-exact match; single-correct questions take the fractional penalty.
    if is_multi_correct:
        return Decimal("0.00"), "WRONG_NO_PENALTY"

    negative_marks = marks_per_correct / negative_denominator
    return -negative_marks, "WRONG"


def score_candidate_responses(
    candidate_id: str,
    responses: list[dict],
    sections_config: list[dict],
    answer_keys: dict[str, list[str]],   # question_id -> correct_options (post-challenge key)
    dropped_questions: set,              # set of question_ids removed after challenge
) -> CandidateRawScoreResult:
    """
    Computes deterministic section and raw scores for a candidate.
    Uses Decimal throughout to prevent floating point drift (Rule 12).
    """
    responses_by_section: dict[str, list[dict]] = {}
    for r in responses:
        sec_id = str(r["section_id"])
        responses_by_section.setdefault(sec_id, []).append(r)

    total_exam_questions = 0
    total_attempted = 0
    total_correct = 0
    total_wrong = 0
    total_positive = Decimal("0.0000")
    total_negative = Decimal("0.0000")

    section_results: list[SectionScoreResult] = []

    for sec in sections_config:
        sec_id = str(sec["id"])
        sec_name = sec.get("name", f"Section {sec_id}")
        q_count = sec.get("question_count", 0)
        total_exam_questions += q_count

        marks_correct = Decimal(str(sec.get("marks_per_correct", "1")))
        negative_denominator = (
            QUARTER_NEGATIVE_DENOMINATOR
            if sec.get("negative_marking_quarter", False)
            else DEFAULT_NEGATIVE_DENOMINATOR
        )

        sec_responses = responses_by_section.get(sec_id, [])
        sec_correct = 0
        sec_wrong = 0
        sec_not_att = 0
        sec_raw_score = Decimal("0.0000")

        for resp in sec_responses:
            qid = str(resp["question_id"])
            correct_opts = answer_keys.get(qid, [])
            is_dropped = qid in dropped_questions

            score_delta, eval_code = evaluate_question(
                response_status=resp.get("status", ResponseStatus.NOT_ATTEMPTED.value),
                selected_option=resp.get("selected_option"),
                is_late=resp.get("is_late", False),
                correct_options=correct_opts,
                marks_per_correct=marks_correct,
                negative_denominator=negative_denominator,
                is_dropped=is_dropped,
            )

            if eval_code in ("CORRECT", "DROPPED_FULL"):
                sec_correct += 1
                total_positive += score_delta
                sec_raw_score += score_delta
            elif eval_code == "WRONG":
                sec_wrong += 1
                total_negative += abs(score_delta)
                sec_raw_score += score_delta
            elif eval_code == "WRONG_NO_PENALTY":
                sec_wrong += 1
                sec_raw_score += score_delta  # zero, BR-01 multi-correct exception
            else:  # NOT_ATTEMPTED / DROPPED_ZERO
                sec_not_att += 1

        sec_attempted = sec_correct + sec_wrong
        total_attempted += sec_attempted
        total_correct += sec_correct
        total_wrong += sec_wrong

        # Missing questions not present in responses are counted as not attempted
        unrecorded_q = max(0, q_count - len(sec_responses))
        sec_not_att += unrecorded_q

        # BR-04: a section with zero attempted questions is SECTION_SKIPPED
        # and automatically fails its cut-off.
        section_skipped = sec_attempted == 0 and q_count > 0

        section_results.append(SectionScoreResult(
            section_id=sec_id,
            section_name=sec_name,
            total_questions=q_count,
            attempted=sec_attempted,
            correct_count=sec_correct,
            wrong_count=sec_wrong,
            not_attempted_count=sec_not_att,
            raw_section_score=sec_raw_score,
            section_skipped=section_skipped,
        ))

    overall_raw = total_positive - total_negative

    return CandidateRawScoreResult(
        candidate_id=candidate_id,
        total_questions=total_exam_questions,
        attempted_questions=total_attempted,
        correct_answers=total_correct,
        incorrect_answers=total_wrong,
        total_positive_marks=total_positive,
        total_negative_marks=total_negative,
        raw_score=overall_raw,
        section_results=section_results,
    )

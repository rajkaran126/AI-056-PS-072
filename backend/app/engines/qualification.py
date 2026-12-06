"""Qualification Engine (BR-03, BR-04, BR-08).

- BR-03: a candidate must score >= the (category-relaxed) cut-off in every
  section AND >= the (category-relaxed) overall cut-off. Relaxation: OBC/EWS
  +5 percentage points, SC/ST +10pp, PwD an additional +5pp cumulative.
  A candidate failing any section is NOT_QUALIFIED_SECTIONAL even if the
  overall score is high.
- BR-04: a SECTION_SKIPPED section (zero attempted questions) automatically
  fails its cut-off.
- BR-08: a candidate who attempted fewer than 10% of total questions is
  NOT_QUALIFIED_MIN_ATTEMPT regardless of score (exactly 10% passes).

Status priority when more than one failure applies (most severe first):
DISQUALIFIED > NOT_QUALIFIED_MIN_ATTEMPT > NOT_QUALIFIED_SECTIONAL >
NOT_QUALIFIED_OVERALL > QUALIFIED. All applicable reasons are still recorded
in ``failure_reasons`` regardless of which one becomes ``final_status``.
"""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional
from app.engines.enums import QualificationStatus, CandidateCategory


@dataclass
class QualificationDecisionResult:
    candidate_id: str
    attempt_percentage: Decimal
    attempt_requirement_met: bool
    sectional_qualifications: list[dict]
    all_sections_qualified: bool
    overall_qualified: bool
    overall_cutoff_met: bool
    final_status: str
    failure_reasons: list[str] = field(default_factory=list)


def get_category_relaxation_percentage(category: str, is_pwd: bool) -> Decimal:
    """
    Rule 3 – Category relaxation:
    - OBC/EWS: 5 percentage points.
    - SC/ST: 10 percentage points.
    - PwD: additional 5 percentage points.
    """
    cat = category.strip().upper()
    relaxation = Decimal("0.00")

    if cat in [CandidateCategory.OBC.value, CandidateCategory.EWS.value]:
        relaxation += Decimal("5.00")
    elif cat in [CandidateCategory.SC.value, CandidateCategory.ST.value]:
        relaxation += Decimal("10.00")

    if is_pwd:
        relaxation += Decimal("5.00")

    return relaxation


def evaluate_candidate_qualification(
    candidate_id: str,
    category: str,
    is_pwd: bool,
    total_questions: int,
    attempted_questions: int,
    section_scores: list[dict],   # {section_id, section_name, raw_score, max_marks, cut_off_pct, section_skipped}
    overall_raw_score: Decimal,
    overall_max_marks: Decimal,
    overall_cut_off_pct: Decimal,
    is_disqualified: bool = False,
    disqualification_reason: Optional[str] = None,
) -> QualificationDecisionResult:
    """Determines overall qualification according to PS-072 rules (BR-03/04/08)."""
    failure_reasons: list[str] = []

    if is_disqualified:
        failure_reasons.append(disqualification_reason or "Disqualified due to proctoring violation.")
        return QualificationDecisionResult(
            candidate_id=candidate_id,
            attempt_percentage=Decimal("0.00"),
            attempt_requirement_met=False,
            sectional_qualifications=[],
            all_sections_qualified=False,
            overall_qualified=False,
            overall_cutoff_met=False,
            final_status=QualificationStatus.DISQUALIFIED.value,
            failure_reasons=failure_reasons,
        )

    # Rule 8 – Minimum attempts (inclusive boundary at exactly 10.00%).
    if total_questions > 0:
        attempt_pct = (Decimal(attempted_questions) / Decimal(total_questions)) * Decimal("100.00")
    else:
        attempt_pct = Decimal("0.00")
    attempt_met = attempt_pct >= Decimal("10.00")
    if not attempt_met:
        failure_reasons.append(
            f"Failed minimum attempt threshold: attempted {attempted_questions}/{total_questions} "
            f"({attempt_pct:.2f}%), required >= 10.00%"
        )

    # Rule 3 – Sectional cut-offs (with category relaxation).
    relaxation_pp = get_category_relaxation_percentage(category, is_pwd)
    sectional_qualifications = []
    all_sec_qualified = True

    for sec in section_scores:
        sec_id = str(sec["section_id"])
        sec_name = sec.get("section_name", sec_id)
        raw_score = Decimal(str(sec["raw_score"]))
        max_marks = Decimal(str(sec.get("max_marks", "100.00")))
        base_cutoff_pct = Decimal(str(sec.get("cut_off_pct", "40.00")))
        section_skipped = bool(sec.get("section_skipped", False))

        effective_cutoff_pct = max(Decimal("0.00"), base_cutoff_pct - relaxation_pp)
        effective_raw_cutoff = (effective_cutoff_pct / Decimal("100.00")) * max_marks

        # BR-04: a skipped section automatically fails, regardless of cut-off.
        sec_passed = (not section_skipped) and (raw_score >= effective_raw_cutoff)
        sec_reason = None
        if not sec_passed:
            all_sec_qualified = False
            if section_skipped:
                sec_reason = f"Section '{sec_name}' was skipped (zero attempted questions) — automatic sectional failure."
            else:
                sec_reason = (
                    f"Section '{sec_name}' score {raw_score:.2f} is below cut-off "
                    f"{effective_raw_cutoff:.2f} (relaxation applied: {relaxation_pp} pp)"
                )
            failure_reasons.append(sec_reason)

        sectional_qualifications.append({
            "section_id": sec_id,
            "section_name": sec_name,
            "raw_score": raw_score,
            "effective_cut_off": effective_raw_cutoff,
            "effective_cut_off_pct": effective_cutoff_pct,
            "section_skipped": section_skipped,
            "qualified": sec_passed,
            "reason": sec_reason,
        })

    # BR-03: relaxation also applies to the overall cut-off.
    effective_overall_cutoff_pct = max(Decimal("0.00"), overall_cut_off_pct - relaxation_pp)
    effective_overall_cutoff_raw = (effective_overall_cutoff_pct / Decimal("100.00")) * overall_max_marks
    overall_cutoff_met = overall_raw_score >= effective_overall_cutoff_raw
    if not overall_cutoff_met:
        failure_reasons.append(
            f"Overall score {overall_raw_score:.2f} is below the overall cut-off "
            f"{effective_overall_cutoff_raw:.2f} (relaxation applied: {relaxation_pp} pp)"
        )

    overall_qualified = attempt_met and all_sec_qualified and overall_cutoff_met

    if not attempt_met:
        final_status = QualificationStatus.NOT_QUALIFIED_MIN_ATTEMPT.value
    elif not all_sec_qualified:
        final_status = QualificationStatus.NOT_QUALIFIED_SECTIONAL.value
    elif not overall_cutoff_met:
        final_status = QualificationStatus.NOT_QUALIFIED_OVERALL.value
    else:
        final_status = QualificationStatus.QUALIFIED.value

    return QualificationDecisionResult(
        candidate_id=candidate_id,
        attempt_percentage=attempt_pct,
        attempt_requirement_met=attempt_met,
        sectional_qualifications=sectional_qualifications,
        all_sections_qualified=all_sec_qualified,
        overall_qualified=overall_qualified,
        overall_cutoff_met=overall_cutoff_met,
        final_status=final_status,
        failure_reasons=failure_reasons,
    )

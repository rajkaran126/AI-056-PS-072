"""
Online Exam Proctoring Result Engine — Independent, File-Driven CLI (PS-072).

Command-file driven; no UI (per the PS-072 brief). Executes the complete
deterministic evaluation pipeline — challenges -> scoring -> proctoring
penalty -> qualification -> normalisation -> merit list -> category
cut-offs -> re-evaluation — from a single JSON input file:

    python -m app.cli --input exam_input.json --output exam_output.json
"""
import argparse
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.engines.enums import CandidateCategory
from app.engines.challenges import apply_challenges
from app.engines.scoring import score_candidate_responses
from app.engines.proctoring_penalty import calculate_proctoring_penalty
from app.engines.qualification import evaluate_candidate_qualification
from app.engines.normalisation import normalise_examination_scores
from app.engines.merit_list import (
    CandidateMeritRecord,
    generate_merit_list_entries,
    compute_category_cutoffs,
    build_category_merit_list,
)
from app.engines.re_evaluation import check_and_execute_re_evaluation
from app.engines.exceptions import ReEvaluationError

VALID_CATEGORIES = {c.value for c in CandidateCategory}


def validate_pipeline_payload(payload: dict[str, Any]) -> None:
    """Validates mandatory input structure, unique candidate IDs, and valid categories."""
    if not isinstance(payload, dict):
        raise ValueError("Input payload must be a JSON object.")
    sections = payload.get("sections")
    if not isinstance(sections, list) or not sections:
        raise ValueError("At least one section configuration is required.")
    shifts = payload.get("shifts")
    if not isinstance(shifts, list) or not shifts:
        raise ValueError("At least one shift configuration is required.")
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("At least one candidate record is required.")

    seen_ids: set[str] = set()
    valid_shift_ids = {str(s["id"]) for s in shifts}
    for idx, cand in enumerate(candidates):
        if not isinstance(cand, dict):
            raise ValueError(f"Candidate at index {idx} must be an object.")
        for req_field in ("id", "name", "roll_number", "category", "date_of_birth", "shift_id"):
            if not cand.get(req_field):
                raise ValueError(f"Candidate at index {idx} is missing mandatory field '{req_field}'.")
        c_id = str(cand["id"]).strip()
        if c_id in seen_ids:
            raise ValueError(f"Duplicate candidate ID detected: '{c_id}'.")
        seen_ids.add(c_id)
        cat = str(cand["category"]).strip().upper()
        if cat not in VALID_CATEGORIES:
            raise ValueError(f"Invalid category '{cand['category']}' for candidate '{c_id}'. Allowed: {sorted(VALID_CATEGORIES)}")
        if str(cand["shift_id"]) not in valid_shift_ids:
            raise ValueError(f"Candidate '{c_id}' references unknown shift_id '{cand['shift_id']}'.")


def run_pipeline_from_dict(payload: dict[str, Any]) -> dict[str, Any]:
    """Executes the full PS-072 evaluation pipeline on a structured exam payload."""
    validate_pipeline_payload(payload)
    exam = payload.get("examination", {})
    sections_cfg = payload["sections"]
    shifts_cfg = payload["shifts"]
    base_answer_keys: dict[str, list[str]] = payload["answer_keys"]
    challenges: list[dict[str, Any]] = payload.get("challenges", [])
    candidates: list[dict[str, Any]] = payload["candidates"]
    responses_by_cand: dict[str, list[dict[str, Any]]] = payload.get("responses", {})
    proctoring_by_cand: dict[str, list[dict[str, Any]]] = payload.get("proctoring_events", {})
    vacancies: int = int(payload.get("vacancies", 100))
    category_vacancies: dict[str, int] = payload.get("category_vacancies", {"GEN": vacancies})
    tie_breaker_section_id = str(payload.get("tie_breaker_section_id", sections_cfg[0]["id"]))

    overall_cut_off_pct = Decimal(str(exam.get("overall_cut_off_pct", "40.00")))
    overall_max_marks = Decimal(str(exam.get(
        "overall_max_marks",
        sum(Decimal(str(s.get("max_marks", "0"))) for s in sections_cfg),
    )))

    # Requirement #3: process answer-key challenges before scoring, so every
    # candidate of the affected paper is re-scored against the effective key.
    effective_answer_keys, dropped_questions, challenge_audit = apply_challenges(
        base_answer_keys, challenges
    )

    shift_names: dict[str, str] = {str(s["id"]): s.get("name", str(s["id"])) for s in shifts_cfg}
    shift_order = [
        (str(s["id"]), str(s.get("date", "1970-01-01")), int(s.get("slot_order", 0)))
        for s in shifts_cfg
    ]

    sec_meta = {str(s["id"]): s for s in sections_cfg}

    raw_results = {}
    proc_decisions = {}
    qual_decisions = {}
    shifts_scores: dict[str, list[tuple[str, Decimal]]] = {}

    for cand in candidates:
        c_id = str(cand["id"])
        c_resps = responses_by_cand.get(c_id, [])
        c_events = proctoring_by_cand.get(c_id, [])

        raw_res = score_candidate_responses(
            candidate_id=c_id,
            responses=c_resps,
            sections_config=sections_cfg,
            answer_keys=effective_answer_keys,
            dropped_questions=dropped_questions,
        )
        proc_dec = calculate_proctoring_penalty(
            candidate_id=c_id,
            raw_score=raw_res.raw_score,
            confirmed_events=c_events,
        )
        qual_dec = evaluate_candidate_qualification(
            candidate_id=c_id,
            category=cand["category"],
            is_pwd=bool(cand.get("is_pwd", False)),
            total_questions=raw_res.total_questions,
            attempted_questions=raw_res.attempted_questions,
            section_scores=[
                {
                    "section_id": sr.section_id,
                    "section_name": sr.section_name,
                    "raw_score": sr.raw_section_score,
                    "max_marks": sec_meta[sr.section_id].get("max_marks", "100.00"),
                    "cut_off_pct": sec_meta[sr.section_id].get("cut_off_pct", "40.00"),
                    "section_skipped": sr.section_skipped,
                }
                for sr in raw_res.section_results
            ],
            overall_raw_score=proc_dec.score_after_penalty,
            overall_max_marks=overall_max_marks,
            overall_cut_off_pct=overall_cut_off_pct,
            is_disqualified=proc_dec.is_disqualified,
            disqualification_reason=proc_dec.reason,
        )

        raw_results[c_id] = raw_res
        proc_decisions[c_id] = proc_dec
        qual_decisions[c_id] = qual_dec

        # BR-07: disqualified candidates are excluded entirely from normalisation.
        if not proc_dec.is_disqualified:
            s_id = str(cand["shift_id"])
            shifts_scores.setdefault(s_id, []).append((c_id, proc_dec.score_after_penalty))

    shift_stats, norm_outputs = normalise_examination_scores(
        shifts_candidate_scores=shifts_scores,
        shift_order=shift_order,
        shift_names=shift_names,
    )
    norm_by_cand = {n.candidate_id: n for n in norm_outputs}

    merit_records: list[CandidateMeritRecord] = []
    candidate_results: list[dict[str, Any]] = []

    for cand in candidates:
        c_id = str(cand["id"])
        raw_res = raw_results[c_id]
        proc_dec = proc_decisions[c_id]
        qual_dec = qual_decisions[c_id]
        norm_entry = norm_by_cand.get(c_id)
        norm_score = norm_entry.normalised_score if norm_entry else proc_dec.score_after_penalty
        no_normalisation = norm_entry.no_normalisation if norm_entry else proc_dec.is_disqualified

        tie_sec_score = next(
            (sr.raw_section_score for sr in raw_res.section_results if sr.section_id == tie_breaker_section_id),
            raw_res.section_results[0].raw_section_score if raw_res.section_results else Decimal("0.00"),
        )

        merit_records.append(
            CandidateMeritRecord(
                candidate_id=c_id,
                name=cand["name"],
                roll_number=cand["roll_number"],
                category=cand["category"],
                shift_name=shift_names.get(str(cand["shift_id"]), str(cand["shift_id"])),
                date_of_birth=cand["date_of_birth"],
                raw_score=proc_dec.score_after_penalty,
                normalised_score=norm_score,
                tie_breaker_section_score=tie_sec_score,
                wrong_count=raw_res.incorrect_answers,
                qualified=qual_dec.overall_qualified,
            )
        )

        candidate_results.append(
            {
                "candidate_id": c_id,
                "roll_number": cand["roll_number"],
                "raw_score": f"{raw_res.raw_score:.2f}",
                "proctoring_penalty_marks": f"{proc_dec.penalty_marks:.2f}",
                "score_after_penalty": f"{proc_dec.score_after_penalty:.2f}",
                "normalised_score": f"{norm_score:.5f}",
                "no_normalisation": no_normalisation,
                "qualification_status": qual_dec.final_status,
                "section_results": [
                    {
                        "section_id": sr.section_id,
                        "section_name": sr.section_name,
                        "raw_score": f"{sr.raw_section_score:.2f}",
                        "section_skipped": sr.section_skipped,
                    }
                    for sr in raw_res.section_results
                ],
                "failure_reasons": qual_dec.failure_reasons,
            }
        )

    merit_entries = generate_merit_list_entries(
        records=merit_records,
        vacancies=vacancies,
        category_vacancies=category_vacancies,
    )
    cat_cutoffs = compute_category_cutoffs(merit_entries, category_vacancies)

    category_merit_lists = {
        cat: [
            {
                "rank": e.rank, "category_rank": e.category_rank, "candidate_id": e.candidate_id,
                "name": e.name, "normalised_score": f"{e.normalised_score:.5f}",
                "is_selected": e.is_selected, "allocated_under_gen": e.allocated_under_gen,
            }
            for e in build_category_merit_list(merit_entries, cat)
        ]
        for cat in category_vacancies
    }

    # Rule 11 – Re-evaluation: a candidate may request it exactly once.
    re_evaluation_results = []
    result_version = int(payload.get("result_version", 1))
    for req in payload.get("re_evaluation_requests", []):
        c_id = str(req["candidate_id"])
        if c_id not in proc_decisions:
            re_evaluation_results.append({"candidate_id": c_id, "status": "REJECTED", "error": "Unknown candidate_id."})
            continue
        previous_score = Decimal(str(req.get("previous_score", proc_decisions[c_id].score_after_penalty)))
        try:
            result = check_and_execute_re_evaluation(
                candidate_id=c_id,
                current_version=result_version,
                has_prior_completed_request=bool(req.get("already_used", False)),
                current_score=previous_score,
                new_calculated_score=proc_decisions[c_id].score_after_penalty,
                reason=req.get("reason", "Candidate-requested re-evaluation."),
                initiating_admin=req.get("initiating_admin", "system"),
            )
            if result.marks_changed:
                result_version = result.new_version
            re_evaluation_results.append({
                "candidate_id": c_id, "status": "APPLIED",
                "marks_changed": result.marks_changed, "new_version": result.new_version,
                "audit_notes": result.audit_notes,
            })
        except ReEvaluationError as exc:
            re_evaluation_results.append({"candidate_id": c_id, "status": "REJECTED", "error": str(exc)})

    return {
        "examination_id": exam.get("id", "cli-exam"),
        "result_version": result_version,
        "challenge_audit": [
            {
                "challenge_id": a.challenge_id, "question_id": a.question_id,
                "paper_id": a.paper_id, "decision": a.decision,
                "old_key": a.old_key, "new_key": a.new_key,
            }
            for a in challenge_audit
        ],
        "shift_statistics": {
            s_id: {
                "shift_id": st.shift_id,
                "shift_name": st.shift_name,
                "candidate_count": st.candidate_count,
                "group_candidate_count": st.group_candidate_count,
                "group_mean": f"{st.group_mean:.5f}",
                "group_top_mean": f"{st.group_top_mean:.5f}",
                "is_pooled": st.is_pooled,
                "no_normalisation": st.no_normalisation,
            }
            for s_id, st in shift_stats.items()
        },
        "candidate_results": candidate_results,
        "merit_list": [
            {
                "rank": m.rank,
                "category_rank": m.category_rank,
                "candidate_id": m.candidate_id,
                "name": m.name,
                "roll_number": m.roll_number,
                "category": m.category,
                "raw_score": f"{m.total_marks:.2f}",
                "normalised_score": f"{m.normalised_score:.5f}",
                "qualification_status": m.qualification_status,
                "is_selected": m.is_selected,
                "allocated_under_gen": m.allocated_under_gen,
                "tie_unresolved": m.tie_unresolved,
            }
            for m in merit_entries
        ],
        "category_merit_lists": category_merit_lists,
        "category_cutoffs": {k: f"{v:.5f}" for k, v in cat_cutoffs.items()},
        "re_evaluation_results": re_evaluation_results,
    }


def main():
    parser = argparse.ArgumentParser(description="Online Exam Proctoring Result Engine (PS-072) Independent CLI Pipeline")
    parser.add_argument("--input", required=True, help="Path to input JSON specification")
    parser.add_argument("--output", required=True, help="Path to write output JSON results")
    args = parser.parse_args()

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    result = run_pipeline_from_dict(payload)
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"[PS-072 CLI] Processed {len(result['candidate_results'])} candidates -> {args.output}")


if __name__ == "__main__":
    main()

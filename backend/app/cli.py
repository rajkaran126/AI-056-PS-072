"""
Online Exam Proctoring Result Engine Independent CLI / File-Driven Execution Engine (PS-072).

Allows executing the complete deterministic evaluation pipeline from a JSON
input file without running the FastAPI HTTP server:

    python -m app.cli --input exam_input.json --output exam_output.json
"""
import argparse
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.engines.enums import CandidateCategory
from app.engines.scoring import score_candidate_responses
from app.engines.proctoring_penalty import calculate_proctoring_penalty
from app.engines.qualification import evaluate_candidate_qualification
from app.engines.normalisation import normalise_examination_scores
from app.engines.merit_list import (
    CandidateMeritRecord,
    generate_merit_list_entries,
    compute_category_cutoffs,
)

VALID_CATEGORIES = {c.value for c in CandidateCategory}


def validate_pipeline_payload(payload: dict[str, Any]) -> None:
    """Validates mandatory input structure, unique candidate IDs, and valid categories."""
    if not isinstance(payload, dict):
        raise ValueError("Input payload must be a JSON object.")
    sections = payload.get("sections")
    if not isinstance(sections, list) or not sections:
        raise ValueError("At least one section configuration is required.")
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("At least one candidate record is required.")

    seen_ids: set[str] = set()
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


def run_pipeline_from_dict(payload: dict[str, Any]) -> dict[str, Any]:
    """Executes the full PS-072 evaluation pipeline on a structured exam payload."""
    validate_pipeline_payload(payload)
    exam = payload.get("examination", {})
    sections_cfg = payload["sections"]
    answer_keys: dict[str, list[str]] = payload["answer_keys"]
    dropped_questions: dict[str, str] = payload.get("dropped_questions", {})
    candidates: list[dict[str, Any]] = payload["candidates"]
    responses_by_cand: dict[str, list[dict[str, Any]]] = payload.get("responses", {})
    proctoring_by_cand: dict[str, list[dict[str, Any]]] = payload.get("proctoring_events", {})
    shift_names: dict[str, str] = payload.get("shift_names", {})
    vacancies: int = int(payload.get("vacancies", 100))
    category_vacancies: dict[str, int] = payload.get("category_vacancies", {"GEN": vacancies})

    # Map section metadata for qualification lookups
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
            answer_keys=answer_keys,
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
                }
                for sr in raw_res.section_results
            ],
            is_disqualified=proc_dec.is_disqualified,
            disqualification_reason=proc_dec.reason,
        )

        raw_results[c_id] = raw_res
        proc_decisions[c_id] = proc_dec
        qual_decisions[c_id] = qual_dec

        s_id = str(cand["shift_id"])
        shifts_scores.setdefault(s_id, []).append((c_id, proc_dec.score_after_penalty))

    shift_stats, norm_outputs = normalise_examination_scores(
        shifts_candidate_scores=shifts_scores,
        shift_names=shift_names,
    )
    norm_by_cand = {n.candidate_id: n.normalised_score for n in norm_outputs}

    merit_records: list[CandidateMeritRecord] = []
    candidate_results: list[dict[str, Any]] = []

    for cand in candidates:
        c_id = str(cand["id"])
        raw_res = raw_results[c_id]
        proc_dec = proc_decisions[c_id]
        qual_dec = qual_decisions[c_id]
        norm_score = norm_by_cand.get(c_id, proc_dec.score_after_penalty)

        relevant_sec_score = (
            raw_res.section_results[0].raw_section_score
            if raw_res.section_results
            else Decimal("0.00")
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
                relevant_sectional_score=relevant_sec_score,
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
                "qualification_status": qual_dec.final_status,
                "failure_reasons": qual_dec.failure_reasons,
            }
        )

    merit_entries = generate_merit_list_entries(
        records=merit_records,
        vacancies=vacancies,
        category_vacancies=category_vacancies,
    )
    cat_cutoffs = compute_category_cutoffs(merit_entries)

    return {
        "examination_id": exam.get("id", "cli-exam"),
        "result_version": int(payload.get("result_version", 1)),
        "shift_statistics": {
            s_id: {
                "shift_id": st.shift_id,
                "shift_name": st.shift_name,
                "candidate_count": st.candidate_count,
                "mean_score": f"{st.mean_score:.5f}",
                "std_dev": f"{st.std_dev:.5f}",
                "max_score": f"{st.max_score:.2f}",
                "min_score": f"{st.min_score:.2f}",
                "is_pooled": st.is_pooled,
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
        "category_cutoffs": {k: f"{v:.5f}" for k, v in cat_cutoffs.items()},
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

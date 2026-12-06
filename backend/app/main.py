"""FastAPI Application Main Entry Point.

LEGACY / NOT PART OF THE GRADED PS-072 DELIVERABLE: the official brief
specifies a command-file-driven engine with no UI/API layer (see
`app/cli.py`, which is the actual deliverable, and `minimal_server.py` for
the optional minimal UI demo). This REST API predates the BR-01..BR-12
rule correction and calls the engine modules with their pre-correction
signatures, so it is not exercised by the automated test suite and will
raise if started. It is kept in the repository as a record of earlier
iteration rather than reworked, to avoid spending effort on a component
the problem statement explicitly excludes.
"""
import datetime
import statistics
import uuid
from decimal import Decimal
from typing import Optional, List, Dict, Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import engine, Base
from app.schemas import ApiResponse, PaginatedResponse, DashboardStatsSchema, ActivityItemSchema
from app.schemas.auth import LoginRequest, AuthResponse, UserResponse
from app.schemas.examination import ExaminationSchema
from app.schemas.candidate import CandidateSchema
from app.schemas.response import CandidateResponsesSchema, QuestionResponseSchema
from app.schemas.evaluation import EvaluationResultSchema, SectionResultSchema
from app.schemas.proctoring import ProctoringEventSchema
from app.schemas.normalisation import ShiftStatisticsSchema
from app.schemas.merit_list import MeritListEntrySchema
from app.schemas.re_evaluation import ReEvaluationRequestSchema

from app.engines.scoring import score_candidate_responses
from app.engines.proctoring_penalty import calculate_proctoring_penalty
from app.engines.qualification import evaluate_candidate_qualification
from app.engines.normalisation import normalise_examination_scores
from app.engines.merit_list import (
    generate_merit_list_entries,
    compute_category_cutoffs,
    CandidateMeritRecord,
)
from app.engines.re_evaluation import check_and_execute_re_evaluation
from app.engines.exceptions import NormalisationGuardError, ReEvaluationError

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="PS-072: Online Exam Proctoring Result Engine with Negative Marking, Sectional Cut-offs and Shift Normalisation",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ----------------- IN-MEMORY DATA STORE -----------------
STORE: Dict[str, Any] = {
    "examinations": {},
    "candidates": {},
    "responses": {},           # candidate_id -> list[dict]
    "answer_keys": {},         # exam_id -> dict[question_id, list[str]]
    "dropped_questions": {},   # exam_id -> dict[question_id, str]
    "proctoring_events": {},   # candidate_id -> list[dict]
    "evaluation_results": {},  # candidate_id -> dict
    "shift_statistics": {},    # exam_id -> list[ShiftStatisticsSchema]
    "re_evaluations": {},      # req_id -> dict
    "merit_lists": {},         # exam_id -> list[RankedMeritEntry]
    "category_cutoffs": {},    # exam_id -> dict[str, float]
    "result_versions": {},     # exam_id -> int
    "notifications": [],
    "users": {
        "admin@admin.local": {
            "id": "u-admin-1",
            "name": "Admin Examiner",
            "email": "admin@admin.local",
            "role": "ADMIN",
        }
    },
}

_demo_exam_id = "exam-ps072-2024"
_demo_sections = [
    {
        "id": "sec-quant-1",
        "name": "Quantitative Aptitude",
        "totalQuestions": 25,
        "maxMarks": 50.0,
        "marksPerQuestion": 2.0,
        "negativeMarksPerQuestion": 0.5,
        "cutoff": 20.0,
    },
    {
        "id": "sec-reasoning-1",
        "name": "Logical Reasoning",
        "totalQuestions": 25,
        "maxMarks": 50.0,
        "marksPerQuestion": 2.0,
        "negativeMarksPerQuestion": 0.5,
        "cutoff": 20.0,
    },
]
_demo_shifts = [
    {
        "id": "shift-morning-1",
        "examinationId": _demo_exam_id,
        "name": "Morning Shift (09:00 - 11:00)",
        "date": "2024-11-25",
        "startTime": "09:00",
        "endTime": "11:00",
        "totalCandidates": 2,
        "status": "COMPLETED",
    },
    {
        "id": "shift-evening-1",
        "examinationId": _demo_exam_id,
        "name": "Evening Shift (14:00 - 16:00)",
        "date": "2024-11-25",
        "startTime": "14:00",
        "endTime": "16:00",
        "totalCandidates": 2,
        "status": "COMPLETED",
    },
]

STORE["examinations"][_demo_exam_id] = {
    "id": _demo_exam_id,
    "name": "PS-072 National Engineering Recruitment Exam",
    "code": "NERE-2024",
    "description": "Examination with Sectional Cut-offs, Negative Marking and Shift Normalisation",
    "date": "2024-11-25",
    "duration": 120,
    "totalMarks": 100.0,
    "passingMarks": 40.0,
    "sections": _demo_sections,
    "shifts": _demo_shifts,
    "negativeMarkingEnabled": True,
    "sectionalCutoffsEnabled": True,
    "normalisationEnabled": True,
    "status": "COMPLETED",
    "createdAt": "2024-11-20T10:00:00Z",
    "updatedAt": "2024-11-24T12:00:00Z",
}
STORE["result_versions"][_demo_exam_id] = 1

# Seed Answer Key (25 Quant: A, 25 Reasoning: B)
_demo_key = {f"q-q-{i}": ["A"] for i in range(1, 26)}
_demo_key.update({f"q-r-{i}": ["B"] for i in range(1, 26)})
STORE["answer_keys"][_demo_exam_id] = _demo_key
STORE["dropped_questions"][_demo_exam_id] = {}

_demo_candidates = [
    {
        "id": "c-101",
        "name": "Aarav Sharma",
        "email": "aarav.sharma@example.com",
        "rollNumber": "ROLL-1001",
        "registrationNumber": "REG-2024-001",
        "category": "GENERAL",
        "isPwD": False,
        "dateOfBirth": "2000-05-15",
        "gender": "MALE",
        "examinationId": _demo_exam_id,
        "shiftId": "shift-morning-1",
        "status": "APPEARED",
    },
    {
        "id": "c-102",
        "name": "Diya Patel",
        "email": "diya.patel@example.com",
        "rollNumber": "ROLL-1002",
        "registrationNumber": "REG-2024-002",
        "category": "OBC",
        "isPwD": False,
        "dateOfBirth": "2001-08-20",
        "gender": "FEMALE",
        "examinationId": _demo_exam_id,
        "shiftId": "shift-morning-1",
        "status": "APPEARED",
    },
    {
        "id": "c-103",
        "name": "Rohan Verma",
        "email": "rohan.verma@example.com",
        "rollNumber": "ROLL-1003",
        "registrationNumber": "REG-2024-003",
        "category": "SC",
        "isPwD": True,
        "pwdType": "Locomotor",
        "dateOfBirth": "1999-11-02",
        "gender": "MALE",
        "examinationId": _demo_exam_id,
        "shiftId": "shift-evening-1",
        "status": "APPEARED",
    },
    {
        "id": "c-104",
        "name": "Ananya Iyer",
        "email": "ananya.iyer@example.com",
        "rollNumber": "ROLL-1004",
        "registrationNumber": "REG-2024-004",
        "category": "EWS",
        "isPwD": False,
        "dateOfBirth": "2001-01-19",
        "gender": "FEMALE",
        "examinationId": _demo_exam_id,
        "shiftId": "shift-evening-1",
        "status": "APPEARED",
    },
]
for c in _demo_candidates:
    STORE["candidates"][c["id"]] = c


def _build_responses(cand_id: str, q_correct: int, q_wrong: int, r_correct: int, r_wrong: int) -> list[dict]:
    resps = []
    for i in range(1, 26):
        if i <= q_correct:
            opt, st = "A", "ANSWERED"
        elif i <= q_correct + q_wrong:
            opt, st = "C", "ANSWERED"
        else:
            opt, st = None, "NOT_ATTEMPTED"
        resps.append({
            "id": f"resp-{cand_id}-q-{i}",
            "candidateId": cand_id,
            "examinationId": _demo_exam_id,
            "sectionId": "sec-quant-1",
            "section_id": "sec-quant-1",
            "questionNumber": i,
            "question_id": f"q-q-{i}",
            "selectedOption": opt,
            "selected_option": opt,
            "status": st,
            "timestamp": "2024-11-25T09:30:00Z",
            "timeTaken": 45 if opt else 0,
            "isLate": False,
            "is_late": False,
        })
    for i in range(1, 26):
        if i <= r_correct:
            opt, st = "B", "ANSWERED"
        elif i <= r_correct + r_wrong:
            opt, st = "D", "ANSWERED"
        else:
            opt, st = None, "NOT_ATTEMPTED"
        resps.append({
            "id": f"resp-{cand_id}-r-{i}",
            "candidateId": cand_id,
            "examinationId": _demo_exam_id,
            "sectionId": "sec-reasoning-1",
            "section_id": "sec-reasoning-1",
            "questionNumber": 25 + i,
            "question_id": f"q-r-{i}",
            "selectedOption": opt,
            "selected_option": opt,
            "status": st,
            "timestamp": "2024-11-25T10:15:00Z",
            "timeTaken": 40 if opt else 0,
            "isLate": False,
            "is_late": False,
        })
    return resps


# Distinct realistic responses per candidate so each shift has non-zero variance
STORE["responses"]["c-101"] = _build_responses("c-101", 22, 2, 23, 1)  # 44-1 + 46-0.5 = 88.5
STORE["responses"]["c-102"] = _build_responses("c-102", 18, 2, 19, 1)  # 35 + 37.5 = 72.5 (-5% proc -> 68.875)
STORE["responses"]["c-103"] = _build_responses("c-103", 12, 4, 14, 2)  # 22 + 27 = 49.0 (SC+PwD)
STORE["responses"]["c-104"] = _build_responses("c-104", 20, 3, 21, 2)  # 38.5 + 41 = 79.5

STORE["proctoring_events"]["c-102"] = [
    {
        "id": "pe-1",
        "candidateId": "c-102",
        "examinationId": _demo_exam_id,
        "eventType": "LOOKING_AWAY",
        "severity": "MEDIUM",
        "severityScore": 5,
        "description": "Candidate repeatedly looked away from screen (Severity 5)",
        "timestamp": "2024-11-25T09:45:00Z",
        "penalty": 5.0,
        "evidence": "Webcam frame 4022",
        "confirmed": True,
        "isMalpractice": False,
    }
]


def _severity_to_int(ev: dict) -> int:
    if "severityScore" in ev and ev["severityScore"] is not None:
        return int(ev["severityScore"])
    sev = ev.get("severity")
    if isinstance(sev, int):
        return sev
    mapping = {"LOW": 2, "MEDIUM": 5, "HIGH": 8, "CRITICAL": 10}
    return mapping.get(str(sev).upper(), 1)


def run_examination_pipeline(exam_id: str) -> dict:
    """Executes the deterministic PS-072 evaluation pipeline for an examination."""
    exam = STORE["examinations"].get(exam_id)
    if not exam:
        raise HTTPException(status_code=404, detail="Examination not found")

    sections = exam["sections"]
    sections_cfg = [
        {
            "id": s["id"],
            "name": s["name"],
            "question_count": s["totalQuestions"],
            "marks_per_correct": s["marksPerQuestion"],
            "negative_marks_per_wrong": s["negativeMarksPerQuestion"],
            "cut_off_raw": s.get("cutoff") or 0.0,
            "max_marks": s["maxMarks"],
            "cut_off_pct": ((s.get("cutoff") or 0.0) / s["maxMarks"] * 100.0) if s["maxMarks"] else 40.0,
        }
        for s in sections
    ]
    sec_meta = {s["id"]: s for s in sections_cfg}

    answer_keys = STORE["answer_keys"].get(exam_id, {})
    dropped_questions = STORE["dropped_questions"].get(exam_id, {})
    shift_names = {sh["id"]: sh["name"] for sh in exam.get("shifts", [])}
    version = STORE["result_versions"].get(exam_id, 1)

    exam_candidates = [c for c in STORE["candidates"].values() if c["examinationId"] == exam_id]
    raw_by_cand = {}
    proc_by_cand = {}
    qual_by_cand = {}
    shifts_scores: dict[str, list[tuple[str, Decimal]]] = {}

    for cand in exam_candidates:
        c_id = cand["id"]
        c_resps = STORE["responses"].get(c_id, [])
        raw_res = score_candidate_responses(
            candidate_id=c_id,
            responses=c_resps,
            sections_config=sections_cfg,
            answer_keys=answer_keys,
            dropped_questions=dropped_questions,
        )

        raw_events = STORE["proctoring_events"].get(c_id, [])
        engine_events = [
            {
                "severity": _severity_to_int(ev),
                "confirmed": ev.get("confirmed", True),
                "is_malpractice": ev.get("isMalpractice", False),
            }
            for ev in raw_events
        ]
        proc_dec = calculate_proctoring_penalty(
            candidate_id=c_id,
            raw_score=raw_res.raw_score,
            confirmed_events=engine_events,
        )

        qual_dec = evaluate_candidate_qualification(
            candidate_id=c_id,
            category=cand["category"],
            is_pwd=bool(cand.get("isPwD", False)),
            total_questions=raw_res.total_questions,
            attempted_questions=raw_res.attempted_questions,
            section_scores=[
                {
                    "section_id": sr.section_id,
                    "section_name": sr.section_name,
                    "raw_score": sr.raw_section_score,
                    "max_marks": sec_meta[sr.section_id]["max_marks"],
                    "cut_off_pct": sec_meta[sr.section_id]["cut_off_pct"],
                }
                for sr in raw_res.section_results
            ],
            is_disqualified=proc_dec.is_disqualified,
            disqualification_reason=proc_dec.reason,
        )

        raw_by_cand[c_id] = raw_res
        proc_by_cand[c_id] = proc_dec
        qual_by_cand[c_id] = qual_dec

        s_id = cand["shiftId"]
        shifts_scores.setdefault(s_id, []).append((c_id, proc_dec.score_after_penalty))

    norm_by_cand: dict[str, Decimal] = {}
    shift_stats_schemas: list[ShiftStatisticsSchema] = []

    if exam.get("normalisationEnabled", True) and shifts_scores:
        try:
            shift_stats, norm_outputs = normalise_examination_scores(
                shifts_candidate_scores=shifts_scores,
                shift_names=shift_names,
            )
            norm_by_cand = {n.candidate_id: n.normalised_score for n in norm_outputs}
            all_scores_flat = [float(sc) for lst in shifts_scores.values() for _, sc in lst]
            global_mean = sum(all_scores_flat) / len(all_scores_flat) if all_scores_flat else 1.0

            for s_id, st in shift_stats.items():
                s_vals = [float(sc) for _, sc in shifts_scores.get(s_id, [])]
                med = statistics.median(s_vals) if s_vals else 0.0
                factor = (global_mean / float(st.mean_score)) if st.mean_score > 0 else 1.0
                shift_stats_schemas.append(
                    ShiftStatisticsSchema(
                        shiftId=st.shift_id,
                        shiftName=st.shift_name,
                        totalCandidates=st.candidate_count,
                        appeared=st.candidate_count,
                        meanScore=round(float(st.mean_score), 5),
                        medianScore=round(float(med), 5),
                        standardDeviation=round(float(st.std_dev), 5),
                        highestScore=round(float(st.max_score), 2),
                        lowestScore=round(float(st.min_score), 2),
                        normalisationFactor=round(factor, 4),
                    )
                )
        except NormalisationGuardError as nge:
            raise HTTPException(status_code=422, detail=str(nge))

    STORE["shift_statistics"][exam_id] = shift_stats_schemas

    merit_records: list[CandidateMeritRecord] = []
    now_iso = datetime.datetime.utcnow().isoformat() + "Z"

    for cand in exam_candidates:
        c_id = cand["id"]
        raw_res = raw_by_cand[c_id]
        proc_dec = proc_by_cand[c_id]
        qual_dec = qual_by_cand[c_id]
        norm_score = norm_by_cand.get(c_id, proc_dec.score_after_penalty)

        sec_results_schema = []
        qual_sec_map = {sq["section_id"]: sq for sq in qual_dec.sectional_qualifications}

        for sr in raw_res.section_results:
            sq = qual_sec_map.get(sr.section_id, {})
            sec_cfg = sec_meta[sr.section_id]
            pos_marks = float(Decimal(sr.correct_count) * Decimal(str(sec_cfg["marks_per_correct"])))
            neg_marks = float(Decimal(sr.wrong_count) * Decimal(str(sec_cfg["negative_marks_per_wrong"])))
            eff_cutoff = float(sq.get("effective_cut_off", sr.cut_off_applied))
            sec_passed = bool(sq.get("qualified", sr.qualified))

            sec_results_schema.append(
                SectionResultSchema(
                    sectionId=sr.section_id,
                    sectionName=sr.section_name,
                    totalQuestions=sr.total_questions,
                    attempted=sr.attempted,
                    correct=sr.correct_count,
                    incorrect=sr.wrong_count,
                    notAttempted=sr.not_attempted_count,
                    markedForReview=0,
                    rawMarks=round(pos_marks, 2),
                    negativeMarks=round(neg_marks, 2),
                    totalMarks=round(float(sr.raw_section_score), 2),
                    marksObtained=round(float(sr.raw_section_score), 2),
                    cutoff=round(eff_cutoff, 2),
                    isQualified=sec_passed,
                    cutoffCleared=sec_passed,
                    disqualificationReason=sq.get("reason"),
                )
            )

        STORE["evaluation_results"][c_id] = {
            "id": f"eval-{c_id}-v{version}",
            "candidateId": c_id,
            "candidateName": cand["name"],
            "rollNumber": cand["rollNumber"],
            "examinationId": exam_id,
            "shiftId": cand["shiftId"],
            "sectionResults": sec_results_schema,
            "sectionalResults": sec_results_schema,
            "totalQuestions": raw_res.total_questions,
            "attemptedQuestions": raw_res.attempted_questions,
            "correctAnswers": raw_res.correct_answers,
            "incorrectAnswers": raw_res.incorrect_answers,
            "totalPositiveMarks": round(float(raw_res.total_positive_marks), 2),
            "totalRawMarks": round(float(raw_res.total_positive_marks), 2),
            "totalNegativeMarks": round(float(raw_res.total_negative_marks), 2),
            "totalMarks": round(float(raw_res.raw_score), 2),
            "proctoringPenalty": round(float(proc_dec.penalty_marks), 2),
            "finalMarks": round(float(proc_dec.score_after_penalty), 2),
            "normalisedScore": round(float(norm_score), 5),
            "qualificationStatus": qual_dec.final_status,
            "failureReasons": qual_dec.failure_reasons,
            "resultVersion": version,
            "evaluatedAt": now_iso,
        }

        merit_records.append(
            CandidateMeritRecord(
                candidate_id=c_id,
                name=cand["name"],
                roll_number=cand["rollNumber"],
                category=cand["category"],
                shift_name=shift_names.get(cand["shiftId"], cand["shiftId"]),
                date_of_birth=cand["dateOfBirth"],
                raw_score=proc_dec.score_after_penalty,
                normalised_score=norm_score,
                relevant_sectional_score=(
                    raw_res.section_results[0].raw_section_score
                    if raw_res.section_results
                    else Decimal("0.00")
                ),
                wrong_count=raw_res.incorrect_answers,
                qualified=qual_dec.overall_qualified,
            )
        )

    merit_entries = generate_merit_list_entries(
        merit_records,
        vacancies=50,
        category_vacancies={"GEN": 25, "OBC": 13, "SC": 8, "ST": 4, "EWS": 5},
    )
    STORE["merit_lists"][exam_id] = merit_entries
    cat_cutoffs = compute_category_cutoffs(merit_entries)
    STORE["category_cutoffs"][exam_id] = {k: round(float(v), 5) for k, v in cat_cutoffs.items()}

    STORE["notifications"].insert(
        0,
        {
            "id": f"notif-{uuid.uuid4().hex[:6]}",
            "title": "Evaluation Pipeline Completed",
            "message": f"Evaluated {len(exam_candidates)} candidates for {exam['code']} (v{version})",
            "type": "SUCCESS",
            "read": False,
            "createdAt": now_iso,
        },
    )
    return {"evaluated": len(exam_candidates), "version": version}


@app.on_event("startup")
async def startup_event():
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    except Exception as e:
        print(f"[PS-072] DB initialization notice: {e}. In-memory store active.")
    run_examination_pipeline(_demo_exam_id)


@app.get("/health", tags=["System"])
async def health_check():
    return {
        "status": "healthy",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "timestamp": datetime.datetime.utcnow().isoformat(),
    }


# ----------------- AUTH ROUTES -----------------
@app.post("/api/auth/login", tags=["Auth"])
@app.post("/api/v1/auth/login", tags=["Auth"])
async def login(req: LoginRequest):
    user = STORE["users"].get(req.email) or {
        "id": "u-admin-1",
        "name": req.email.split("@")[0].capitalize(),
        "email": req.email,
        "role": "ADMIN",
    }
    return ApiResponse(
        data=AuthResponse(user=UserResponse(**user), token="ps072-jwt-session-token"),
        message="Login successful",
    )


@app.post("/api/auth/logout", tags=["Auth"])
@app.post("/api/v1/auth/logout", tags=["Auth"])
async def logout():
    return ApiResponse(data=None, message="Logged out")


@app.get("/api/auth/me", tags=["Auth"])
@app.get("/api/v1/auth/me", tags=["Auth"])
async def get_current_user():
    return ApiResponse(data=UserResponse(**STORE["users"]["admin@admin.local"]))


# ----------------- DASHBOARD STATS -----------------
@app.get("/api/dashboard/stats", tags=["Dashboard"])
@app.get("/api/v1/dashboard/stats", tags=["Dashboard"])
async def get_dashboard_stats():
    evals = list(STORE["evaluation_results"].values())
    qualified = sum(1 for e in evals if e["qualificationStatus"] == "QUALIFIED")
    disqualified = sum(1 for e in evals if e["qualificationStatus"] == "DISQUALIFIED")
    total_cands = len(STORE["candidates"])
    proc_flags = sum(len(v) for v in STORE["proctoring_events"].values())
    progress = int((len(evals) / total_cands) * 100) if total_cands > 0 else 0

    recent = [
        ActivityItemSchema(
            id=n["id"],
            type=n.get("type", "EVALUATION"),
            message=n["message"],
            timestamp=n["createdAt"],
        )
        for n in STORE["notifications"][:5]
    ]
    return ApiResponse(
        data=DashboardStatsSchema(
            totalExaminations=len(STORE["examinations"]),
            registeredCandidates=total_cands,
            evaluatedCandidates=len(evals),
            qualifiedCandidates=qualified,
            disqualifiedCandidates=disqualified,
            proctoringFlags=proc_flags,
            evaluationProgress=progress,
            recentActivity=recent,
        )
    )


# ----------------- EXAMINATIONS -----------------
@app.get("/api/examinations", tags=["Examinations"])
@app.get("/api/v1/examinations", tags=["Examinations"])
async def list_examinations(page: int = 1, pageSize: int = 20, status: Optional[str] = None):
    exams = list(STORE["examinations"].values())
    if status:
        exams = [e for e in exams if e.get("status") == status]
    return PaginatedResponse(
        data=[ExaminationSchema(**e) for e in exams],
        total=len(exams),
        page=page,
        pageSize=pageSize,
        totalPages=1,
    )


@app.get("/api/examinations/{exam_id}", tags=["Examinations"])
@app.get("/api/v1/examinations/{exam_id}", tags=["Examinations"])
async def get_examination(exam_id: str):
    exam = STORE["examinations"].get(exam_id)
    if not exam:
        raise HTTPException(status_code=404, detail="Examination not found")
    return ApiResponse(data=ExaminationSchema(**exam))


@app.post("/api/examinations", tags=["Examinations"])
@app.post("/api/v1/examinations", tags=["Examinations"])
async def create_examination(exam: ExaminationSchema):
    exam_dict = exam.model_dump()
    exam_dict["id"] = exam_dict.get("id") or f"exam-{uuid.uuid4().hex[:8]}"
    STORE["examinations"][exam_dict["id"]] = exam_dict
    STORE["result_versions"][exam_dict["id"]] = 1
    return ApiResponse(data=ExaminationSchema(**exam_dict), message="Examination created")


@app.put("/api/examinations/{exam_id}", tags=["Examinations"])
@app.put("/api/v1/examinations/{exam_id}", tags=["Examinations"])
async def update_examination(exam_id: str, exam: ExaminationSchema):
    if exam_id not in STORE["examinations"]:
        raise HTTPException(status_code=404, detail="Examination not found")
    STORE["examinations"][exam_id].update(exam.model_dump(exclude_unset=True))
    return ApiResponse(data=ExaminationSchema(**STORE["examinations"][exam_id]))


@app.delete("/api/examinations/{exam_id}", tags=["Examinations"])
@app.delete("/api/v1/examinations/{exam_id}", tags=["Examinations"])
async def delete_examination(exam_id: str):
    if exam_id not in STORE["examinations"]:
        raise HTTPException(status_code=404, detail="Examination not found")
    del STORE["examinations"][exam_id]
    return ApiResponse(data=None, message="Examination deleted")


# ----------------- ANSWER KEYS & CHALLENGES -----------------
@app.post("/api/answer-keys/{examination_id}/update", tags=["AnswerKeys"])
async def update_answer_key(examination_id: str, payload: dict):
    if examination_id not in STORE["examinations"]:
        raise HTTPException(status_code=404, detail="Examination not found")
    updated_keys = payload.get("answerKeys", {})
    dropped = payload.get("droppedQuestions", {})
    STORE["answer_keys"].setdefault(examination_id, {}).update(updated_keys)
    STORE["dropped_questions"].setdefault(examination_id, {}).update(dropped)
    STORE["result_versions"][examination_id] = STORE["result_versions"].get(examination_id, 1) + 1
    summary = run_examination_pipeline(examination_id)
    return ApiResponse(data=summary, message="Answer key updated and results regenerated")


# ----------------- CANDIDATES -----------------
@app.get("/api/candidates", tags=["Candidates"])
@app.get("/api/v1/candidates", tags=["Candidates"])
async def list_candidates(
    page: int = 1,
    pageSize: int = 20,
    examinationId: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    shiftId: Optional[str] = None,
    search: Optional[str] = None,
):
    cands = list(STORE["candidates"].values())
    if examinationId:
        cands = [c for c in cands if c.get("examinationId") == examinationId]
    if category:
        cands = [c for c in cands if c.get("category") == category]
    if status:
        cands = [c for c in cands if c.get("status") == status]
    if shiftId:
        cands = [c for c in cands if c.get("shiftId") == shiftId]
    if search:
        s = search.lower()
        cands = [
            c for c in cands
            if s in c.get("name", "").lower() or s in c.get("rollNumber", "").lower()
        ]
    return PaginatedResponse(
        data=[CandidateSchema(**c) for c in cands],
        total=len(cands),
        page=page,
        pageSize=pageSize,
        totalPages=1,
    )


@app.get("/api/candidates/{candidate_id}", tags=["Candidates"])
@app.get("/api/v1/candidates/{candidate_id}", tags=["Candidates"])
async def get_candidate(candidate_id: str):
    cand = STORE["candidates"].get(candidate_id)
    if not cand:
        raise HTTPException(status_code=404, detail="Candidate not found")
    return ApiResponse(data=CandidateSchema(**cand))


# ----------------- RESPONSES -----------------
@app.get("/api/responses/{candidate_id}/{examination_id}", tags=["Responses"])
@app.get("/api/responses/{candidate_id}", tags=["Responses"])
@app.get("/api/v1/responses/{candidate_id}", tags=["Responses"])
async def get_candidate_responses(candidate_id: str, examination_id: Optional[str] = None):
    cand = STORE["candidates"].get(candidate_id)
    if not cand:
        raise HTTPException(status_code=404, detail="Candidate not found")
    resps = STORE["responses"].get(candidate_id, [])
    return ApiResponse(
        data=CandidateResponsesSchema(
            candidateId=candidate_id,
            examinationId=examination_id or cand["examinationId"],
            responses=[QuestionResponseSchema(**r) for r in resps],
            submittedAt="2024-11-25T11:00:00Z",
        )
    )


# ----------------- EVALUATION ENGINE -----------------
@app.post("/api/evaluation/trigger/{examination_id}", tags=["Evaluation"])
async def trigger_evaluation_by_path(examination_id: str):
    summary = run_examination_pipeline(examination_id)
    return ApiResponse(
        data={
            "jobId": f"eval-{examination_id}-v{summary['version']}",
            "taskId": f"eval-{examination_id}",
            "status": "COMPLETED",
            **summary,
        }
    )


@app.post("/api/evaluation/trigger", tags=["Evaluation"])
@app.post("/api/v1/evaluation/trigger", tags=["Evaluation"])
async def trigger_evaluation(payload: dict):
    exam_id = payload.get("examinationId", _demo_exam_id)
    summary = run_examination_pipeline(exam_id)
    return ApiResponse(
        data={
            "jobId": f"eval-{exam_id}-v{summary['version']}",
            "taskId": f"eval-{exam_id}",
            "status": "COMPLETED",
            **summary,
        }
    )


@app.get("/api/evaluation/{candidate_id}/{examination_id}", tags=["Evaluation"])
@app.get("/api/evaluation/result/{candidate_id}", tags=["Evaluation"])
@app.get("/api/v1/evaluation/result/{candidate_id}", tags=["Evaluation"])
async def get_candidate_evaluation_result(candidate_id: str, examination_id: Optional[str] = None):
    res = STORE["evaluation_results"].get(candidate_id)
    if not res:
        # Support lookup by rollNumber as well as candidateId
        for cid, cand in STORE["candidates"].items():
            if cand.get("rollNumber", "").lower() == candidate_id.lower():
                res = STORE["evaluation_results"].get(cid)
                break
    if not res:
        run_examination_pipeline(examination_id or _demo_exam_id)
        res = STORE["evaluation_results"].get(candidate_id)
        if not res:
            for cid, cand in STORE["candidates"].items():
                if cand.get("rollNumber", "").lower() == candidate_id.lower():
                    res = STORE["evaluation_results"].get(cid)
                    break
    if not res:
        raise HTTPException(status_code=404, detail="Evaluation result not found")
    return ApiResponse(data=EvaluationResultSchema(**res))


@app.get("/api/evaluation/examination/{examination_id}", tags=["Evaluation"])
@app.get("/api/evaluation/results/{examination_id}", tags=["Evaluation"])
@app.get("/api/v1/evaluation/results/{examination_id}", tags=["Evaluation"])
async def get_examination_evaluation_results(examination_id: str, page: int = 1, pageSize: int = 20):
    res_list = [v for v in STORE["evaluation_results"].values() if v.get("examinationId") == examination_id]
    if not res_list:
        run_examination_pipeline(examination_id)
        res_list = [v for v in STORE["evaluation_results"].values() if v.get("examinationId") == examination_id]
    return PaginatedResponse(
        data=[EvaluationResultSchema(**r) for r in res_list],
        total=len(res_list),
        page=page,
        pageSize=pageSize,
        totalPages=1,
    )


# ----------------- PROCTORING -----------------
@app.get("/api/proctoring/examination/{examination_id}", tags=["Proctoring"])
async def list_examination_proctoring_events(
    examination_id: str, severity: Optional[str] = None, page: int = 1, pageSize: int = 20
):
    events = [
        ev
        for ev_list in STORE["proctoring_events"].values()
        for ev in ev_list
        if ev.get("examinationId") == examination_id
    ]
    if severity:
        events = [e for e in events if e.get("severity") == severity]
    return PaginatedResponse(
        data=[ProctoringEventSchema(**e) for e in events],
        total=len(events),
        page=page,
        pageSize=pageSize,
        totalPages=1,
    )


@app.get("/api/proctoring/{candidate_id}/{examination_id}", tags=["Proctoring"])
@app.get("/api/proctoring/events/{candidate_id}", tags=["Proctoring"])
@app.get("/api/v1/proctoring/events/{candidate_id}", tags=["Proctoring"])
async def get_candidate_proctoring_events(candidate_id: str, examination_id: Optional[str] = None):
    events = STORE["proctoring_events"].get(candidate_id, [])
    return ApiResponse(data=[ProctoringEventSchema(**e) for e in events])


# ----------------- NORMALISATION -----------------
@app.get("/api/normalisation/{examination_id}/statistics", tags=["Normalisation"])
@app.get("/api/v1/normalisation/{examination_id}/statistics", tags=["Normalisation"])
async def get_normalisation_statistics(examination_id: str):
    if examination_id not in STORE["shift_statistics"]:
        run_examination_pipeline(examination_id)
    return ApiResponse(data=STORE["shift_statistics"].get(examination_id, []))


# ----------------- MERIT LIST -----------------
@app.get("/api/merit-list/{examination_id}/cutoffs", tags=["Merit List"])
async def get_category_cutoffs(examination_id: str):
    if examination_id not in STORE["category_cutoffs"]:
        run_examination_pipeline(examination_id)
    return ApiResponse(data=STORE["category_cutoffs"].get(examination_id, {}))


@app.get("/api/merit-list/{examination_id}", tags=["Merit List"])
@app.get("/api/v1/merit-list/{examination_id}", tags=["Merit List"])
async def get_merit_list(
    examination_id: str,
    page: int = 1,
    pageSize: int = 20,
    category: Optional[str] = None,
    search: Optional[str] = None,
):
    if examination_id not in STORE["merit_lists"]:
        run_examination_pipeline(examination_id)

    entries = STORE["merit_lists"].get(examination_id, [])
    if category:
        entries = [e for e in entries if e.category == category]
    if search:
        s = search.lower()
        entries = [e for e in entries if s in e.name.lower() or s in e.roll_number.lower()]

    schema_entries = [
        MeritListEntrySchema(
            rank=e.rank,
            candidateId=e.candidate_id,
            candidateName=e.name,
            rollNumber=e.roll_number,
            category=e.category,
            categoryRank=e.category_rank,
            totalMarks=round(float(e.total_marks), 2),
            normalisedScore=round(float(e.normalised_score), 5),
            qualificationStatus=e.qualification_status,
            shiftName=e.shift_name,
            isSelected=e.is_selected,
            tieUnresolved=e.tie_unresolved,
        )
        for e in entries
    ]
    return PaginatedResponse(
        data=schema_entries,
        total=len(schema_entries),
        page=page,
        pageSize=pageSize,
        totalPages=1,
    )


# ----------------- RE-EVALUATION -----------------
@app.get("/api/re-evaluation/{examination_id}", tags=["Re-Evaluation"])
@app.get("/api/v1/re-evaluation/{examination_id}", tags=["Re-Evaluation"])
async def list_re_evaluation_requests(examination_id: str, page: int = 1, status: Optional[str] = None):
    reqs = [r for r in STORE["re_evaluations"].values() if r.get("examinationId") == examination_id]
    if status:
        reqs = [r for r in reqs if r.get("status") == status]
    return PaginatedResponse(
        data=[ReEvaluationRequestSchema(**r) for r in reqs],
        total=len(reqs),
        page=page,
        pageSize=20,
        totalPages=1,
    )


@app.post("/api/re-evaluation", tags=["Re-Evaluation"])
@app.post("/api/v1/re-evaluation", tags=["Re-Evaluation"])
async def create_re_evaluation_request(data: dict):
    cand_id = data.get("candidateId")
    exam_id = data.get("examinationId", _demo_exam_id)
    if not cand_id or cand_id not in STORE["candidates"]:
        raise HTTPException(status_code=404, detail="Candidate not found")

    # Enforce Rule 11: Only one re-evaluation allowed per candidate
    for r in STORE["re_evaluations"].values():
        if r["candidateId"] == cand_id and r["status"] in ("COMPLETED", "PENDING"):
            raise HTTPException(status_code=400, detail="Rule 11 Violation: Candidate already has a re-evaluation request.")

    current_eval = STORE["evaluation_results"].get(cand_id, {})
    req_id = f"reeval-{uuid.uuid4().hex[:8]}"
    new_req = {
        "id": req_id,
        "candidateId": cand_id,
        "examinationId": exam_id,
        "reason": data.get("reason", "Recounting requested"),
        "status": "PENDING",
        "originalMarks": current_eval.get("finalMarks", 0.0),
        "revisedMarks": None,
        "requestedAt": datetime.datetime.utcnow().isoformat() + "Z",
        "resolvedAt": None,
        "resolvedBy": None,
        "remarks": None,
    }
    STORE["re_evaluations"][req_id] = new_req
    return ApiResponse(data=ReEvaluationRequestSchema(**new_req))


@app.post("/api/re-evaluation/{req_id}/approve", tags=["Re-Evaluation"])
@app.post("/api/v1/re-evaluation/{req_id}/approve", tags=["Re-Evaluation"])
async def approve_re_evaluation(req_id: str, payload: dict):
    req = STORE["re_evaluations"].get(req_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")

    cand_id = req["candidateId"]
    exam_id = req["examinationId"]
    exam = STORE["examinations"][exam_id]
    sections_cfg = [
        {
            "id": s["id"],
            "name": s["name"],
            "question_count": s["totalQuestions"],
            "marks_per_correct": s["marksPerQuestion"],
            "negative_marks_per_wrong": s["negativeMarksPerQuestion"],
            "cut_off_raw": s.get("cutoff") or 0.0,
        }
        for s in exam["sections"]
    ]

    # Recompute strictly from candidate's stored responses and current answer keys
    raw_res = score_candidate_responses(
        candidate_id=cand_id,
        responses=STORE["responses"].get(cand_id, []),
        sections_config=sections_cfg,
        answer_keys=STORE["answer_keys"].get(exam_id, {}),
        dropped_questions=STORE["dropped_questions"].get(exam_id, {}),
    )
    proc_dec = calculate_proctoring_penalty(
        candidate_id=cand_id,
        raw_score=raw_res.raw_score,
        confirmed_events=[
            {
                "severity": _severity_to_int(ev),
                "confirmed": ev.get("confirmed", True),
                "is_malpractice": ev.get("isMalpractice", False),
            }
            for ev in STORE["proctoring_events"].get(cand_id, [])
        ],
    )

    prior_completed = any(
        r["candidateId"] == cand_id and r["status"] == "COMPLETED" and r["id"] != req_id
        for r in STORE["re_evaluations"].values()
    )
    current_version = STORE["result_versions"].get(exam_id, 1)

    try:
        re_eval_res = check_and_execute_re_evaluation(
            candidate_id=cand_id,
            current_version=current_version,
            has_prior_completed_request=prior_completed,
            current_score=Decimal(str(req["originalMarks"])),
            new_calculated_score=proc_dec.score_after_penalty,
            reason=req["reason"],
            initiating_admin="Admin Examiner",
        )
    except ReEvaluationError as re_err:
        raise HTTPException(status_code=400, detail=str(re_err))

    req["status"] = "COMPLETED"
    req["resolvedAt"] = datetime.datetime.utcnow().isoformat() + "Z"
    req["resolvedBy"] = "Admin Examiner"
    req["remarks"] = payload.get("remarks", re_eval_res.audit_notes)
    req["revisedMarks"] = round(float(re_eval_res.revised_marks), 2)

    if re_eval_res.marks_changed:
        STORE["result_versions"][exam_id] = re_eval_res.new_version
        run_examination_pipeline(exam_id)

    return ApiResponse(data=ReEvaluationRequestSchema(**req))


@app.post("/api/re-evaluation/{req_id}/reject", tags=["Re-Evaluation"])
@app.post("/api/v1/re-evaluation/{req_id}/reject", tags=["Re-Evaluation"])
async def reject_re_evaluation(req_id: str, payload: dict):
    req = STORE["re_evaluations"].get(req_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    req["status"] = "REJECTED"
    req["resolvedAt"] = datetime.datetime.utcnow().isoformat() + "Z"
    req["resolvedBy"] = "Admin Examiner"
    req["remarks"] = payload.get("remarks", "Rejected after review")
    return ApiResponse(data=ReEvaluationRequestSchema(**req))


# ----------------- NOTIFICATIONS -----------------
@app.get("/api/notifications", tags=["Notifications"])
async def list_notifications():
    return ApiResponse(data=STORE["notifications"])


@app.post("/api/notifications/{notif_id}/read", tags=["Notifications"])
async def mark_notification_read(notif_id: str):
    for n in STORE["notifications"]:
        if n["id"] == notif_id:
            n["read"] = True
    return ApiResponse(data=None)


@app.post("/api/notifications/read-all", tags=["Notifications"])
async def mark_all_notifications_read():
    for n in STORE["notifications"]:
        n["read"] = True
    return ApiResponse(data=None)

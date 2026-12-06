"""
Online Exam Proctoring Result Engine Minimal Standard-Library HTTP Server (PS-072).

Uses ONLY Python's built-in `http.server` to serve the minimal HTML5/CSS3/JS UI
(`../minimal-ui`) and delegate all examination processing exclusively to the
deterministic Python engines (`app.cli.run_pipeline_from_dict` and `app.engines`).

Usage:
    cd backend
    python minimal_server.py --port 8090
"""
import argparse
import csv
import io
import json
import urllib.parse
from decimal import Decimal
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from app.cli import run_pipeline_from_dict
from app.engines.challenges import apply_challenges
from app.engines.exceptions import ExamEngineError, ReEvaluationError
from app.engines.proctoring_penalty import calculate_proctoring_penalty
from app.engines.re_evaluation import check_and_execute_re_evaluation
from app.engines.scoring import score_candidate_responses

UI_DIR = Path(__file__).resolve().parent.parent / "minimal-ui"

MINIMAL_STATE: dict[str, Any] = {
    "payload": None,
    "result": None,
    "completed_reevals": set(),
}


def build_sample_payload() -> dict[str, Any]:
    """Builds a self-contained PS-072 sample dataset for demonstration."""
    sections = [
        {
            "id": "sec-quant",
            "name": "Quantitative Aptitude",
            "question_count": 25,
            "marks_per_correct": "2.0",
            "negative_marks_per_wrong": "0.5",
            "max_marks": "50.0",
            "cut_off_pct": "40.0",
        },
        {
            "id": "sec-reason",
            "name": "Logical Reasoning",
            "question_count": 25,
            "marks_per_correct": "2.0",
            "negative_marks_per_wrong": "0.5",
            "max_marks": "50.0",
            "cut_off_pct": "40.0",
        },
    ]
    answer_keys = {f"q-q-{i}": ["A"] for i in range(1, 26)}
    answer_keys.update({f"q-r-{i}": ["B"] for i in range(1, 26)})

    def make_resps(q_ok: int, q_bad: int, r_ok: int, r_bad: int) -> list[dict[str, Any]]:
        out = []
        for i in range(1, 26):
            opt = "A" if i <= q_ok else ("C" if i <= q_ok + q_bad else None)
            out.append({
                "section_id": "sec-quant",
                "question_id": f"q-q-{i}",
                "selected_option": opt,
                "status": "OPTION_SELECTED" if opt else "NOT_ATTEMPTED",
                "is_late": False,
            })
        for i in range(1, 26):
            opt = "B" if i <= r_ok else ("D" if i <= r_ok + r_bad else None)
            out.append({
                "section_id": "sec-reason",
                "question_id": f"q-r-{i}",
                "selected_option": opt,
                "status": "OPTION_SELECTED" if opt else "NOT_ATTEMPTED",
                "is_late": False,
            })
        return out

    return {
        "examination": {"id": "exam-ps072-minimal"},
        "result_version": 1,
        "sections": sections,
        "answer_keys": answer_keys,
        "challenges": [
            {"challenge_id": "ch-1", "question_id": "q-q-25", "decision": "DROP"},
        ],
        "shifts": [
            {"id": "shift-1", "name": "Morning Shift", "date": "2024-11-01", "slot_order": 1},
            {"id": "shift-2", "name": "Evening Shift", "date": "2024-11-01", "slot_order": 2},
        ],
        "candidates": [
            {"id": "c-101", "name": "Aarav Sharma", "roll_number": "ROLL-1001", "category": "GEN", "is_pwd": False, "date_of_birth": "2000-05-15", "shift_id": "shift-1"},
            {"id": "c-102", "name": "Diya Patel", "roll_number": "ROLL-1002", "category": "OBC", "is_pwd": False, "date_of_birth": "2001-08-20", "shift_id": "shift-1"},
            {"id": "c-103", "name": "Rohan Verma", "roll_number": "ROLL-1003", "category": "SC", "is_pwd": True, "date_of_birth": "1999-11-02", "shift_id": "shift-2"},
            {"id": "c-104", "name": "Ananya Iyer", "roll_number": "ROLL-1004", "category": "EWS", "is_pwd": False, "date_of_birth": "2001-01-19", "shift_id": "shift-2"},
            {"id": "c-105", "name": "Vikram Singh", "roll_number": "ROLL-1005", "category": "ST", "is_pwd": False, "date_of_birth": "2000-03-11", "shift_id": "shift-1"},
        ],
        "responses": {
            "c-101": make_resps(22, 2, 23, 1),
            "c-102": make_resps(18, 2, 19, 1),
            "c-103": make_resps(12, 4, 14, 2),
            "c-104": make_resps(20, 3, 21, 2),
            "c-105": make_resps(2, 0, 1, 0),  # Below 10% attempt threshold
        },
        "proctoring_events": {
            "c-102": [{"severity": 5, "confirmed": True, "is_malpractice": False}],
        },
        "vacancies": 4,
        "category_vacancies": {"GEN": 2, "OBC": 1, "SC": 1, "ST": 1, "EWS": 1},
    }


def process_reevaluation_request(candidate_id: str, reason: str) -> dict[str, Any]:
    """Executes Rule-11-compliant re-evaluation on the currently loaded dataset."""
    payload = MINIMAL_STATE["payload"]
    result = MINIMAL_STATE["result"]
    if not payload or not result:
        raise ValueError("No processed examination in memory. Run the evaluation pipeline first.")

    cand_entry = next((c for c in result["candidate_results"] if c["candidate_id"] == candidate_id), None)
    if not cand_entry:
        raise KeyError(f"Candidate '{candidate_id}' not found in processed results.")

    effective_answer_keys, dropped_questions, _audit = apply_challenges(
        payload["answer_keys"], payload.get("challenges", [])
    )
    raw_res = score_candidate_responses(
        candidate_id=candidate_id,
        responses=payload.get("responses", {}).get(candidate_id, []),
        sections_config=payload["sections"],
        answer_keys=effective_answer_keys,
        dropped_questions=dropped_questions,
    )
    proc_dec = calculate_proctoring_penalty(
        candidate_id=candidate_id,
        raw_score=raw_res.raw_score,
        confirmed_events=payload.get("proctoring_events", {}).get(candidate_id, []),
    )

    current_version = int(payload.get("result_version", 1))
    re_eval = check_and_execute_re_evaluation(
        candidate_id=candidate_id,
        current_version=current_version,
        has_prior_completed_request=(candidate_id in MINIMAL_STATE["completed_reevals"]),
        current_score=Decimal(str(cand_entry["score_after_penalty"])),
        new_calculated_score=proc_dec.score_after_penalty,
        reason=reason,
        initiating_admin="Minimal UI Operator",
    )

    MINIMAL_STATE["completed_reevals"].add(candidate_id)
    payload["result_version"] = re_eval.new_version
    updated_results = run_pipeline_from_dict(payload)
    MINIMAL_STATE["result"] = updated_results

    return {
        "re_evaluation": {
            "candidate_id": re_eval.candidate_id,
            "original_marks": f"{re_eval.original_marks:.2f}",
            "revised_marks": f"{re_eval.revised_marks:.2f}",
            "marks_changed": re_eval.marks_changed,
            "new_version": re_eval.new_version,
            "audit_notes": re_eval.audit_notes,
        },
        "updated_results": updated_results,
    }


def _to_csv_bytes(rows: list[dict[str, Any]], fieldnames: list[str]) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        clean = dict(row)
        if "failure_reasons" in clean and isinstance(clean["failure_reasons"], list):
            clean["failure_reasons"] = "; ".join(clean["failure_reasons"])
        writer.writerow({k: clean.get(k, "") for k in fieldnames})
    return buf.getvalue().encode("utf-8")


class MinimalResultEngineHandler(BaseHTTPRequestHandler):
    """Lightweight stdlib HTTP handler for static minimal UI and backend endpoints."""

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send_json(self, status: int, data: Any) -> None:
        body = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, content_type: str) -> None:
        if not path.exists():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        body = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            self._send_file(UI_DIR / "index.html", "text/html; charset=utf-8")
        elif path == "/styles.css":
            self._send_file(UI_DIR / "styles.css", "text/css; charset=utf-8")
        elif path == "/app.js":
            self._send_file(UI_DIR / "app.js", "application/javascript; charset=utf-8")
        elif path == "/api/minimal/health":
            self._send_json(HTTPStatus.OK, {"status": "healthy", "mode": "minimal-stdlib"})
        elif path == "/api/minimal/sample":
            self._send_json(HTTPStatus.OK, build_sample_payload())
        elif path == "/api/minimal/export":
            result = MINIMAL_STATE["result"]
            if not result:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "No results available to export."})
                return
            qs = urllib.parse.parse_qs(parsed.query)
            fmt = qs.get("format", ["json"])[0]
            if fmt == "csv":
                fields = [
                    "candidate_id", "roll_number", "raw_score", "proctoring_penalty_marks",
                    "score_after_penalty", "normalised_score", "qualification_status", "failure_reasons",
                ]
                data = _to_csv_bytes(result["candidate_results"], fields)
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="candidate_results.csv"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif fmt == "merit_csv":
                fields = [
                    "rank", "category_rank", "candidate_id", "name", "roll_number", "category",
                    "raw_score", "normalised_score", "qualification_status", "is_selected",
                    "allocated_under_gen", "tie_unresolved",
                ]
                data = _to_csv_bytes(result["merit_list"], fields)
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="merit_list.csv"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            else:
                body = json.dumps(result, indent=2).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="results.json"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        else:
            self.send_error(HTTPStatus.NOT_FOUND, "Endpoint not found")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/minimal/process":
            try:
                payload = self._read_json_body()
                MINIMAL_STATE["payload"] = payload
                MINIMAL_STATE["completed_reevals"] = set()
                result = run_pipeline_from_dict(payload)
                MINIMAL_STATE["result"] = result
                self._send_json(HTTPStatus.OK, result)
            except (KeyError, ValueError, json.JSONDecodeError, ExamEngineError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        elif path == "/api/minimal/re-evaluate":
            try:
                body = self._read_json_body()
                out = process_reevaluation_request(
                    candidate_id=str(body.get("candidate_id", "")).strip(),
                    reason=str(body.get("reason", "Verification requested")).strip(),
                )
                self._send_json(HTTPStatus.OK, out)
            except (KeyError, ValueError, ReEvaluationError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        else:
            self.send_error(HTTPStatus.NOT_FOUND, "Endpoint not found")


def main() -> None:
    parser = argparse.ArgumentParser(description="Online Exam Proctoring Result Engine Minimal Stdlib HTTP Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8090)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), MinimalResultEngineHandler)
    print(f"[PS-072 Minimal Server] Listening on http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()

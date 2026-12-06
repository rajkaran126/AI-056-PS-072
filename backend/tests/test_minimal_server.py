"""
Automated integration tests for the Minimal HTML/CSS/Vanilla-JS + Python stdlib HTTP server.
"""
import http.client
import json
import threading
from http.server import ThreadingHTTPServer

from minimal_server import MinimalResultEngineHandler, MINIMAL_STATE


def _start_test_server():
    MINIMAL_STATE["payload"] = None
    MINIMAL_STATE["result"] = None
    MINIMAL_STATE["completed_reevals"] = set()
    server = ThreadingHTTPServer(("127.0.0.1", 0), MinimalResultEngineHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def test_minimal_ui_static_assets_served():
    server, port = _start_test_server()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        for path, expected_ct in [
            ("/", "text/html"),
            ("/styles.css", "text/css"),
            ("/app.js", "application/javascript"),
        ]:
            conn.request("GET", path)
            resp = conn.getresponse()
            body = resp.read()
            assert resp.status == 200
            assert expected_ct in resp.getheader("Content-Type", "")
            assert len(body) > 100
    finally:
        server.shutdown()


def test_minimal_process_reevaluate_and_export():
    server, port = _start_test_server()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)

        # 1. Fetch sample payload
        conn.request("GET", "/api/minimal/sample")
        r_sample = conn.getresponse()
        sample = json.loads(r_sample.read().decode("utf-8"))
        assert r_sample.status == 200
        assert len(sample["candidates"]) == 5

        # 2. Process via Python backend
        conn.request(
            "POST",
            "/api/minimal/process",
            body=json.dumps(sample),
            headers={"Content-Type": "application/json"},
        )
        r_proc = conn.getresponse()
        proc_data = json.loads(r_proc.read().decode("utf-8"))
        assert r_proc.status == 200
        assert len(proc_data["candidate_results"]) == 5
        assert len(proc_data["shift_statistics"]) == 2
        assert "GEN" in proc_data["category_cutoffs"]

        # 3. Process first re-evaluation (allowed)
        conn.request(
            "POST",
            "/api/minimal/re-evaluate",
            body=json.dumps({"candidate_id": "c-102", "reason": "Check penalty"}),
            headers={"Content-Type": "application/json"},
        )
        r_re1 = conn.getresponse()
        re1_data = json.loads(r_re1.read().decode("utf-8"))
        assert r_re1.status == 200
        assert re1_data["re_evaluation"]["new_version"] == 2

        # 4. Duplicate re-evaluation (Rule 11 must reject)
        conn.request(
            "POST",
            "/api/minimal/re-evaluate",
            body=json.dumps({"candidate_id": "c-102", "reason": "Second attempt"}),
            headers={"Content-Type": "application/json"},
        )
        r_re2 = conn.getresponse()
        re2_data = json.loads(r_re2.read().decode("utf-8"))
        assert r_re2.status == 400
        assert "Rule 11" in re2_data["error"]

        # 5. Export JSON and CSV
        conn.request("GET", "/api/minimal/export?format=json")
        r_json = conn.getresponse()
        assert r_json.status == 200
        assert json.loads(r_json.read().decode("utf-8"))["result_version"] == 2

        conn.request("GET", "/api/minimal/export?format=csv")
        r_csv = conn.getresponse()
        csv_text = r_csv.read().decode("utf-8")
        assert r_csv.status == 200
        assert "candidate_id,roll_number,raw_score" in csv_text
    finally:
        server.shutdown()

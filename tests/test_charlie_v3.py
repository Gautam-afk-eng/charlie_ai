"""Verification test suite for CHARLIE AI modules, HTTP APIs, and DB isolation."""

import base64
import io
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import wave
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import adaptive_interviewer
import anomaly_engine
import answer_evaluator
import interview_report
import interview_state
import jd_scanner
import object_detector
import ollama_client
import person_tracker
import resume_parser
import server
import skill_matcher


class _FakeBoxes:
    def __init__(self, rows):
        class _Arr:
            def __init__(self, vals):
                self._vals = vals

            def tolist(self):
                return list(self._vals)

        self.cls = _Arr([r[0] for r in rows])
        self.conf = _Arr([r[1] for r in rows])
        self.xyxy = _Arr([r[2] for r in rows])
        self.id = _Arr([r[3] for r in rows])


class _FakeYoloResult:
    def __init__(self, rows):
        self.boxes = _FakeBoxes(rows)


class CharlieV3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls._orig_db_path = server.DB_PATH
        server.DB_PATH = Path(cls._tmpdir.name) / "test_charlie.db"
        server.init_db()

    @classmethod
    def tearDownClass(cls):
        server.DB_PATH = cls._orig_db_path
        cls._tmpdir.cleanup()

    def test_resume_jd_parse_and_match(self):
        res_txt = (
            "Alice Dev\nalice@example.com\n+91 9876543210\n"
            "B.Tech CSE, 2026\n"
            "Skills: Python, FastAPI, Machine Learning, NLP, Docker\n"
            "Project: OCR Pipeline - Built document scanner using Python and OpenCV\n"
        )
        jd_txt = (
            "AI / ML Engineer\n"
            "Required: Python, Machine Learning, NLP, RAG, Kubernetes\n"
            "Preferred: Docker\n"
        )
        with patch.object(ollama_client.ollama_client, "generate_json", return_value=(None, 1)):
            res_out = resume_parser.parse_resume_document(raw_text=res_txt)
            self.assertTrue(res_out["ok"])
            self.assertIn("Python", res_out["parsed"]["programmingLanguages"])

            jd_out = jd_scanner.scan_jd_document(raw_text=jd_txt)
            self.assertTrue(jd_out["ok"])
            self.assertIn("RAG", jd_out["parsed"]["requiredSkills"])

            match = skill_matcher.match_resume_to_jd(res_out["parsed"], jd_out["parsed"])
            self.assertIn("Python", match["matchingSkills"])
            self.assertIn("RAG", match["missingSkills"])
            self.assertIn("not verified interview proficiency", match["scoreExplanation"])

    def test_unreadable_binary_pdf_rejected_cleanly(self):
        res = resume_parser.parse_resume_document(file_bytes=b"%PDF-1.4\x00\xff\xfe", filename="broken.pdf")
        self.assertFalse(res["ok"])
        self.assertEqual(res["extractionMethod"], "pdf_unavailable_or_unreadable")

    def test_multi_jd_matching_and_session(self):
        res_txt = (
            "Alice Dev\nalice@example.com\n"
            "Skills: Python, FastAPI, Machine Learning, React, Docker\n"
            "Project: RAG Assistant - Built FastAPI + Python + Docker search service\n"
        )
        with patch.object(ollama_client.ollama_client, "generate_json", return_value=(None, 1)):
            jd1 = jd_scanner.scan_jd_document(raw_text="AI Engineer\nRequired: Python, Machine Learning, RAG\n")
            jd2 = jd_scanner.scan_jd_document(raw_text="Backend Developer\nRequired: Python, FastAPI, Docker, PostgreSQL\n")
            jd3 = jd_scanner.scan_jd_document(raw_text="Frontend Engineer\nRequired: React, TypeScript, CSS\n")
            res_parsed = resume_parser.parse_resume_document(raw_text=res_txt)["parsed"]
            multi = skill_matcher.match_resume_to_multiple_jds(res_parsed, [jd1["parsed"], jd2["parsed"], jd3["parsed"]])

        self.assertEqual(multi["jdCount"], 3)
        self.assertEqual(len(multi["perJdMatches"]), 3)
        self.assertIn("Python", multi["coreSharedRequirements"])
        self.assertIn("matchingSkills", multi)
        self.assertIn("overallRelevanceScore", multi)

        sid = "test_multi_jd_sess"
        start = adaptive_interviewer.start_adaptive_session(
            session_id=sid,
            user_id="usr_alice",
            candidate_name="Alice",
            candidate_email="alice@example.com",
            role="AI / ML Engineer",
            jd_data=jd1["parsed"],
            jd_list=[jd1["parsed"], jd2["parsed"], jd3["parsed"]],
            match_data=multi,
            resume_data=res_parsed,
        )
        self.assertTrue(start["ok"])
        sess = interview_state.session_store.get(sid)
        self.assertEqual(len(sess.jd_list), 3)
        interview_state.session_store.delete(sid)

    def test_adaptive_never_give_up_recovery_and_report(self):
        sid = "test_sess_recovery"
        with (
            patch.object(ollama_client.ollama_client, "generate_json", return_value=(None, 1)),
            patch.object(ollama_client.ollama_client, "generate", return_value=(None, 1)),
        ):
            start = adaptive_interviewer.start_adaptive_session(
                session_id=sid,
                user_id="usr_alice",
                candidate_name="Alice",
                candidate_email="alice@example.com",
                role="AI / ML Engineer",
                difficulty="Adaptive",
                max_questions=3,
                max_recovery_attempts=3,
                silence_threshold_ms=2000,
                monitoring_consent=True,
                resume_data={"technicalSkills": ["Python", "Machine Learning"], "projects": [{"title": "Classifier", "description": "Built ML pipeline"}]},
                jd_data={"jobTitle": "AI / ML Engineer", "requiredSkills": ["Python", "Machine Learning"]},
                match_data={"matchingSkills": ["Python", "Machine Learning"], "skillGaps": ["RAG"]},
                portfolio_data={},
            )
            self.assertEqual(start["state"], "GREETING")
            self.assertEqual(start["currentRound"], 0)
            self.assertEqual(start["roundLabel"], "Warm-Up")

            # Warm-up prompts stay unscored in GREETING before smoothly starting Round 1
            w1 = adaptive_interviewer.process_adaptive_turn(sid, action="answer", transcript="Doing great today!")
            self.assertEqual(w1["state"], "GREETING")
            self.assertEqual(w1["currentRound"], 0)
            w2 = adaptive_interviewer.process_adaptive_turn(sid, action="answer", transcript="It's been a productive day.")
            self.assertEqual(w2["state"], "GREETING")
            t1 = adaptive_interviewer.process_adaptive_turn(sid, action="answer", transcript="Yes, I am ready!")
            self.assertEqual(t1["state"], "MAIN_QUESTION")
            self.assertEqual(t1["currentRound"], 1)
            self.assertIn("Round 1", t1["roundLabel"])

            t3 = adaptive_interviewer.process_adaptive_turn(sid, action="answer", transcript="I am not sure")
            self.assertIn(t3["state"], ("FOLLOW_UP", "HINT", "SCENARIO"))

            t4 = adaptive_interviewer.process_adaptive_turn(
                sid,
                action="answer",
                transcript="Because training accuracy improves while validation loss increases when memorizing noise, so regularization and cross-validation help.",
            )
            self.assertEqual(t4["state"], "REASSESSMENT")

            anomaly_engine.anomaly_engine.record_system_event(sid, "tab_switch", "Window focus lost")
            sess = interview_state.session_store.get(sid)
            rep = interview_report.build_final_interview_report(sess, ended_early=True, include_llm_summary=False)
            self.assertEqual(rep["userId"], "usr_alice")
            self.assertEqual(len(rep["monitoringEvents"]), 1)
            self.assertIn("monitoringSummary", rep["evaluation"])
            self.assertGreater(rep["overallScore"], 0)
            anomaly_engine.anomaly_engine.clear(sid)
            interview_state.session_store.delete(sid)

    def test_multi_domain_roles_and_three_round_progression(self):
        with (
            patch.object(ollama_client.ollama_client, "generate_json", return_value=(None, 1)),
            patch.object(ollama_client.ollama_client, "generate", return_value=(None, 1)),
        ):
            for role, expected_kw in (
                ("Cybersecurity Analyst (SOC / Blue Team)", "SIEM"),
                ("Embedded Systems Engineer", "Interrupt"),
                ("VLSI / Digital Design Engineer", "Static Timing"),
            ):
                sid = f"role_test_{abs(hash(role))}"
                adaptive_interviewer.start_adaptive_session(
                    session_id=sid,
                    user_id="usr_domain",
                    candidate_name="Alex",
                    candidate_email="alex@example.com",
                    role=role,
                    questions_per_round=1,
                    warmup_count=2,
                )
                # Warm-up (2 prompts -> Round 1)
                adaptive_interviewer.process_adaptive_turn(sid, action="answer", transcript="I'm doing good!")
                r1 = adaptive_interviewer.process_adaptive_turn(sid, action="answer", transcript="Ready to begin.")
                self.assertEqual(r1["currentRound"], 1)
                self.assertIn("Round 1", r1["roundLabel"])

                # Complete Round 1 -> Round 2 (Domain Technical)
                r2 = adaptive_interviewer.process_adaptive_turn(
                    sid,
                    action="answer",
                    transcript="I prioritize critical tasks based on impact and communicate trade-offs clearly with stakeholders.",
                )
                self.assertEqual(r2["currentRound"], 2)
                self.assertIn("Round 2", r2["roundLabel"])
                self.assertIn(expected_kw.lower(), r2["currentQuestion"]["originalQuestion"].lower())

                # Round 2 well-answered -> triggers 1 Round 2 practical scenario follow-up, then advances to Round 3
                r2_sc = adaptive_interviewer.process_adaptive_turn(
                    sid,
                    action="answer",
                    transcript="Because I isolate logs, check timing/interrupt latency, verify thresholds, and test edge cases thoroughly.",
                )
                self.assertEqual(r2_sc["currentRound"], 2)
                self.assertEqual(r2_sc["state"], "SCENARIO")

                r3 = adaptive_interviewer.process_adaptive_turn(
                    sid,
                    action="answer",
                    transcript="First I reproduce the fault under load, inspect telemetry and logs, apply a targeted fix, and verify regression tests.",
                )
                self.assertEqual(r3["currentRound"], 3)
                self.assertIn("Round 3", r3["roundLabel"])
                self.assertIn("questions for us", r3["currentQuestion"]["originalQuestion"].lower())

                fin = adaptive_interviewer.process_adaptive_turn(
                    sid, action="answer", transcript="What does the onboarding roadmap look like for the first 90 days?"
                )
                self.assertEqual(fin["state"], "COMPLETED")
                sess = interview_state.session_store.get(sid)
                rep = interview_report.build_final_interview_report(sess, ended_early=False, include_llm_summary=False)
                self.assertEqual(len(rep["transcripts"]), 3)
                self.assertIn("Round 1", rep["transcripts"][0]["round"])
                self.assertIn("Round 2", rep["transcripts"][1]["round"])
                self.assertIn("Round 3", rep["transcripts"][2]["round"])
                interview_state.session_store.delete(sid)

    def test_vision_person_tracker_objects_and_per_call_laptop_flag(self):
        pt = person_tracker.PersonTracker(confirm_frames=2)
        od = object_detector.ProhibitedObjectDetector(conf_threshold=0.4, cooldown_sec=10.0, allow_primary_laptop=True)
        ae = anomaly_engine.AnomalyEngine()
        sid = "vis_test"

        r1 = _FakeYoloResult([(0, 0.9, [50, 50, 200, 300], 1), (63, 0.85, [10, 200, 120, 350], 2)])
        p1 = pt.evaluate(sid, r1, 640, 480)
        o1 = od.detect(sid, r1, 640, 480)
        a1 = ae.process_frame_observation(sid, p1, o1)
        self.assertEqual(p1["confirmedState"], "ONE_PERSON")
        self.assertEqual(len(o1["objects"]), 0)
        self.assertEqual(a1["anomalyLevel"], "Normal")

        # Per-call override does not mutate od.allow_primary_laptop
        o_disallowed = od.detect("vis_test_2", r1, 640, 480, allow_primary_laptop=False)
        self.assertEqual(len(o_disallowed["objects"]), 1)
        self.assertTrue(od.allow_primary_laptop)

        empty = _FakeYoloResult([])
        pt.evaluate(sid, empty, 640, 480)
        p2 = pt.evaluate(sid, empty, 640, 480)
        self.assertEqual(p2["confirmedState"], "ZERO_PEOPLE")

        phone = _FakeYoloResult([(0, 0.9, [50, 50, 200, 300], 1), (67, 0.82, [220, 220, 280, 320], 3)])
        o2 = od.detect(sid, phone, 640, 480)
        o3 = od.detect(sid, phone, 640, 480)
        self.assertEqual(len(o2["newAlerts"]), 1)
        self.assertEqual(len(o3["newAlerts"]), 0)

    def test_audio_wav_decode_and_vad(self):
        import numpy as np
        import audio_stream

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(np.zeros(3200, dtype=np.int16).tobytes())
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        pcm, sr = audio_stream.decode_wav_base64(b64)
        self.assertEqual(sr, 16000)
        self.assertEqual(len(pcm), 3200)
        vad = audio_stream.detect_voice_activity(pcm, 16000)
        self.assertFalse(vad["isSpeech"])

    def test_db_schema_compatibility_preserved(self):
        server.init_db()
        conn = server.get_conn()
        try:
            cols_u = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
            cols_i = {r[1] for r in conn.execute("PRAGMA table_info(interviews)").fetchall()}
            self.assertIn("analysis_json", cols_u)
            self.assertIn("evaluation_json", cols_i)
            self.assertIn("transcripts_json", cols_i)
        finally:
            conn.close()

    def test_http_endpoints_and_static_security(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.CharlieHandler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()

        def req(path, method="GET", body=None, raw_bytes=None):
            data = raw_bytes if raw_bytes is not None else (json.dumps(body).encode("utf-8") if body is not None else None)
            headers = {"Content-Type": "application/json"} if data is not None else {}
            r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers=headers)
            try:
                with urllib.request.urlopen(r, timeout=20) as resp:
                    return resp.status, resp.read().decode("utf-8", errors="replace")
            except urllib.error.HTTPError as err:
                return err.code, err.read().decode("utf-8", errors="replace")

        try:
            # Static allowlist enforcement
            st_root, _ = req("/")
            st_js, _ = req("/user_v3.js")
            st_py, _ = req("/server.py")
            st_db, _ = req("/charlie_ai.db")
            st_git, _ = req("/.git/config")
            self.assertEqual(st_root, 200)
            self.assertEqual(st_js, 200)
            self.assertEqual(st_py, 404)
            self.assertEqual(st_db, 404)
            self.assertEqual(st_git, 404)

            # Malformed JSON returns 400
            st_bad, _ = req("/api/users/upsert", method="POST", raw_bytes=b"{not json")
            self.assertEqual(st_bad, 400)

            with (
                patch.object(ollama_client.ollama_client, "resolve_model", return_value=(False, "llama3.2:latest")),
                patch.object(ollama_client.ollama_client, "generate_json", return_value=(None, 1)),
                patch.object(ollama_client.ollama_client, "generate", return_value=(None, 1)),
            ):
                st_cap, cap_raw = req("/api/system/capabilities")
                self.assertEqual(st_cap, 200)
                self.assertIn("speech", json.loads(cap_raw))

                st_u, _ = req("/api/users/upsert", method="POST", body={"id": "usr_http_1", "name": "HTTP Tester"})
                self.assertEqual(st_u, 200)

                st_start, start_raw = req(
                    "/api/adaptive/start",
                    method="POST",
                    body={"sessionId": "http_sess_1", "userId": "usr_http_1", "candidateName": "HTTP Tester", "role": "AI / ML Engineer"},
                )
                self.assertEqual(st_start, 200)
                self.assertEqual(json.loads(start_raw)["state"], "GREETING")

                st_t1, t1_raw = req("/api/adaptive/turn", method="POST", body={"sessionId": "http_sess_1", "action": "answer", "transcript": "Doing great today!"})
                self.assertEqual(st_t1, 200)
                self.assertEqual(json.loads(t1_raw)["state"], "GREETING")

                st_t2, t2_raw = req("/api/adaptive/turn", method="POST", body={"sessionId": "http_sess_1", "action": "skip"})
                self.assertEqual(st_t2, 200)
                self.assertEqual(json.loads(t2_raw)["state"], "MAIN_QUESTION")

                st_fin, fin_raw = req("/api/adaptive/finish", method="POST", body={"sessionId": "http_sess_1", "endedEarly": True, "durationSec": 12})
                self.assertEqual(st_fin, 200)
                self.assertEqual(json.loads(fin_raw)["report"]["sessionId"], "http_sess_1")

                st_iv, iv_raw = req("/api/interviews/http_sess_1")
                self.assertEqual(st_iv, 200)
                self.assertEqual(json.loads(iv_raw)["interview"]["id"], "http_sess_1")

                st_ov, ov_raw = req("/api/admin/overview")
                self.assertEqual(st_ov, 200)
                self.assertGreaterEqual(json.loads(ov_raw)["totalInterviews"], 1)

                st_del, _ = req("/api/interviews/http_sess_1", method="DELETE")
                self.assertEqual(st_del, 200)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()

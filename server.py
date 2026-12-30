"""Local HTTP + SQLite backend server for CHARLIE AI Interview Coach.

Provides:
- Static frontend serving (/ -> charlie(6).html)
- CORS-free /ollama/* proxy to local Ollama (http://127.0.0.1:11434)
- SQLite persistence (charlie_ai.db) for users, portfolios, transcripts, and evaluations

Usage:
    python server.py
Then open http://127.0.0.1:8000 in Chrome or Edge.
"""

from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse
import base64
import importlib.util
import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.request

PORT = int(os.environ.get("CHARLIE_PORT", "8000"))
OLLAMA_UPSTREAM = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
ROOT_DIR = Path(__file__).resolve().parent
DB_PATH = ROOT_DIR / "charlie_ai.db"
DB_LOCK = threading.Lock()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    phone TEXT DEFAULT '',
                    avatar_url TEXT DEFAULT '',
                    education TEXT DEFAULT '',
                    career_interests TEXT DEFAULT '',
                    resume_url TEXT DEFAULT '',
                    portfolio_url TEXT DEFAULT '',
                    portfolio_status TEXT DEFAULT 'Not Provided',
                    resume_text TEXT DEFAULT '',
                    jd_text TEXT DEFAULT '',
                    analysis_json TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS interviews (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    mode TEXT DEFAULT 'all',
                    modulation TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'Incomplete',
                    started_at TEXT NOT NULL,
                    ended_at TEXT DEFAULT '',
                    duration_sec INTEGER DEFAULT 0,
                    questions_asked INTEGER DEFAULT 0,
                    overall_score INTEGER DEFAULT 0,
                    rounds_json TEXT DEFAULT '{}',
                    evaluation_json TEXT DEFAULT '{}',
                    transcripts_json TEXT DEFAULT '[]',
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_interviews_user ON interviews(user_id, started_at DESC);
                """
            )
            conn.commit()
        finally:
            conn.close()


def safe_json_loads(raw: str, default):
    try:
        return json.loads(raw) if raw else default
    except Exception:
        return default


def serialize_user(row: sqlite3.Row) -> dict:
    analysis = safe_json_loads(row["analysis_json"], {})
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "phone": row["phone"] or "",
        "avatarUrl": row["avatar_url"] or "",
        "education": row["education"] or "",
        "careerInterests": row["career_interests"] or "",
        "resumeUrl": row["resume_url"] or "",
        "portfolioUrl": row["portfolio_url"] or "",
        "portfolioStatus": row["portfolio_status"] or "Not Provided",
        "resumeText": row["resume_text"] or "",
        "jdText": row["jd_text"] or "",
        "analysis": analysis,
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def serialize_interview(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "userId": row["user_id"],
        "role": row["role"],
        "mode": row["mode"] or "all",
        "modulation": row["modulation"] or "",
        "status": row["status"],
        "startedAt": row["started_at"],
        "endedAt": row["ended_at"] or "",
        "durationSec": row["duration_sec"] or 0,
        "questionsAsked": row["questions_asked"] or 0,
        "overallScore": row["overall_score"] or 0,
        "rounds": safe_json_loads(row["rounds_json"], {}),
        "evaluation": safe_json_loads(row["evaluation_json"], {}),
        "transcripts": safe_json_loads(row["transcripts_json"], []),
    }


class CharlieHandler(SimpleHTTPRequestHandler):
    """Serve CHARLIE AI frontend, Ollama proxy, and SQLite admin/user APIs."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT_DIR), **kwargs)

    def _send_json(self, status: int, payload) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError as exc:
            raise ValueError("Invalid Content-Length header") from exc
        if length <= 0:
            return {}
        if length > 25 * 1024 * 1024:
            raise ValueError("Request payload too large (max 25 MB)")
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        if not raw.strip():
            return {}
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("JSON request body must be an object")
        return data

    def _read_json_safe(self) -> dict | None:
        try:
            return self._read_json_body()
        except (json.JSONDecodeError, ValueError) as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
            return None

    def _cleanup_session_engines(self, session_id: str) -> None:
        if not session_id:
            return
        for mod_name, attr in (
            ("person_tracker", "person_tracker"),
            ("object_detector", "object_detector"),
            ("anomaly_engine", "anomaly_engine"),
            ("audio_stream", "audio_buffer"),
        ):
            try:
                mod = __import__(mod_name)
                obj = getattr(mod, attr)
                if hasattr(obj, "reset"):
                    obj.reset(session_id)
                elif hasattr(obj, "clear"):
                    obj.clear(session_id)
            except Exception:
                pass

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/", "/index.html", "/charlie(6).html"):
            self.path = "/charlie(6).html"
            return super().do_GET()
        if path == "/user_v3.js":
            return super().do_GET()
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if path.startswith("/ollama/"):
            return self._proxy_ollama("GET")
        if path == "/api/system/capabilities":
            return self._handle_system_capabilities()
        if path == "/api/speech/benchmark":
            return self._handle_speech_benchmark()
        if path.startswith("/api/adaptive/state/"):
            session_id = unquote(path[len("/api/adaptive/state/"):].strip("/"))
            return self._handle_adaptive_state(session_id)
        if path == "/api/admin/overview":
            return self._handle_admin_overview()
        if path == "/api/users":
            return self._handle_list_users()
        if path.startswith("/api/users/"):
            user_id = unquote(path[len("/api/users/"):].strip("/"))
            return self._handle_get_user(user_id)
        if path.startswith("/api/interviews/"):
            session_id = unquote(path[len("/api/interviews/"):].strip("/"))
            return self._handle_get_interview(session_id)
        if path == "/api/interviews":
            return self._handle_list_interviews()
        return self._send_json(404, {"error": "Not Found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/ollama/"):
            return self._proxy_ollama("POST")
        if path == "/api/documents/parse-resume":
            return self._handle_parse_resume()
        if path == "/api/documents/scan-jd":
            return self._handle_scan_jd()
        if path == "/api/documents/match":
            return self._handle_match_documents()
        if path == "/api/speech/transcribe":
            return self._handle_speech_transcribe()
        if path == "/api/speech/clear":
            return self._handle_speech_clear()
        if path == "/api/vision/analyze-frame":
            return self._handle_vision_analyze()
        if path == "/api/vision/event":
            return self._handle_vision_event()
        if path == "/api/adaptive/start":
            return self._handle_adaptive_start()
        if path == "/api/adaptive/turn":
            return self._handle_adaptive_turn()
        if path == "/api/adaptive/finish":
            return self._handle_adaptive_finish()
        if path == "/api/users/upsert":
            return self._handle_upsert_user()
        if path == "/api/interviews":
            return self._handle_create_interview()
        self._send_json(404, {"error": "Not Found"})

    def do_PATCH(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/interviews/"):
            session_id = unquote(path[len("/api/interviews/"):].strip("/"))
            return self._handle_update_interview(session_id)
        self._send_json(404, {"error": "Not Found"})

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/interviews/"):
            session_id = unquote(path[len("/api/interviews/"):].strip("/"))
            self._cleanup_session_engines(session_id)
            with DB_LOCK:
                conn = get_conn()
                try:
                    conn.execute("DELETE FROM interviews WHERE id = ?", (session_id,))
                    conn.commit()
                finally:
                    conn.close()
            return self._send_json(200, {"deleted": session_id})
        self._send_json(404, {"error": "Not Found"})

    def do_OPTIONS(self):
        if self.path.startswith("/ollama/") or self.path.startswith("/api/"):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
            return
        self.send_error(404, "Not Found")

    # ---------------- CHARLIE USER / AI / CV / SPEECH HANDLERS ----------------

    def _merge_user_analysis(
        self,
        user_id: str,
        analysis_updates: dict,
        *,
        resume_text: str | None = None,
        jd_text: str | None = None,
        portfolio_status: str | None = None,
    ) -> None:
        if not user_id:
            return
        now = utc_now_iso()
        with DB_LOCK:
            conn = get_conn()
            try:
                row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
                if not row:
                    return
                cur_analysis = safe_json_loads(row["analysis_json"], {})
                cur_analysis.update(analysis_updates or {})
                conn.execute(
                    """
                    UPDATE users SET
                        resume_text = COALESCE(?, resume_text),
                        jd_text = COALESCE(?, jd_text),
                        portfolio_status = COALESCE(?, portfolio_status),
                        analysis_json = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        resume_text,
                        jd_text,
                        portfolio_status,
                        json.dumps(cur_analysis),
                        now,
                        user_id,
                    ),
                )
                conn.commit()
            finally:
                conn.close()

    def _save_interview_record(
        self,
        *,
        session_id: str,
        user_id: str,
        candidate_name: str,
        candidate_email: str,
        role: str,
        mode: str,
        modulation: str,
        status: str,
        started_at: str,
        ended_at: str,
        duration_sec: int,
        questions_asked: int,
        overall_score: int,
        rounds: dict,
        evaluation: dict,
        transcripts: list,
    ) -> None:
        now = utc_now_iso()
        with DB_LOCK:
            conn = get_conn()
            try:
                if not conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone():
                    conn.execute(
                        "INSERT INTO users (id, name, email, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                        (user_id, candidate_name or user_id, candidate_email or f"{user_id}@charlie.local", now, now),
                    )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO interviews (
                        id, user_id, role, mode, modulation, status, started_at, ended_at,
                        duration_sec, questions_asked, overall_score, rounds_json, evaluation_json, transcripts_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        user_id,
                        role,
                        mode,
                        modulation,
                        status,
                        started_at or now,
                        ended_at,
                        int(duration_sec or 0),
                        int(questions_asked or 0),
                        int(overall_score or 0),
                        json.dumps(rounds or {}),
                        json.dumps(evaluation or {}),
                        json.dumps(transcripts or []),
                    ),
                )
                conn.commit()
            finally:
                conn.close()

    def _handle_system_capabilities(self):
        from ollama_client import ollama_client

        ollama_ok, ollama_model = ollama_client.resolve_model()
        speech_info = {"available": False}
        vision_info = {"available": False}
        try:
            from speech_engine import speech_engine
            speech_info = speech_engine.availability()
        except Exception as exc:
            speech_info = {"available": False, "error": str(exc)}
        try:
            from vision_engine import vision_engine
            vision_info = vision_engine.availability()
        except Exception as exc:
            vision_info = {"available": False, "error": str(exc)}

        docs = {}
        for mod_name in ("pypdf", "docx", "rapidocr", "rapidocr_onnxruntime", "easyocr", "pytesseract", "pymupdf", "fitz", "silero_vad", "webrtcvad"):
            try:
                docs[mod_name] = importlib.util.find_spec(mod_name) is not None
            except Exception:
                docs[mod_name] = False
        docs["fitz"] = docs.get("pymupdf", False) or docs.get("fitz", False)

        return self._send_json(
            200,
            {
                "ollama": {"available": ollama_ok, "model": ollama_model, "host": OLLAMA_UPSTREAM},
                "speech": speech_info,
                "vision": vision_info,
                "packages": docs,
            },
        )

    def _handle_parse_resume(self):
        body = self._read_json_safe()
        if body is None:
            return
        try:
            file_b64 = body.get("fileBase64") or ""
            file_bytes = base64.b64decode(file_b64.split(",")[-1]) if file_b64 else None
            from resume_parser import parse_resume_document

            res = parse_resume_document(
                file_bytes=file_bytes,
                filename=body.get("fileName") or "",
                raw_text=body.get("rawText") or "",
            )
            if res.get("ok") and body.get("userId"):
                uid = body["userId"].strip()
                parsed = res.get("parsed") or {}
                existing_status = None
                with DB_LOCK:
                    conn = get_conn()
                    try:
                        urow = conn.execute("SELECT portfolio_status FROM users WHERE id = ?", (uid,)).fetchone()
                        if urow:
                            existing_status = urow["portfolio_status"]
                    finally:
                        conn.close()
                next_status = existing_status if existing_status == "Analyzed" else "Resume Only"
                self._merge_user_analysis(
                    uid,
                    {
                        "resumeData": parsed,
                        "technicalSkills": parsed.get("technicalSkills") or [],
                        "programmingLanguages": parsed.get("programmingLanguages") or [],
                        "frameworks": parsed.get("frameworks") or [],
                        "softSkills": parsed.get("softSkills") or [],
                        "projects": parsed.get("projects") or [],
                    },
                    resume_text=res.get("rawText") or "",
                    portfolio_status=next_status,
                )
            return self._send_json(200 if res.get("ok") else 400, res)
        except Exception as exc:
            return self._send_json(500, {"ok": False, "error": str(exc)})

    def _handle_scan_jd(self):
        body = self._read_json_safe()
        if body is None:
            return
        try:
            file_b64 = body.get("fileBase64") or ""
            file_bytes = base64.b64decode(file_b64.split(",")[-1]) if file_b64 else None
            from jd_scanner import scan_jd_document

            res = scan_jd_document(
                file_bytes=file_bytes,
                filename=body.get("fileName") or "",
                raw_text=body.get("rawText") or "",
            )
            if res.get("ok") and body.get("userId"):
                self._merge_user_analysis(
                    body["userId"].strip(),
                    {"jdData": res.get("parsed") or {}},
                    jd_text=res.get("rawText") or "",
                )
            return self._send_json(200 if res.get("ok") else 400, res)
        except Exception as exc:
            return self._send_json(500, {"ok": False, "error": str(exc)})

    def _handle_match_documents(self):
        body = self._read_json_safe()
        if body is None:
            return
        try:
            resume_data = body.get("resumeData") or {}
            jd_data = body.get("jdData") or {}
            jd_list = body.get("jdList") or []
            if not jd_list and jd_data:
                jd_list = [jd_data]
            jd_list = [j for j in jd_list if isinstance(j, dict) and j][:3]
            primary_jd = jd_data or (jd_list[0] if jd_list else {})

            from skill_matcher import match_resume_to_multiple_jds

            match = match_resume_to_multiple_jds(resume_data, jd_list)
            user_id = (body.get("userId") or "").strip()
            if user_id:
                self._merge_user_analysis(
                    user_id,
                    {
                        # CHARLIE structured keys
                        "resumeData": resume_data,
                        "jdData": primary_jd,
                        "jdList": jd_list,
                        "jdTexts": body.get("jdTexts") or [],
                        "matchData": match,
                        "prepSummary": match.get("prepSummary") or {},
                        # Legacy Admin-compatible keys
                        "fitScore": match.get("overallRelevanceScore", 0),
                        "matchedSkills": match.get("matchingSkills") or [],
                        "missingSkills": match.get("missingSkills") or [],
                        "technicalSkills": resume_data.get("technicalSkills") or match.get("matchingSkills") or [],
                        "programmingLanguages": resume_data.get("programmingLanguages") or [],
                        "frameworks": resume_data.get("frameworks") or [],
                        "softSkills": resume_data.get("softSkills") or [],
                        "projects": resume_data.get("projects") or [],
                        "portfolioStrengths": match.get("portfolioStrengths") or [],
                        "portfolioSuggestions": match.get("portfolioSuggestions") or [],
                        "skillRecommendations": match.get("recommendedTopics") or [],
                        "gapSummary": match.get("scoreExplanation") or "",
                    },
                    resume_text=body.get("resumeText"),
                    jd_text=body.get("jdText"),
                    portfolio_status="Analyzed",
                )
            return self._send_json(200, {"ok": True, "match": match})
        except Exception as exc:
            return self._send_json(500, {"ok": False, "error": str(exc)})

    def _handle_speech_transcribe(self):
        body = self._read_json_safe()
        if body is None:
            return
        try:
            audio_b64 = body.get("audioBase64") or ""
            if not audio_b64:
                return self._send_json(400, {"ok": False, "error": "audioBase64 is required"})
            from speech_engine import speech_engine

            res = speech_engine.transcribe_base64(
                audio_b64,
                is_partial=bool(body.get("isPartial", False)),
                session_id=body.get("sessionId"),
                append_to_buffer=bool(body.get("appendToBuffer", False)),
                initial_prompt=body.get("initialPrompt"),
            )
            return self._send_json(200, res)
        except Exception as exc:
            return self._send_json(500, {"ok": False, "error": str(exc)})

    def _handle_speech_clear(self):
        try:
            body = self._read_json_body()
            sid = body.get("sessionId")
            if sid:
                try:
                    from audio_stream import audio_buffer
                    audio_buffer.clear(sid)
                except Exception:
                    pass
            return self._send_json(200, {"ok": True})
        except (json.JSONDecodeError, ValueError) as exc:
            return self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            return self._send_json(500, {"ok": False, "error": str(exc)})

    def _handle_speech_benchmark(self):
        try:
            from speech_engine import speech_engine
            return self._send_json(200, {"ok": True, **speech_engine.benchmark()})
        except Exception as exc:
            return self._send_json(500, {"ok": False, "error": str(exc)})

    def _handle_vision_analyze(self):
        body = self._read_json_safe()
        if body is None:
            return
        try:
            session_id = (body.get("sessionId") or "default").strip()
            frame_b64 = body.get("frameBase64") or ""
            if not frame_b64:
                return self._send_json(400, {"ok": False, "error": "frameBase64 is required"})

            t0 = time.perf_counter()
            from vision_engine import vision_engine
            from person_tracker import person_tracker
            from object_detector import object_detector
            from anomaly_engine import anomaly_engine

            avail = vision_engine.availability()
            if not avail.get("available"):
                return self._send_json(
                    200,
                    {"ok": False, "available": False, "error": avail.get("error", "YOLO/OpenCV unavailable")},
                )

            frame = vision_engine.decode_frame_b64(frame_b64)
            if frame is None:
                return self._send_json(400, {"ok": False, "error": "Could not decode image frame"})

            h, w = frame.shape[:2]
            conf = float(body.get("conf", 0.35))
            allow_laptop = bool(body.get("allowPrimaryLaptop", True))

            yolo_res = vision_engine.track_and_detect(frame, conf=conf, classes=[0, 63, 65, 67])
            person_info = person_tracker.evaluate(session_id, yolo_res, w, h)
            object_info = object_detector.detect(session_id, yolo_res, w, h, allow_primary_laptop=allow_laptop)
            anomaly_info = anomaly_engine.process_frame_observation(session_id, person_info, object_info)

            return self._send_json(
                200,
                {
                    "ok": True,
                    "available": True,
                    "person": person_info,
                    "objects": object_info,
                    "anomaly": anomaly_info,
                    "visionMs": int((time.perf_counter() - t0) * 1000),
                    "device": vision_engine.device,
                    "weights": vision_engine.weights,
                },
            )
        except Exception as exc:
            return self._send_json(500, {"ok": False, "error": str(exc)})

    def _handle_vision_event(self):
        body = self._read_json_safe()
        if body is None:
            return
        try:
            session_id = (body.get("sessionId") or "").strip()
            event_type = (body.get("eventType") or "monitoring_interruption").strip()
            message = (body.get("message") or "Monitoring event recorded.").strip()
            if not session_id:
                return self._send_json(400, {"ok": False, "error": "sessionId is required"})
            from anomaly_engine import anomaly_engine
            events = anomaly_engine.record_system_event(session_id, event_type, message)
            return self._send_json(200, {"ok": True, "events": events})
        except Exception as exc:
            return self._send_json(500, {"ok": False, "error": str(exc)})

    def _handle_adaptive_start(self):
        body = self._read_json_safe()
        if body is None:
            return
        try:
            session_id = (body.get("sessionId") or f"int_{int(time.time() * 1000)}").strip()
            user_id = (body.get("userId") or "usr_candidate").strip()
            candidate_name = (body.get("candidateName") or "Candidate").strip()
            candidate_email = (body.get("candidateEmail") or f"{user_id}@charlie.local").strip()
            role = (body.get("role") or "AI / ML Engineer").strip()

            from adaptive_interviewer import start_adaptive_session

            res = start_adaptive_session(
                session_id=session_id,
                user_id=user_id,
                candidate_name=candidate_name,
                candidate_email=candidate_email,
                role=role,
                difficulty=body.get("difficulty") or "Adaptive",
                interview_focus=body.get("interviewFocus") or "resume_jd",
                max_questions=int(body.get("maxQuestions") or 0),
                questions_per_round=int(body.get("questionsPerRound") or 2),
                warmup_count=int(body.get("warmupCount") or 3),
                max_recovery_attempts=int(body.get("maxRecoveryAttempts") or 4),
                silence_threshold_ms=int(body.get("silenceThresholdMs") or 2000),
                monitoring_consent=bool(body.get("monitoringConsent", True)),
                resume_data=body.get("resumeData") or {},
                jd_data=body.get("jdData") or {},
                jd_list=body.get("jdList") or [],
                match_data=body.get("matchData") or {},
                portfolio_data=body.get("portfolioData") or {},
            )
            self._save_interview_record(
                session_id=session_id,
                user_id=user_id,
                candidate_name=candidate_name,
                candidate_email=candidate_email,
                role=role,
                mode=body.get("mode") or "adaptive_v3",
                modulation=body.get("modulation") or "Breeze (Female)",
                status="Incomplete",
                started_at=utc_now_iso(),
                ended_at="",
                duration_sec=0,
                questions_asked=0,
                overall_score=0,
                rounds={},
                evaluation={},
                transcripts=[],
            )
            return self._send_json(200, res)
        except Exception as exc:
            return self._send_json(500, {"ok": False, "error": str(exc)})

    def _handle_adaptive_turn(self):
        try:
            body = self._read_json_body()
            session_id = (body.get("sessionId") or "").strip()
            if not session_id:
                return self._send_json(400, {"ok": False, "error": "sessionId is required"})

            from adaptive_interviewer import process_adaptive_turn
            from interview_report import build_final_interview_report
            from interview_state import session_store

            res = process_adaptive_turn(
                session_id,
                action=(body.get("action") or "answer").strip(),
                transcript=body.get("transcript") or "",
                raw_stt_transcript=body.get("rawSttTranscript") or "",
                audio_note=body.get("audioNote") or "",
                vad_ms=int(body.get("vadMs") or 0),
                stt_ms=int(body.get("sttMs") or 0),
            )
            if not res.get("ok"):
                return self._send_json(404, res)

            sess = session_store.get(session_id)
            if sess:
                is_done = res.get("state") == "COMPLETED"
                rep = build_final_interview_report(
                    sess,
                    ended_early=not is_done,
                    min_duration_sec=int(body.get("durationSec") or 0),
                    include_llm_summary=is_done,
                )
                self._save_interview_record(
                    session_id=session_id,
                    user_id=sess.user_id,
                    candidate_name=sess.candidate_name,
                    candidate_email=sess.candidate_email,
                    role=sess.role,
                    mode=body.get("interviewFocus") or "adaptive_v3",
                    modulation=body.get("modulation") or "CHARLIE",
                    status=rep["status"],
                    started_at=sess.started_at,
                    ended_at=rep["endedAt"] if is_done else "",
                    duration_sec=rep["durationSec"],
                    questions_asked=rep["questionsAsked"],
                    overall_score=rep["overallScore"],
                    rounds=rep["rounds"],
                    evaluation=rep["evaluation"],
                    transcripts=rep["transcripts"],
                )
                if is_done:
                    res["finalReport"] = rep
                    self._cleanup_session_engines(session_id)
                    session_store.delete(session_id)
            return self._send_json(200, res)
        except (json.JSONDecodeError, ValueError) as exc:
            return self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            return self._send_json(500, {"ok": False, "error": str(exc)})

    def _handle_adaptive_finish(self):
        try:
            body = self._read_json_body()
            session_id = (body.get("sessionId") or "").strip()
            if not session_id:
                return self._send_json(400, {"ok": False, "error": "sessionId is required"})

            from interview_report import build_final_interview_report
            from interview_state import session_store

            sess = session_store.get(session_id)
            if not sess:
                return self._send_json(404, {"ok": False, "error": "Session not found"})

            ended_early = bool(body.get("endedEarly", True))
            rep = build_final_interview_report(
                sess,
                ended_early=ended_early,
                min_duration_sec=int(body.get("durationSec") or 0),
            )
            self._save_interview_record(
                session_id=session_id,
                user_id=sess.user_id,
                candidate_name=sess.candidate_name,
                candidate_email=sess.candidate_email,
                role=sess.role,
                mode=body.get("interviewFocus") or "adaptive_v3",
                modulation=body.get("modulation") or "CHARLIE",
                status=rep["status"],
                started_at=sess.started_at,
                ended_at=rep["endedAt"],
                duration_sec=rep["durationSec"],
                questions_asked=rep["questionsAsked"],
                overall_score=rep["overallScore"],
                rounds=rep["rounds"],
                evaluation=rep["evaluation"],
                transcripts=rep["transcripts"],
            )

            self._cleanup_session_engines(session_id)
            session_store.delete(session_id)

            return self._send_json(200, {"ok": True, "report": rep})
        except (json.JSONDecodeError, ValueError) as exc:
            return self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            return self._send_json(500, {"ok": False, "error": str(exc)})

    def _handle_adaptive_state(self, session_id: str):
        from interview_state import session_store
        sess = session_store.get(session_id)
        if not sess:
            return self._send_json(404, {"ok": False, "error": "Session not found"})
        return self._send_json(
            200,
            {
                "ok": True,
                "sessionId": sess.session_id,
                "state": sess.state,
                "questionIndex": len(sess.completed_questions) + (1 if sess.current_question else 0),
                "maxQuestions": sess.max_questions,
                "conversationLog": sess.conversation_log,
            },
        )

    # ---------------- DB API HANDLERS ----------------

    def _handle_upsert_user(self):
        body = self._read_json_safe()
        if body is None:
            return
        try:
            user_id = (body.get("id") or "").strip()
            name = (body.get("name") or "").strip()
            email = (body.get("email") or "").strip()
            if not user_id or not name:
                return self._send_json(400, {"error": "User id and name are required"})
            if not email:
                email = f"{user_id}@charlie.local"

            now = utc_now_iso()
            with DB_LOCK:
                conn = get_conn()
                try:
                    existing = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
                    if existing:
                        conn.execute(
                            """
                            UPDATE users SET
                                name = ?,
                                email = ?,
                                phone = COALESCE(NULLIF(?, ''), phone),
                                avatar_url = CASE WHEN ? IS NOT NULL THEN ? ELSE avatar_url END,
                                education = CASE WHEN ? IS NOT NULL THEN ? ELSE education END,
                                career_interests = CASE WHEN ? IS NOT NULL THEN ? ELSE career_interests END,
                                resume_url = CASE WHEN ? IS NOT NULL THEN ? ELSE resume_url END,
                                portfolio_url = CASE WHEN ? IS NOT NULL THEN ? ELSE portfolio_url END,
                                portfolio_status = CASE WHEN ? IS NOT NULL THEN ? ELSE portfolio_status END,
                                resume_text = CASE WHEN ? IS NOT NULL THEN ? ELSE resume_text END,
                                jd_text = CASE WHEN ? IS NOT NULL THEN ? ELSE jd_text END,
                                analysis_json = CASE WHEN ? IS NOT NULL THEN ? ELSE analysis_json END,
                                updated_at = ?
                            WHERE id = ?
                            """,
                            (
                                name,
                                email,
                                body.get("phone", ""),
                                body.get("avatarUrl"), body.get("avatarUrl"),
                                body.get("education"), body.get("education"),
                                body.get("careerInterests"), body.get("careerInterests"),
                                body.get("resumeUrl"), body.get("resumeUrl"),
                                body.get("portfolioUrl"), body.get("portfolioUrl"),
                                body.get("portfolioStatus"), body.get("portfolioStatus"),
                                body.get("resumeText"), body.get("resumeText"),
                                body.get("jdText"), body.get("jdText"),
                                json.dumps(body["analysis"]) if body.get("analysis") is not None else None,
                                json.dumps(body["analysis"]) if body.get("analysis") is not None else None,
                                now,
                                user_id,
                            ),
                        )
                    else:
                        conn.execute(
                            """
                            INSERT INTO users (
                                id, name, email, phone, avatar_url, education, career_interests,
                                resume_url, portfolio_url, portfolio_status, resume_text, jd_text,
                                analysis_json, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                user_id,
                                name,
                                email,
                                body.get("phone") or "",
                                body.get("avatarUrl") or "",
                                body.get("education") or "",
                                body.get("careerInterests") or "",
                                body.get("resumeUrl") or "",
                                body.get("portfolioUrl") or "",
                                body.get("portfolioStatus") or "Not Provided",
                                body.get("resumeText") or "",
                                body.get("jdText") or "",
                                json.dumps(body.get("analysis") or {}),
                                now,
                                now,
                            ),
                        )
                    conn.commit()
                    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
                    return self._send_json(200, {"user": serialize_user(row)})
                finally:
                    conn.close()
        except Exception as exc:
            return self._send_json(500, {"error": str(exc)})

    def _handle_list_users(self):
        conn = get_conn()
        try:
            users = conn.execute("SELECT * FROM users ORDER BY updated_at DESC").fetchall()
            interviews = conn.execute(
                "SELECT * FROM interviews ORDER BY started_at DESC"
            ).fetchall()
            by_user = {}
            for iv in interviews:
                by_user.setdefault(iv["user_id"], []).append(serialize_interview(iv))

            result = []
            for u in users:
                ud = serialize_user(u)
                u_ivs = by_user.get(ud["id"], [])
                completed = [x for x in u_ivs if x["status"] == "Completed"]
                incomplete = [x for x in u_ivs if x["status"] != "Completed"]
                latest = u_ivs[0] if u_ivs else None
                analysis = ud.get("analysis") or {}
                skills = (
                    analysis.get("technicalSkills")
                    or analysis.get("matchedSkills")
                    or analysis.get("skills")
                    or []
                )
                result.append(
                    {
                        **ud,
                        "skills": skills,
                        "completedCount": len(completed),
                        "incompleteCount": len(incomplete),
                        "totalInterviews": len(u_ivs),
                        "latestInterviewId": latest["id"] if latest else None,
                        "latestInterviewDate": latest["startedAt"] if latest else "",
                        "latestInterviewStatus": latest["status"] if latest else "Not Started",
                        "latestRole": latest["role"] if latest else "",
                        "latestScore": latest["overallScore"] if latest else 0,
                    }
                )
            return self._send_json(200, {"users": result})
        finally:
            conn.close()

    def _handle_get_user(self, user_id: str):
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                return self._send_json(404, {"error": "User not found"})
            iv_rows = conn.execute(
                "SELECT * FROM interviews WHERE user_id = ? ORDER BY started_at DESC",
                (user_id,),
            ).fetchall()
            return self._send_json(
                200,
                {
                    "user": serialize_user(row),
                    "interviews": [serialize_interview(r) for r in iv_rows],
                },
            )
        finally:
            conn.close()

    def _handle_create_interview(self):
        body = self._read_json_safe()
        if body is None:
            return
        try:
            session_id = (body.get("id") or "").strip()
            user_id = (body.get("userId") or "").strip()
            role = (body.get("role") or "Software Developer").strip()
            if not session_id or not user_id:
                return self._send_json(400, {"error": "id and userId are required"})

            now = utc_now_iso()
            with DB_LOCK:
                conn = get_conn()
                try:
                    # Ensure user record exists so foreign key always succeeds
                    if not conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone():
                        conn.execute(
                            """
                            INSERT INTO users (id, name, email, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (user_id, body.get("candidateName") or user_id, body.get("candidateEmail") or f"{user_id}@charlie.local", now, now),
                        )
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO interviews (
                            id, user_id, role, mode, modulation, status, started_at, ended_at,
                            duration_sec, questions_asked, overall_score, rounds_json, evaluation_json, transcripts_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            session_id,
                            user_id,
                            role,
                            body.get("mode") or "all",
                            body.get("modulation") or "",
                            body.get("status") or "Incomplete",
                            body.get("startedAt") or now,
                            body.get("endedAt") or "",
                            int(body.get("durationSec") or 0),
                            int(body.get("questionsAsked") or 0),
                            int(body.get("overallScore") or 0),
                            json.dumps(body.get("rounds") or {}),
                            json.dumps(body.get("evaluation") or {}),
                            json.dumps(body.get("transcripts") or []),
                        ),
                    )
                    conn.commit()
                    row = conn.execute("SELECT * FROM interviews WHERE id = ?", (session_id,)).fetchone()
                    return self._send_json(201, {"interview": serialize_interview(row)})
                finally:
                    conn.close()
        except Exception as exc:
            return self._send_json(500, {"error": str(exc)})

    def _handle_update_interview(self, session_id: str):
        body = self._read_json_safe()
        if body is None:
            return
        try:
            with DB_LOCK:
                conn = get_conn()
                try:
                    existing = conn.execute("SELECT * FROM interviews WHERE id = ?", (session_id,)).fetchone()
                    if not existing:
                        return self._send_json(404, {"error": "Interview session not found"})

                    conn.execute(
                        """
                        UPDATE interviews SET
                            status = COALESCE(?, status),
                            ended_at = COALESCE(?, ended_at),
                            duration_sec = COALESCE(?, duration_sec),
                            questions_asked = COALESCE(?, questions_asked),
                            overall_score = COALESCE(?, overall_score),
                            rounds_json = COALESCE(?, rounds_json),
                            evaluation_json = COALESCE(?, evaluation_json),
                            transcripts_json = COALESCE(?, transcripts_json)
                        WHERE id = ?
                        """,
                        (
                            body.get("status"),
                            body.get("endedAt"),
                            body.get("durationSec"),
                            body.get("questionsAsked"),
                            body.get("overallScore"),
                            json.dumps(body["rounds"]) if "rounds" in body else None,
                            json.dumps(body["evaluation"]) if "evaluation" in body else None,
                            json.dumps(body["transcripts"]) if "transcripts" in body else None,
                            session_id,
                        ),
                    )
                    conn.commit()
                    row = conn.execute("SELECT * FROM interviews WHERE id = ?", (session_id,)).fetchone()
                    return self._send_json(200, {"interview": serialize_interview(row)})
                finally:
                    conn.close()
        except Exception as exc:
            return self._send_json(500, {"error": str(exc)})

    def _handle_get_interview(self, session_id: str):
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM interviews WHERE id = ?", (session_id,)).fetchone()
            if not row:
                return self._send_json(404, {"error": "Interview session not found"})
            user_row = conn.execute("SELECT * FROM users WHERE id = ?", (row["user_id"],)).fetchone()
            return self._send_json(
                200,
                {
                    "interview": serialize_interview(row),
                    "user": serialize_user(user_row) if user_row else None,
                },
            )
        finally:
            conn.close()

    def _handle_list_interviews(self):
        conn = get_conn()
        try:
            rows = conn.execute(
                """
                SELECT i.*, u.name AS user_name, u.email AS user_email
                FROM interviews i
                LEFT JOIN users u ON u.id = i.user_id
                ORDER BY i.started_at DESC
                """
            ).fetchall()
            out = []
            for r in rows:
                d = serialize_interview(r)
                d["userName"] = r["user_name"] or d["userId"]
                d["userEmail"] = r["user_email"] or ""
                out.append(d)
            return self._send_json(200, {"interviews": out})
        finally:
            conn.close()

    def _handle_admin_overview(self):
        conn = get_conn()
        try:
            total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            iv_rows = conn.execute(
                """
                SELECT i.*, u.name AS user_name, u.email AS user_email, u.avatar_url AS user_avatar
                FROM interviews i
                LEFT JOIN users u ON u.id = i.user_id
                ORDER BY i.started_at DESC
                """
            ).fetchall()
            total_interviews = len(iv_rows)
            completed = [r for r in iv_rows if r["status"] == "Completed"]
            incomplete = [r for r in iv_rows if r["status"] != "Completed"]

            role_counts = {}
            for r in iv_rows:
                role = r["role"] or "Unspecified"
                role_counts[role] = role_counts.get(role, 0) + 1
            top_roles = [
                {"role": k, "count": v}
                for k, v in sorted(role_counts.items(), key=lambda x: (-x[1], x[0]))
            ]

            recent = []
            for r in iv_rows[:12]:
                recent.append(
                    {
                        "id": r["id"],
                        "userId": r["user_id"],
                        "userName": r["user_name"] or r["user_id"],
                        "userEmail": r["user_email"] or "",
                        "userAvatar": r["user_avatar"] or "",
                        "role": r["role"],
                        "status": r["status"],
                        "startedAt": r["started_at"],
                        "durationSec": r["duration_sec"] or 0,
                        "questionsAsked": r["questions_asked"] or 0,
                        "overallScore": r["overall_score"] or 0,
                    }
                )

            avg_score = (
                round(sum(r["overall_score"] or 0 for r in completed) / len(completed))
                if completed
                else 0
            )
            return self._send_json(
                200,
                {
                    "totalUsers": total_users,
                    "totalInterviews": total_interviews,
                    "completedInterviews": len(completed),
                    "incompleteInterviews": len(incomplete),
                    "avgCompletedScore": avg_score,
                    "topRoles": top_roles,
                    "recentActivity": recent,
                },
            )
        finally:
            conn.close()

    # ---------------- OLLAMA PROXY ----------------

    def _proxy_ollama(self, method: str):
        target_path = self.path[len("/ollama"):]
        target_url = f"{OLLAMA_UPSTREAM}{target_path}"
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(length) if length > 0 else None
        req = urllib.request.Request(
            target_url,
            data=body,
            method=method,
            headers={"Content-Type": self.headers.get("Content-Type", "application/json")},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
                self.send_response(resp.status)
                self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        except urllib.error.HTTPError as err:
            err_body = err.read()
            self.send_response(err.code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(err_body)))
            self.end_headers()
            self.wfile.write(err_body)
        except Exception as exc:
            msg = f'{{"error": "Ollama unreachable at {OLLAMA_UPSTREAM}: {exc}"}}'.encode("utf-8")
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)


def _startup_warmup():
    try:
        from ollama_client import ollama_client
        ollama_client.warm_up()
    except Exception:
        pass


def main():
    init_db()
    threading.Thread(target=_startup_warmup, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), CharlieHandler)
    print(f"CHARLIE AI Interview Coach + SQLite DB running at http://127.0.0.1:{PORT}")
    print(f"Database: {DB_PATH}")
    print(f"Proxying /ollama/* -> {OLLAMA_UPSTREAM}/*")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down CHARLIE server.")
        server.server_close()


if __name__ == "__main__":
    main()

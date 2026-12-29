# CHARLIE · AI Interview Coach

**CHARLIE** is a local-first, multimodal AI interview coach built with a Python HTTP + SQLite backend (`server.py`), modular AI/CV/speech engines, and a modern browser frontend (`charlie(6).html` + `user_v3.js`).

## Key Features
- **Local LLM (`Ollama llama3.2`) + Deterministic Fallbacks**: Proxied via `/ollama/*` in `server.py` and consumed by `ollama_client.py` for question generation, answer evaluation, recovery coaching, and document extraction — with safe heuristic fallbacks when Ollama is offline.
- **Resume & Multi-JD Intelligence (1 Resume + 1–3 JDs)**: `resume_parser.py` and `jd_scanner.py` parse `.pdf`, `.docx`, `.txt`, and scanned images (`pypdf`, `python-docx`, `pymupdf`, `rapidocr`), while `skill_matcher.py` computes per-JD relevance scores and a cross-JD Skill Overlap / Gap Matrix.
- **Adaptive "Never-Give-Up" Interview Engine**: `adaptive_interviewer.py`, `question_generator.py`, and `answer_evaluator.py` guide candidates through `GREETING` → `MAIN_QUESTION` → `FOLLOW_UP` / `HINT` / `SCENARIO` → `REASSESSMENT` → `COMPLETED` states.
- **Hands-Free Speech Pipeline (2.0s Silence Auto-Submit)**: `speech_engine.py` (`faster-whisper` + `ctranslate2`) and `audio_stream.py` (`silero-vad` / `webrtcvad` / RMS VAD) stream live transcripts with browser Web Speech API fallback and automatic 2.0-second silence submission.
- **4 Voice Personas**: Breeze & Juniper (Female) and Ember & Cove (Male) via modulated Web Speech synthesis.
- **YOLO + ByteTrack Webcam Proctoring**: `vision_engine.py`, `person_tracker.py`, `object_detector.py`, and `anomaly_engine.py` monitor candidate presence and secondary devices (with user consent) and log monitoring events strictly separate from technical evaluation scores.
- **7-Metric Performance Grade & Replay + Admin Console**: `interview_report.py` computes `A+`–`D` grades, 7 performance metrics, strengths, gaps, learning plans, transcript replay, JSON export, and printable reports; the isolated red-neon Admin Console (`admin` / `admin123`) inspects overview KPIs, candidate profiles, and full session reports backed by `charlie_ai.db`.

## Quick Start
1. Ensure **Ollama** is running locally with `llama3.2`:
   ```bat
   ollama pull llama3.2
   ollama serve
   ```
2. Create/activate the virtual environment and install dependencies:
   ```bat
   .\.venv\Scripts\activate.bat
   pip install -r requirements.txt
   ```
3. Start the server:
   ```bat
   python server.py
   ```
4. Open `http://127.0.0.1:8000` in **Chrome** or **Edge**.

## Running Tests
```bat
python -m unittest tests\test_charlie_v3.py -v
```

## Default Accounts
- **Candidate (User)**: Any name + password `user123`
- **Admin**: Username `admin` + password `admin123`

"""State-driven adaptive interview session manager."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import threading
from typing import Any, Dict, List, Optional

STATES = (
    "GREETING",
    "MAIN_QUESTION",
    "LISTENING",
    "TRANSCRIBING",
    "EVALUATING",
    "FOLLOW_UP",
    "HINT",
    "SCENARIO",
    "REASSESSMENT",
    "COMPLETED",
    "SKIPPED",
)


@dataclass
class QuestionContext:
    question_id: str
    original_question: str
    current_prompt: str
    topic: str
    skill_target: str
    difficulty: str
    question_type: str = "technical"  # warmup | aptitude | technical | project | scenario | behavioral | hr_panel
    round_number: int = 1
    round_label: str = "Round 1 · Aptitude & Soft Skills"
    attempt_count: int = 0
    recovery_step: int = 0  # 0=none, 1=rephrase, 2=hint, 3=foundational, 4=scenario, 5=reassess_original
    hints_given: List[str] = field(default_factory=list)
    scenarios_asked: List[str] = field(default_factory=list)
    follow_ups: List[str] = field(default_factory=list)
    answers: List[Dict[str, Any]] = field(default_factory=list)
    resolved: bool = False
    skipped: bool = False


@dataclass
class AdaptiveSession:
    session_id: str
    user_id: str
    candidate_name: str
    candidate_email: str
    role: str
    difficulty: str = "Adaptive"
    interview_focus: str = "resume_jd"  # resume_jd | resume | role
    max_questions: int = 6
    questions_per_round: int = 2
    warmup_turns_target: int = 3
    current_round: int = 0  # 0=Warm-Up, 1=Aptitude & Soft Skills, 2=Technical, 3=HR & Final Panel
    max_recovery_attempts: int = 4
    silence_threshold_ms: int = 2000
    monitoring_consent: bool = False
    state: str = "GREETING"
    started_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    resume_data: Dict[str, Any] = field(default_factory=dict)
    jd_data: Dict[str, Any] = field(default_factory=dict)
    jd_list: List[Dict[str, Any]] = field(default_factory=list)
    match_data: Dict[str, Any] = field(default_factory=dict)
    portfolio_data: Dict[str, Any] = field(default_factory=dict)
    greeting_turns: int = 0
    warmup_prompts: List[str] = field(default_factory=list)
    current_question: Optional[QuestionContext] = None
    completed_questions: List[QuestionContext] = field(default_factory=list)
    conversation_log: List[Dict[str, Any]] = field(default_factory=list)
    latencies: List[Dict[str, Any]] = field(default_factory=list)


class InterviewSessionStore:
    """Thread-safe in-memory store for active adaptive interview sessions."""

    def __init__(self):
        self._lock = threading.Lock()
        self._sessions: Dict[str, AdaptiveSession] = {}

    def put(self, sess: AdaptiveSession) -> None:
        with self._lock:
            self._sessions[sess.session_id] = sess

    def get(self, session_id: str) -> Optional[AdaptiveSession]:
        with self._lock:
            return self._sessions.get(session_id)

    def delete(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)


session_store = InterviewSessionStore()

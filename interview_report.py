"""Interview report generator strictly separating technical performance from monitoring events."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List

from anomaly_engine import anomaly_engine
from interview_state import AdaptiveSession
from ollama_client import ollama_client


def _avg(nums: List[int]) -> int:
    return round(sum(nums) / len(nums)) if nums else 0


def compute_performance_grade(score: int) -> tuple[str, str]:
    if score >= 90:
        return "A+", "Outstanding · Interview-Ready"
    if score >= 82:
        return "A", "Excellent · Strong Hire Signal"
    if score >= 75:
        return "B+", "Very Good · Above Bar"
    if score >= 65:
        return "B", "Good · Solid Foundation"
    if score >= 50:
        return "C", "Fair · Developing"
    return "D", "Needs Practice"


def build_final_interview_report(
    sess: AdaptiveSession,
    *,
    ended_early: bool = False,
    min_duration_sec: int = 0,
    include_llm_summary: bool = True,
) -> Dict[str, Any]:
    """Build complete report + DB-compatible payload for existing Admin & User views."""
    all_questions = list(sess.completed_questions)
    if sess.current_question and sess.current_question.answers and sess.current_question not in all_questions:
        all_questions.append(sess.current_question)

    all_evals = [a["evaluation"] for q in all_questions for a in q.answers if a.get("evaluation")]
    # For each question, take the final evaluation attempt so recovery improvement counts fairly
    final_evals = [q.answers[-1]["evaluation"] for q in all_questions if q.answers]

    # If the session ended during warm-up/greeting before Q1 was scored, evaluate candidate's spoken warm-up replies
    warmup_candidate_turns = [m for m in sess.conversation_log if m.get("speaker") == "CANDIDATE" and (m.get("text") or "").strip()]
    if not final_evals and warmup_candidate_turns:
        combined_warmup = " ".join(m["text"].strip() for m in warmup_candidate_turns)
        wc = len(combined_warmup.split())
        comm_w = min(88, 56 + wc * 2)
        final_evals = [{
            "technicalCorrectness": 0,
            "communication": comm_w,
            "answerRelevance": min(85, 55 + wc),
            "problemSolving": 0,
            "conceptualUnderstanding": 0,
            "depthOfKnowledge": 0,
            "practicalApplication": 0,
            "overallTurnScore": comm_w,
            "strengths": ["Engaged naturally during warm-up conversation."],
            "weaknesses": ["Session ended before technical questions were answered."],
            "tip": "Answer at least 2–3 core questions for a complete technical performance grade.",
        }]

    tech_score = _avg([e.get("technicalCorrectness", 0) for e in final_evals])
    comm_score = _avg([e.get("communication", 0) for e in final_evals])
    rel_score = _avg([e.get("answerRelevance", 0) for e in final_evals])
    ps_score = _avg([e.get("problemSolving", 0) for e in final_evals])
    conc_score = _avg([e.get("conceptualUnderstanding", 0) for e in final_evals])
    depth_score = _avg([e.get("depthOfKnowledge", 0) for e in final_evals])
    pract_score = _avg([e.get("practicalApplication", 0) for e in final_evals])

    dims = [tech_score, comm_score, rel_score, ps_score, conc_score, depth_score, pract_score]
    non_zero = [d for d in dims if d > 0]
    overall_score = round(sum(non_zero) / len(non_zero)) if non_zero else 0

    strong_areas = list(dict.fromkeys(
        s for e in final_evals for s in (e.get("strengths") or []) if s
    ))[:5]
    weak_areas = list(dict.fromkeys(
        w for e in final_evals for w in (e.get("weaknesses") or []) if w
    ))[:5]
    skill_gaps = list(dict.fromkeys(
        ([q.skill_target for q in all_questions if not q.resolved and not q.skipped])
        + (sess.match_data.get("skillGaps") or [])
    ))[:6]

    recommended_learning = list(dict.fromkeys(
        (sess.match_data.get("recommendedTopics") or [])
        + [e.get("tip", "") for e in final_evals if e.get("tip")]
    ))[:6]

    practice_questions = [
        f"Explain {gap} using a production failure scenario and measurable fix." for gap in skill_gaps[:4]
    ]
    if final_evals and include_llm_summary:
        llm_rep, _ = ollama_client.generate_json(
            f"""Summarize interview recommendations for a {sess.role} candidate.
Overall score: {overall_score}/100
Strong areas: {strong_areas}
Weak areas: {weak_areas}
Skill gaps: {skill_gaps}

Return ONLY valid JSON:
{{
  "recommendedLearning": ["topic 1", "topic 2", "topic 3"],
  "suggestedPracticeQuestions": ["question 1", "question 2", "question 3"]
}}""",
            temperature=0.2,
            timeout=10.0,
            max_tokens=320,
        )
        if llm_rep:
            if isinstance(llm_rep.get("recommendedLearning"), list) and llm_rep["recommendedLearning"]:
                recommended_learning = [str(x) for x in llm_rep["recommendedLearning"][:5]]
            if isinstance(llm_rep.get("suggestedPracticeQuestions"), list) and llm_rep["suggestedPracticeQuestions"]:
                practice_questions = [str(x) for x in llm_rep["suggestedPracticeQuestions"][:4]]

    # Monitoring events strictly separated from interview performance scores
    monitoring_events = anomaly_engine.get_events(sess.session_id)

    # Build transcript & question-tree records compatible with existing Admin Dashboard
    transcripts_out: List[Dict[str, Any]] = []
    question_progression: List[Dict[str, Any]] = []
    for q in all_questions:
        last_ans = q.answers[-1] if q.answers else {}
        last_ev = last_ans.get("evaluation") or {}
        transcripts_out.append({
            "questionId": q.question_id,
            "round": f"{q.round_label} · {q.topic}",
            "roundNumber": q.round_number,
            "roundLabel": q.round_label,
            "charlieQuestion": q.original_question,
            "followUps": q.follow_ups,
            "hintsProvided": q.hints_given,
            "scenariosAsked": q.scenarios_asked,
            "rawSttTranscript": last_ans.get("rawSttTranscript", ""),
            "userAnswer": last_ans.get("answer", "[Skipped]" if q.skipped else ""),
            "score": last_ev.get("overallTurnScore", 0),
            "tip": last_ev.get("tip", ""),
            "probeUsed": q.recovery_step > 0 or bool(q.scenarios_asked),
            "attempts": q.answers,
        })
        question_progression.append({
            "questionId": q.question_id,
            "roundNumber": q.round_number,
            "roundLabel": q.round_label,
            "topic": q.topic,
            "skillTarget": q.skill_target,
            "difficulty": q.difficulty,
            "originalQuestion": q.original_question,
            "recoverySteps": q.recovery_step,
            "hintsCount": len(q.hints_given),
            "scenariosCount": len(q.scenarios_asked),
            "resolved": q.resolved,
            "skipped": q.skipped,
            "finalScore": last_ev.get("overallTurnScore", 0),
        })

    # Include warm-up log if no formal questions were completed yet so replay is never blank
    if not transcripts_out and warmup_candidate_turns:
        transcripts_out.append({
            "questionId": "warmup",
            "round": "Warm-Up · Conversational Icebreaker",
            "roundNumber": 0,
            "roundLabel": "Warm-Up",
            "charlieQuestion": "Welcome check-in",
            "followUps": [],
            "hintsProvided": [],
            "scenariosAsked": [],
            "rawSttTranscript": " ".join(m["text"] for m in warmup_candidate_turns),
            "userAnswer": " ".join(m["text"] for m in warmup_candidate_turns),
            "score": comm_score,
            "tip": "Complete Question 1+ to unlock full technical depth & problem-solving grades.",
            "probeUsed": False,
            "attempts": [],
        })

    started_dt = datetime.fromisoformat(sess.started_at.replace("Z", "+00:00"))
    ended_dt = datetime.now(timezone.utc)
    duration_sec = max(int(min_duration_sec or 0), 1, int((ended_dt - started_dt).total_seconds()))
    status = "Completed" if (not ended_early and len(all_questions) >= sess.max_questions) else "Incomplete"
    grade, verdict = compute_performance_grade(overall_score) if final_evals else ("N/A", "No Evaluated Answers Yet")

    evaluation_payload = {
        # Existing Admin-compatible keys
        "technicalKnowledge": tech_score,
        "communication": comm_score,
        "confidence": conc_score,  # maps conceptual clarity/confidence cleanly for legacy Admin radar
        "answerRelevance": rel_score,
        "problemSolving": ps_score,
        "overall": overall_score,
        "grade": grade,
        "verdict": verdict,
        "strengths": strong_areas or ["Completed adaptive interview turns."],
        "weaknesses": weak_areas or ["Continue expanding production examples."],
        "recommendations": recommended_learning or ["Practice explaining architecture trade-offs step-by-step."],
        # CHARLIE extended keys
        "conceptualUnderstanding": conc_score,
        "depthOfKnowledge": depth_score,
        "practicalApplication": pract_score,
        "skillGaps": skill_gaps,
        "recommendedLearning": recommended_learning,
        "suggestedPracticeQuestions": practice_questions,
        "questionProgression": question_progression,
        "monitoringEvents": monitoring_events,
        "monitoringSummary": {
            "totalEvents": len(monitoring_events),
            "note": "Monitoring telemetry is recorded separately and does not penalize technical scores.",
        },
        "latencies": sess.latencies,
    }

    return {
        "sessionId": sess.session_id,
        "userId": sess.user_id,
        "role": sess.role,
        "status": status,
        "startedAt": sess.started_at,
        "endedAt": ended_dt.isoformat(),
        "durationSec": duration_sec,
        "questionsAsked": len(all_questions),
        "overallScore": overall_score,
        "grade": grade,
        "verdict": verdict,
        "rounds": {
            "technical": tech_score,
            "nonTechnical": comm_score,
            "numerical": rel_score,
            "coding": ps_score,
        },
        "evaluation": evaluation_payload,
        "transcripts": transcripts_out,
        "monitoringEvents": monitoring_events,
    }

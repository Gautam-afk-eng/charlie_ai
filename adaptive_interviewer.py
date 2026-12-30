"""Adaptive Never-Give-Up Interview Engine & 3-Round State Machine."""

from __future__ import annotations

import re
from typing import Any, Dict, Tuple

from answer_evaluator import evaluate_candidate_answer
from interview_state import AdaptiveSession, QuestionContext, session_store
from ollama_client import ollama_client
from question_generator import ROUND_LABELS, generate_dynamic_scenario, generate_next_question

# Cached instant round-transition & warm-up phrases (zero LLM wait for snappy TTS)
_PHRASE_CACHE: Dict[str, str] = {
    "r1_intro": "Let's begin Round 1, focused on aptitude and soft skills.",
    "r2_intro": "Nice work on Round 1. Moving into Round 2, your role-specific technical round.",
    "r3_intro": "Great job on the technical round. Now let's wrap up with Round 3, our HR and final panel round.",
    "closing_thanks": "Thank you for that thoughtful question — our team loves candidates who are curious about impact and growth.",
}


def _instant_warmup_ack(reply: str) -> str:
    """Return a warm, concise 1-sentence acknowledgment with zero LLM latency."""
    low = (reply or "").lower()
    if re.search(r"\b(nervous|anxious|scared|worried|tense|stress|tired|hectic|rough|busy)\b", low):
        return "Totally understandable — take a breath, there's zero rush here."
    if re.search(r"\b(great|good|awesome|fine|well|excited|ready|happy|fantastic|doing well)\b", low):
        return "Glad to hear that!"
    return "Thanks for sharing that."


def start_adaptive_session(
    *,
    session_id: str,
    user_id: str,
    candidate_name: str,
    candidate_email: str,
    role: str,
    difficulty: str = "Adaptive",
    interview_focus: str = "resume_jd",
    max_questions: int | None = None,
    questions_per_round: int = 2,
    warmup_count: int = 3,
    max_recovery_attempts: int = 4,
    silence_threshold_ms: int = 2000,
    monitoring_consent: bool = False,
    resume_data: Dict[str, Any] | None = None,
    jd_data: Dict[str, Any] | None = None,
    jd_list: list | None = None,
    match_data: Dict[str, Any] | None = None,
    portfolio_data: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Initialize a stateful 3-round adaptive interview starting in fast natural Warm-Up."""
    resume_data = resume_data or {}
    jd_data = jd_data or {}
    match_data = match_data or {}
    portfolio_data = portfolio_data or {}
    clean_jd_list = [j for j in (jd_list or []) if isinstance(j, dict) and j][:3]
    if not clean_jd_list and jd_data:
        clean_jd_list = [jd_data]

    q_per_round = max(1, min(4, int(questions_per_round or 2)))
    total_q = max(3, min(12, int(max_questions if (max_questions is not None and int(max_questions) > 0) else (q_per_round * 3))))
    w_target = max(2, min(3, int(warmup_count or 3)))

    first_name = (candidate_name or "there").split()[0]
    warmup_prompts = [
        f"Hi {first_name}! Welcome to your {role} interview. How are you doing today?",
        "How's your day going so far?",
        "Are you feeling comfortable and ready to get started?",
    ][:w_target]

    sess = AdaptiveSession(
        session_id=session_id,
        user_id=user_id,
        candidate_name=candidate_name,
        candidate_email=candidate_email,
        role=role,
        difficulty=difficulty,
        interview_focus=interview_focus or "resume_jd",
        max_questions=total_q,
        questions_per_round=q_per_round,
        warmup_turns_target=w_target,
        current_round=0,
        max_recovery_attempts=max(2, min(6, int(max_recovery_attempts or 4))),
        silence_threshold_ms=int(silence_threshold_ms or 2000),
        monitoring_consent=bool(monitoring_consent),
        state="GREETING",
        resume_data=resume_data,
        jd_data=jd_data or (clean_jd_list[0] if clean_jd_list else {}),
        jd_list=clean_jd_list,
        match_data=match_data,
        portfolio_data=portfolio_data,
        warmup_prompts=warmup_prompts,
    )

    skills = (match_data.get("matchingSkills") or resume_data.get("technicalSkills") or [])[:4]
    skill_note = f" focusing on {', '.join(skills)}" if skills else ""
    greeting_msg = warmup_prompts[0]
    sess.conversation_log.append({
        "speaker": "CHARLIE",
        "state": "GREETING",
        "round": ROUND_LABELS[0],
        "text": greeting_msg,
        "meta": f"Warm-up 1/{w_target}{skill_note}",
    })
    session_store.put(sess)
    return _build_response(sess, charlie_message=greeting_msg, llm_ms=0)


def _generate_recovery_prompt(sess: AdaptiveSession, ctx: QuestionContext, gap: str, step: int) -> Tuple[str, str, int]:
    """Implement the Never-Give-Up recovery ladder concisely (1-2 spoken sentences)."""
    if step == 1:
        next_state = "FOLLOW_UP"
        instruction = (
            "Acknowledge gently (no judgment), identify the gap, and REPHRASE the core concept in simpler everyday language. "
            "Do NOT reveal the answer."
        )
    elif step == 2:
        next_state = "HINT"
        instruction = (
            "Give ONE subtle contextual HINT (a clue or analogy) to nudge their thinking without giving away the answer, "
            "and invite them to try again."
        )
    elif step == 3:
        next_state = "HINT"
        instruction = (
            "Step back to a SIMPLER foundational sub-question that checks the underlying building block behind the concept."
        )
    else:
        sc_q, ms = generate_dynamic_scenario(sess, ctx, gap)
        ctx.scenarios_asked.append(sc_q)
        return "SCENARIO", sc_q, ms

    llm_r, llm_ms = ollama_client.generate_json(
        f"""You are CHARLIE, an empathetic senior interviewer guiding a candidate.
Role: {sess.role}
Round: {ctx.round_label}
Original question: "{ctx.original_question}"
Last prompt: "{ctx.current_prompt}"
Identified knowledge gap: "{gap}"
Previous hints given (do not repeat): {ctx.hints_given}
Instruction: {instruction}

Keep it warm and concise (1-2 short spoken sentences max).
Return ONLY valid JSON:
{{"prompt": "..."}}""",
        temperature=0.32,
        timeout=14.0,
        max_tokens=170,
    )
    if llm_r and isinstance(llm_r.get("prompt"), str) and len(llm_r["prompt"].strip()) > 12:
        prompt = llm_r["prompt"].strip()
    elif step == 1:
        prompt = f"No problem at all. Simply put, what core issue is {ctx.skill_target} trying to solve in {ctx.topic}?"
    elif step == 2:
        prompt = f"Here's a quick hint: think about what changes with inputs, reliability, or edge cases in {ctx.skill_target}. Want to try again?"
    else:
        prompt = f"Let's start from the basics — how does {ctx.skill_target} behave at a small scale before anything complex happens?"

    if next_state == "HINT":
        ctx.hints_given.append(prompt)
    else:
        ctx.follow_ups.append(prompt)
    return next_state, prompt, llm_ms


def _generate_reassessment_return(sess: AdaptiveSession, ctx: QuestionContext, ack: str) -> Tuple[str, int]:
    """Return to the original question after candidate improved on hint/scenario."""
    llm_ret, llm_ms = ollama_client.generate_json(
        f"""You are CHARLIE. The candidate just improved on a hint/scenario for:
Original question: "{ctx.original_question}"
Give a brief encouraging transition acknowledging their improvement ("{ack}") and ask them to now answer the original question in their own words.
Keep to 1-2 short spoken sentences max.
Return ONLY valid JSON: {{"prompt": "..."}}""",
        temperature=0.3,
        timeout=12.0,
        max_tokens=160,
    )
    if llm_ret and isinstance(llm_ret.get("prompt"), str) and len(llm_ret["prompt"].strip()) > 12:
        return llm_ret["prompt"].strip(), llm_ms
    return f"Nice, you've got the intuition now! Coming back to our question: {ctx.original_question}", llm_ms


def process_adaptive_turn(
    session_id: str,
    *,
    action: str = "answer",  # answer | hint | explain | skip
    transcript: str = "",
    raw_stt_transcript: str = "",
    audio_note: str = "",
    vad_ms: int = 0,
    stt_ms: int = 0,
) -> Dict[str, Any]:
    """Advance the 3-round adaptive interview state machine for one turn."""
    sess = session_store.get(session_id)
    if not sess:
        return {"ok": False, "error": "Active adaptive session not found."}

    clean_text = (transcript or "").strip()

    # 1. NATURAL WARM-UP OPENING (2-3 fast unscored prompts -> smooth transition into Round 1)
    if sess.state == "GREETING":
        sess.greeting_turns += 1
        if clean_text:
            sess.conversation_log.append({
                "speaker": "CANDIDATE",
                "state": "GREETING",
                "round": ROUND_LABELS[0],
                "text": clean_text,
            })

        # Allow instant skip out of warm-up or continue through remaining warm-up prompts
        if action != "skip" and sess.greeting_turns < sess.warmup_turns_target:
            ack = _instant_warmup_ack(clean_text)
            next_icebreaker = sess.warmup_prompts[sess.greeting_turns]
            msg = f"{ack} {next_icebreaker}"
            sess.conversation_log.append({
                "speaker": "CHARLIE",
                "state": "GREETING",
                "round": ROUND_LABELS[0],
                "text": msg,
                "meta": f"Warm-up {sess.greeting_turns + 1}/{sess.warmup_turns_target}",
            })
            return _build_response(sess, charlie_message=msg, llm_ms=0)

        # Transition cleanly into Round 1 (unscored warm-up complete)
        ctx, q_ms = generate_next_question(sess)
        sess.current_question = ctx
        sess.current_round = ctx.round_number
        sess.state = "MAIN_QUESTION"

        ack = _instant_warmup_ack(clean_text) if action != "skip" else "No problem, let's jump right in."
        bridge = f"{ack} {_PHRASE_CACHE['r1_intro']} {ctx.original_question}"
        sess.conversation_log.append({
            "speaker": "CHARLIE",
            "state": "MAIN_QUESTION",
            "round": ctx.round_label,
            "text": bridge,
            "questionId": ctx.question_id,
        })
        return _build_response(sess, charlie_message=bridge, llm_ms=q_ms)

    ctx = sess.current_question
    if not ctx:
        ctx, llm_ms = generate_next_question(sess)
        sess.current_question = ctx
        sess.current_round = ctx.round_number
        sess.state = "MAIN_QUESTION"
        return _build_response(sess, charlie_message=ctx.original_question, llm_ms=llm_ms)

    # 2. EXPLICIT USER CONTROLS: HINT, EXPLAIN, SKIP
    if action == "hint":
        ctx.recovery_step = min(sess.max_recovery_attempts, ctx.recovery_step + 1)
        next_state, hint_q, llm_ms = _generate_recovery_prompt(sess, ctx, f"Candidate requested a hint on {ctx.topic}", 2)
        ctx.current_prompt = hint_q
        sess.state = "HINT"
        sess.conversation_log.append({
            "speaker": "CHARLIE",
            "state": "HINT",
            "round": ctx.round_label,
            "text": hint_q,
            "questionId": ctx.question_id,
        })
        return _build_response(sess, charlie_message=hint_q, llm_ms=llm_ms)

    if action == "explain":
        explain_txt, llm_ms = ollama_client.generate(
            f'Explain the core concept behind "{ctx.original_question}" in 2 short sentences for a {sess.role} candidate, then ask one quick check-in question.',
            temperature=0.3,
            timeout=14.0,
            max_tokens=170,
        )
        msg = explain_txt or f"Sure — {ctx.topic} is about balancing correctness, reliability, and clear constraints. How would you apply that in practice?"
        ctx.hints_given.append(msg)
        ctx.current_prompt = msg
        sess.state = "HINT"
        sess.conversation_log.append({
            "speaker": "CHARLIE",
            "state": "HINT",
            "round": ctx.round_label,
            "text": msg,
            "questionId": ctx.question_id,
        })
        return _build_response(sess, charlie_message=msg, llm_ms=llm_ms)

    if action == "skip":
        ctx.skipped = True
        sess.completed_questions.append(ctx)
        sess.conversation_log.append({
            "speaker": "CANDIDATE",
            "state": "SKIPPED",
            "round": ctx.round_label,
            "text": "[Explicitly skipped question]",
            "questionId": ctx.question_id,
        })
        return _advance_to_next_or_complete(sess, prior_round=ctx.round_number, prefix="No problem, let's move forward.")

    # 3. CANDIDATE ANSWER EVALUATION & ADAPTIVE PROGRESSION
    if not clean_text:
        return _build_response(
            sess,
            charlie_message="I didn't catch any speech yet — take your time or speak a bit closer to the mic.",
            llm_ms=0,
            stt_retry_suggested=True,
        )

    sess.conversation_log.append({
        "speaker": "CANDIDATE",
        "state": sess.state,
        "round": ctx.round_label,
        "text": clean_text,
        "rawStt": raw_stt_transcript or clean_text,
        "questionId": ctx.question_id,
    })

    # Final Round 3 closing question ("Do you have any questions for us?") — warm closing without harsh recovery loop
    if ctx.round_number == 3 and "questions for us" in ctx.original_question.lower():
        ev, llm_ms = evaluate_candidate_answer(sess, ctx, clean_text, stt_confidence_note=audio_note)
        ev["struggleDetected"] = False
        sess.latencies.append({"vadMs": vad_ms, "sttMs": stt_ms, "llmMs": llm_ms, "questionId": ctx.question_id})
        ctx.attempt_count += 1
        ctx.answers.append({
            "attempt": ctx.attempt_count,
            "state": sess.state,
            "prompt": ctx.current_prompt,
            "answer": clean_text,
            "rawSttTranscript": raw_stt_transcript or clean_text,
            "evaluation": ev,
        })
        ctx.resolved = True
        sess.completed_questions.append(ctx)
        has_q = "?" in clean_text or any(w in clean_text.lower() for w in ("what", "how", "team", "culture", "stack", "role", "project"))
        closing_ack = _PHRASE_CACHE["closing_thanks"] if has_q else "Sounds good — glad everything felt clear."
        return _advance_to_next_or_complete(sess, prior_round=ctx.round_number, prefix=closing_ack, last_eval=ev, prior_ms=llm_ms)

    ev, llm_ms = evaluate_candidate_answer(sess, ctx, clean_text, stt_confidence_note=audio_note)
    sess.latencies.append({"vadMs": vad_ms, "sttMs": stt_ms, "llmMs": llm_ms, "questionId": ctx.question_id})

    ctx.attempt_count += 1
    ctx.answers.append({
        "attempt": ctx.attempt_count,
        "state": sess.state,
        "prompt": ctx.current_prompt,
        "answer": clean_text,
        "rawSttTranscript": raw_stt_transcript or clean_text,
        "evaluation": ev,
    })

    # Recovered on HINT / FOLLOW_UP / recovery-SCENARIO -> return to original question
    if (
        sess.state in ("HINT", "FOLLOW_UP", "SCENARIO")
        and not ev["struggleDetected"]
        and (sess.state != "SCENARIO" or ctx.recovery_step > 0)
    ):
        ret_prompt, ret_ms = _generate_reassessment_return(sess, ctx, ev.get("coachAcknowledgement", "Good!"))
        sess.state = "REASSESSMENT"
        ctx.current_prompt = ret_prompt
        sess.conversation_log.append({
            "speaker": "CHARLIE",
            "state": "REASSESSMENT",
            "round": ctx.round_label,
            "text": ret_prompt,
            "questionId": ctx.question_id,
        })
        return _build_response(sess, charlie_message=ret_prompt, evaluation=ev, llm_ms=llm_ms + ret_ms)

    # Struggled AND recovery attempts left -> Never Give Up!
    if ev["struggleDetected"] and ctx.recovery_step < sess.max_recovery_attempts:
        ctx.recovery_step += 1
        gap = ev.get("knowledgeGap") or f"Core mechanics of {ctx.topic}"
        next_state, rec_prompt, rec_ms = _generate_recovery_prompt(sess, ctx, gap, ctx.recovery_step)
        sess.state = next_state
        ctx.current_prompt = rec_prompt
        sess.conversation_log.append({
            "speaker": "CHARLIE",
            "state": next_state,
            "round": ctx.round_label,
            "text": rec_prompt,
            "questionId": ctx.question_id,
        })
        return _build_response(sess, charlie_message=rec_prompt, evaluation=ev, llm_ms=llm_ms + rec_ms)

    # In Round 2 (Technical), ask 1 sharp scenario follow-up if answered well on first attempt and not yet asked
    if ctx.round_number == 2 and sess.state == "MAIN_QUESTION" and not ev["struggleDetected"] and not ctx.scenarios_asked and len(sess.completed_questions) % 2 == 1:
        sc_q, sc_ms = generate_dynamic_scenario(sess, ctx, "Apply concept to a realistic edge case")
        ctx.scenarios_asked.append(sc_q)
        ctx.current_prompt = sc_q
        sess.state = "SCENARIO"
        ack = ev.get("coachAcknowledgement") or "Good approach!"
        msg = f"{ack} Let's test a quick scenario: {sc_q}"
        sess.conversation_log.append({
            "speaker": "CHARLIE",
            "state": "SCENARIO",
            "round": ctx.round_label,
            "text": msg,
            "questionId": ctx.question_id,
        })
        return _build_response(sess, charlie_message=msg, evaluation=ev, llm_ms=llm_ms + sc_ms)

    # Resolve & advance to next question or complete
    ctx.resolved = not ev["struggleDetected"]
    sess.completed_questions.append(ctx)
    ack = ev.get("coachAcknowledgement") or (
        "Well explained." if ctx.resolved else "Thanks for working through that with me."
    )
    return _advance_to_next_or_complete(sess, prior_round=ctx.round_number, prefix=ack, last_eval=ev, prior_ms=llm_ms)


def _advance_to_next_or_complete(
    sess: AdaptiveSession,
    *,
    prior_round: int,
    prefix: str,
    last_eval: Dict[str, Any] | None = None,
    prior_ms: int = 0,
) -> Dict[str, Any]:
    if len(sess.completed_questions) >= sess.max_questions:
        sess.current_question = None
        sess.state = "COMPLETED"
        closing = f"{prefix} That wraps up all 3 rounds! Generating your performance report now."
        sess.conversation_log.append({"speaker": "CHARLIE", "state": "COMPLETED", "round": "Completed", "text": closing})
        return _build_response(sess, charlie_message=closing, evaluation=last_eval, llm_ms=prior_ms)

    next_ctx, q_ms = generate_next_question(sess)
    sess.current_question = next_ctx
    sess.current_round = next_ctx.round_number
    sess.state = "MAIN_QUESTION"

    round_transition = ""
    if next_ctx.round_number != prior_round:
        round_transition = f"{_PHRASE_CACHE.get(f'r{next_ctx.round_number}_intro', '')} "

    msg = f"{prefix} {round_transition}{next_ctx.original_question}".strip()
    sess.conversation_log.append({
        "speaker": "CHARLIE",
        "state": "MAIN_QUESTION",
        "round": next_ctx.round_label,
        "text": msg,
        "questionId": next_ctx.question_id,
    })
    return _build_response(sess, charlie_message=msg, evaluation=last_eval, llm_ms=prior_ms + q_ms)


def _build_response(
    sess: AdaptiveSession,
    *,
    charlie_message: str,
    evaluation: Dict[str, Any] | None = None,
    llm_ms: int = 0,
    stt_retry_suggested: bool = False,
) -> Dict[str, Any]:
    ctx = sess.current_question
    round_num = ctx.round_number if ctx else (0 if sess.state == "GREETING" else sess.current_round)
    round_lbl = ctx.round_label if ctx else ("Completed" if sess.state == "COMPLETED" else ROUND_LABELS.get(round_num, "Warm-Up"))
    return {
        "ok": True,
        "sessionId": sess.session_id,
        "state": sess.state,
        "currentRound": round_num,
        "roundLabel": round_lbl,
        "warmupStep": min(sess.greeting_turns + (1 if sess.state == "GREETING" else 0), sess.warmup_turns_target),
        "warmupTotal": sess.warmup_turns_target,
        "questionsPerRound": sess.questions_per_round,
        "charlieMessage": charlie_message,
        "questionIndex": len(sess.completed_questions) + (1 if ctx else 0),
        "maxQuestions": sess.max_questions,
        "currentQuestion": {
            "questionId": ctx.question_id,
            "originalQuestion": ctx.original_question,
            "currentPrompt": ctx.current_prompt,
            "topic": ctx.topic,
            "skillTarget": ctx.skill_target,
            "difficulty": ctx.difficulty,
            "questionType": ctx.question_type,
            "roundNumber": ctx.round_number,
            "roundLabel": ctx.round_label,
            "recoveryStep": ctx.recovery_step,
            "maxRecoveryAttempts": sess.max_recovery_attempts,
            "hintsGiven": ctx.hints_given,
            "scenariosAsked": ctx.scenarios_asked,
        } if ctx else None,
        "lastEvaluation": evaluation,
        "llmLatencyMs": llm_ms,
        "sttRetrySuggested": stt_retry_suggested,
        "conversationLog": sess.conversation_log[-12:],
    }

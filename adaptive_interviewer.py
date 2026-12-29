"""Adaptive Never-Give-Up Interview Engine & State Machine."""

from __future__ import annotations

from typing import Any, Dict, Tuple

from answer_evaluator import evaluate_candidate_answer
from interview_state import AdaptiveSession, QuestionContext, session_store
from ollama_client import ollama_client
from question_generator import generate_dynamic_scenario, generate_next_question


def start_adaptive_session(
    *,
    session_id: str,
    user_id: str,
    candidate_name: str,
    candidate_email: str,
    role: str,
    difficulty: str = "Adaptive",
    interview_focus: str = "resume_jd",
    max_questions: int = 6,
    max_recovery_attempts: int = 4,
    silence_threshold_ms: int = 2000,
    monitoring_consent: bool = False,
    resume_data: Dict[str, Any] | None = None,
    jd_data: Dict[str, Any] | None = None,
    jd_list: list | None = None,
    match_data: Dict[str, Any] | None = None,
    portfolio_data: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Initialize a stateful adaptive interview starting in friendly GREETING state."""
    resume_data = resume_data or {}
    jd_data = jd_data or {}
    match_data = match_data or {}
    portfolio_data = portfolio_data or {}
    clean_jd_list = [j for j in (jd_list or []) if isinstance(j, dict) and j][:3]
    if not clean_jd_list and jd_data:
        clean_jd_list = [jd_data]
    sess = AdaptiveSession(
        session_id=session_id,
        user_id=user_id,
        candidate_name=candidate_name,
        candidate_email=candidate_email,
        role=role,
        difficulty=difficulty,
        interview_focus=interview_focus or "resume_jd",
        max_questions=max(3, min(12, int(max_questions or 6))),
        max_recovery_attempts=max(2, min(6, int(max_recovery_attempts or 4))),
        silence_threshold_ms=int(silence_threshold_ms or 2000),
        monitoring_consent=bool(monitoring_consent),
        state="GREETING",
        resume_data=resume_data or {},
        jd_data=jd_data or (clean_jd_list[0] if clean_jd_list else {}),
        jd_list=clean_jd_list,
        match_data=match_data or {},
        portfolio_data=portfolio_data or {},
    )

    first_name = (candidate_name or "there").split()[0]
    skills = (match_data.get("matchingSkills") or resume_data.get("technicalSkills") or [])[:4]
    skill_note = f" focusing on {', '.join(skills)}" if skills else ""

    greeting_msg = (
        f"Hey {first_name}! Welcome to your {role} interview. "
        f"Before we jump in, how has your day been going so far?"
    )
    sess.conversation_log.append({
        "speaker": "CHARLIE",
        "state": "GREETING",
        "text": greeting_msg,
        "meta": f"Personalized prep ready{skill_note}",
    })
    session_store.put(sess)
    return _build_response(sess, charlie_message=greeting_msg, llm_ms=0)


def _generate_recovery_prompt(sess: AdaptiveSession, ctx: QuestionContext, gap: str, step: int) -> Tuple[str, str, int]:
    """Implement the 7-step Never-Give-Up recovery ladder without repeating verbatim."""
    # Step 1->2: Rephrase in simpler terms
    # Step 3: Contextual hint (without revealing answer)
    # Step 4: Simpler foundational check
    # Step 5: Practical real-world scenario
    # Step 7: Return to original question after improvement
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
        f"""You are CHARLIE, an empathetic, sharp senior interviewer guiding a struggling candidate.
Role: {sess.role}
Original question: "{ctx.original_question}"
Last prompt: "{ctx.current_prompt}"
Identified knowledge gap: "{gap}"
Previous hints given (do not repeat): {ctx.hints_given}
Instruction: {instruction}

Keep it warm, encouraging, and concise (2 spoken sentences max).
Return ONLY valid JSON:
{{"prompt": "..."}}""",
        temperature=0.35,
        timeout=18.0,
        max_tokens=240,
    )
    if llm_r and isinstance(llm_r.get("prompt"), str) and len(llm_r["prompt"].strip()) > 12:
        prompt = llm_r["prompt"].strip()
    elif step == 1:
        prompt = f"No problem at all. Let's look at {ctx.topic} more simply: in your own words, what problem is {ctx.skill_target} actually trying to solve?"
    elif step == 2:
        prompt = f"Here is a small hint: think about what happens to inputs, memory, or accuracy under edge cases when using {ctx.skill_target}. What changes?"
    else:
        prompt = f"Let's build up from the basics — before diving into {ctx.topic}, how does {ctx.skill_target} handle data or errors at the smallest scale?"

    if next_state == "HINT":
        ctx.hints_given.append(prompt)
    else:
        ctx.follow_ups.append(prompt)
    return next_state, prompt, llm_ms


def _generate_reassessment_return(sess: AdaptiveSession, ctx: QuestionContext, ack: str) -> Tuple[str, int]:
    """Step 7: Return to the original question after candidate improved on hint/scenario."""
    llm_ret, llm_ms = ollama_client.generate_json(
        f"""You are CHARLIE. The candidate just improved on a hint/scenario for:
Original question: "{ctx.original_question}"
Give a brief encouraging transition acknowledging their improvement ("{ack}") and ask them to now answer the original question in their own words (or apply it directly).
Keep to 2 spoken sentences.
Return ONLY valid JSON: {{"prompt": "..."}}""",
        temperature=0.3,
        timeout=16.0,
        max_tokens=220,
    )
    if llm_ret and isinstance(llm_ret.get("prompt"), str) and len(llm_ret["prompt"].strip()) > 12:
        return llm_ret["prompt"].strip(), llm_ms
    return f"Nice, you've got the core intuition now! Returning to our main question: {ctx.original_question}", llm_ms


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
    """Advance the adaptive interview state machine for one user turn."""
    sess = session_store.get(session_id)
    if not sess:
        return {"ok": False, "error": "Active adaptive session not found."}

    clean_text = (transcript or "").strip()

    # 1. GREETING PHASE (Friendly human opening -> smooth transition straight into Question 1)
    if sess.state == "GREETING":
        sess.greeting_turns += 1
        if clean_text:
            sess.conversation_log.append({"speaker": "CANDIDATE", "state": "GREETING", "text": clean_text})

        projects = (sess.resume_data or {}).get("projects") or []
        bg_ref = f"especially your work on {projects[0].get('title', 'your projects')}" if projects else f"your {sess.role} background"
        ctx, q_ms = generate_next_question(sess)
        sess.current_question = ctx
        sess.state = "MAIN_QUESTION"

        warmup_ack = ""
        ack_ms = 0
        if clean_text:
            ack_txt, ack_ms = ollama_client.generate(
                f'Candidate replied to "How has your day been going?": "{clean_text}". '
                f'Give 1 warm, friendly, natural sentence acknowledging them and mentioning you looked at {bg_ref}. Do NOT ask a question.',
                temperature=0.4,
                timeout=8.0,
                max_tokens=80,
            )
            warmup_ack = (ack_txt or "").strip()

        if not warmup_ack:
            warmup_ack = f"Great to hear! I had a look at {bg_ref}."

        bridge = f"{warmup_ack} Let's start with {ctx.topic}: {ctx.original_question}"
        sess.conversation_log.append({"speaker": "CHARLIE", "state": "MAIN_QUESTION", "text": bridge, "questionId": ctx.question_id})
        return _build_response(sess, charlie_message=bridge, llm_ms=q_ms + ack_ms)

    ctx = sess.current_question
    if not ctx:
        ctx, llm_ms = generate_next_question(sess)
        sess.current_question = ctx
        sess.state = "MAIN_QUESTION"
        return _build_response(sess, charlie_message=ctx.original_question, llm_ms=llm_ms)

    # 2. EXPLICIT USER CONTROLS: HINT, EXPLAIN, SKIP
    if action == "hint":
        ctx.recovery_step = min(sess.max_recovery_attempts, ctx.recovery_step + 1)
        next_state, hint_q, llm_ms = _generate_recovery_prompt(sess, ctx, f"Candidate requested a hint on {ctx.topic}", 2)
        ctx.current_prompt = hint_q
        sess.state = "HINT"
        sess.conversation_log.append({"speaker": "CHARLIE", "state": "HINT", "text": hint_q, "questionId": ctx.question_id})
        return _build_response(sess, charlie_message=hint_q, llm_ms=llm_ms)

    if action == "explain":
        explain_txt, llm_ms = ollama_client.generate(
            f'Explain the core concept behind "{ctx.original_question}" in 2-3 clear, friendly sentences for a {sess.role} candidate, then ask one quick check-in question to make sure it clicks.',
            temperature=0.3,
            timeout=16.0,
            max_tokens=240,
        )
        msg = explain_txt or f"Sure — at its core, {ctx.topic} is about balancing correctness, scalability, and generalization on real inputs. Does that distinction make sense, and how would you apply it in a project?"
        ctx.hints_given.append(msg)
        ctx.current_prompt = msg
        sess.state = "HINT"
        sess.conversation_log.append({"speaker": "CHARLIE", "state": "HINT", "text": msg, "questionId": ctx.question_id})
        return _build_response(sess, charlie_message=msg, llm_ms=llm_ms)

    if action == "skip":
        ctx.skipped = True
        sess.completed_questions.append(ctx)
        sess.conversation_log.append({"speaker": "CANDIDATE", "state": "SKIPPED", "text": "[Explicitly skipped question]", "questionId": ctx.question_id})
        return _advance_to_next_or_complete(sess, prefix="No problem, we'll skip this one and move forward.")

    # 3. CANDIDATE ANSWER EVALUATION & NEVER-GIVE-UP RECOVERY
    if not clean_text:
        return _build_response(
            sess,
            charlie_message="I didn't catch any speech yet — take your time, retry transcription, or type/edit your answer before submitting.",
            llm_ms=0,
            stt_retry_suggested=True,
        )

    sess.conversation_log.append({
        "speaker": "CANDIDATE",
        "state": sess.state,
        "text": clean_text,
        "rawStt": raw_stt_transcript or clean_text,
        "questionId": ctx.question_id,
    })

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

    # Was the candidate in a recovery state (HINT / FOLLOW_UP / SCENARIO) and improved?
    if sess.state in ("HINT", "FOLLOW_UP", "SCENARIO") and not ev["struggleDetected"]:
        # Step 7: Return to original question for final verification!
        ret_prompt, ret_ms = _generate_reassessment_return(sess, ctx, ev.get("coachAcknowledgement", "Good!"))
        sess.state = "REASSESSMENT"
        ctx.current_prompt = ret_prompt
        sess.conversation_log.append({"speaker": "CHARLIE", "state": "REASSESSMENT", "text": ret_prompt, "questionId": ctx.question_id})
        return _build_response(sess, charlie_message=ret_prompt, evaluation=ev, llm_ms=llm_ms + ret_ms)

    # If candidate struggled AND we still have recovery attempts left -> Never Give Up!
    if ev["struggleDetected"] and ctx.recovery_step < sess.max_recovery_attempts:
        ctx.recovery_step += 1
        gap = ev.get("knowledgeGap") or f"Core mechanics of {ctx.topic}"
        next_state, rec_prompt, rec_ms = _generate_recovery_prompt(sess, ctx, gap, ctx.recovery_step)
        sess.state = next_state
        ctx.current_prompt = rec_prompt
        sess.conversation_log.append({"speaker": "CHARLIE", "state": next_state, "text": rec_prompt, "questionId": ctx.question_id})
        return _build_response(sess, charlie_message=rec_prompt, evaluation=ev, llm_ms=llm_ms + rec_ms)

    # If they answered well on MAIN_QUESTION, optionally ask 1 sharp scenario follow-up if not yet asked on odd questions
    if sess.state == "MAIN_QUESTION" and not ev["struggleDetected"] and not ctx.scenarios_asked and len(sess.completed_questions) % 2 == 1:
        sc_q, sc_ms = generate_dynamic_scenario(sess, ctx, "Apply concept to a production edge case")
        ctx.scenarios_asked.append(sc_q)
        ctx.current_prompt = sc_q
        sess.state = "SCENARIO"
        ack = ev.get("coachAcknowledgement") or "Good approach!"
        msg = f"{ack} Let's apply that in practice: {sc_q}"
        sess.conversation_log.append({"speaker": "CHARLIE", "state": "SCENARIO", "text": msg, "questionId": ctx.question_id})
        return _build_response(sess, charlie_message=msg, evaluation=ev, llm_ms=llm_ms + sc_ms)

    # Sufficient understanding demonstrated (or max recovery attempts reached) -> resolve & advance!
    ctx.resolved = not ev["struggleDetected"]
    sess.completed_questions.append(ctx)
    ack = ev.get("coachAcknowledgement") or (
        "Well explained — you connected the concept clearly." if ctx.resolved else "Thanks for working through that with me. Let's keep moving."
    )
    return _advance_to_next_or_complete(sess, prefix=ack, last_eval=ev, prior_ms=llm_ms)


def _advance_to_next_or_complete(
    sess: AdaptiveSession,
    *,
    prefix: str,
    last_eval: Dict[str, Any] | None = None,
    prior_ms: int = 0,
) -> Dict[str, Any]:
    if len(sess.completed_questions) >= sess.max_questions:
        sess.current_question = None
        sess.state = "COMPLETED"
        closing = f"{prefix} That wraps up all {sess.max_questions} personalized questions! Generating your detailed performance report now."
        sess.conversation_log.append({"speaker": "CHARLIE", "state": "COMPLETED", "text": closing})
        return _build_response(sess, charlie_message=closing, evaluation=last_eval, llm_ms=prior_ms)

    next_ctx, q_ms = generate_next_question(sess)
    sess.current_question = next_ctx
    sess.state = "MAIN_QUESTION"
    msg = f"{prefix} Moving on to {next_ctx.topic}: {next_ctx.original_question}"
    sess.conversation_log.append({"speaker": "CHARLIE", "state": "MAIN_QUESTION", "text": msg, "questionId": next_ctx.question_id})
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
    return {
        "ok": True,
        "sessionId": sess.session_id,
        "state": sess.state,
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

"""Dynamic, context-aware question and real-world scenario generator using Ollama."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from interview_state import AdaptiveSession, QuestionContext
from ollama_client import ollama_client


def _candidate_skills(sess: AdaptiveSession) -> List[str]:
    res = sess.resume_data or {}
    match = sess.match_data or {}
    pool = (
        (match.get("matchingSkills") or [])
        + (res.get("technicalSkills") or [])
        + (res.get("programmingLanguages") or [])
        + (res.get("frameworks") or [])
    )
    return list(dict.fromkeys(str(s).strip() for s in pool if str(s).strip()))


def generate_next_question(sess: AdaptiveSession) -> Tuple[QuestionContext, int]:
    """Generate the next personalized interview question based on Resume, JD, Portfolio, and memory."""
    q_idx = len(sess.completed_questions) + 1
    skills = _candidate_skills(sess)
    projects = (sess.resume_data or {}).get("projects") or []
    jd_list = [j for j in (sess.jd_list or []) if isinstance(j, dict) and j]
    active_jd = jd_list[(q_idx - 1) % len(jd_list)] if jd_list else (sess.jd_data or {})
    jd_reqs = list(dict.fromkeys(
        (active_jd.get("requiredSkills") or [])
        + [s for j in jd_list for s in (j.get("requiredSkills") or [])]
    ))
    jd_summaries = [
        {"jobTitle": j.get("jobTitle", f"JD #{i+1}"), "requiredSkills": (j.get("requiredSkills") or [])[:6]}
        for i, j in enumerate(jd_list[:3])
    ]
    shared_reqs = (sess.match_data or {}).get("coreSharedRequirements") or []
    skill_gaps = (sess.match_data or {}).get("skillGaps") or []
    recent_qa = [
        {"topic": q.topic, "q": q.original_question, "resolved": q.resolved, "skipped": q.skipped}
        for q in sess.completed_questions[-4:]
    ]

    # Calibrate difficulty dynamically if set to Adaptive
    diff = sess.difficulty
    if diff == "Adaptive":
        if q_idx <= 2:
            diff = "Medium"
        elif sess.completed_questions and sess.completed_questions[-1].resolved and sess.completed_questions[-1].recovery_step == 0:
            diff = "Hard"
        else:
            diff = "Medium"

    # Decide focus rotation based on role & interview_focus (resume_jd | resume | role)
    role_low = (sess.role or "").lower()
    is_hr = any(k in role_low for k in ("hr", "behavioral", "behavioural", "non-tech"))
    is_fe = any(k in role_low for k in ("frontend", "full-stack", "fullstack", "ui"))
    is_aiml = any(k in role_low for k in ("ai", "ml", "machine learning", "data science", "nlp"))
    is_swe = any(k in role_low for k in ("software", "backend", "developer", "sde", "technical"))

    focus_hint = "core technical skill from resume and JD"
    q_type = "behavioral" if is_hr else "technical"
    if is_hr:
        hr_themes = [
            "STAR-format ownership and initiative on a real project from their background",
            "handling disagreement, stakeholder communication, or team conflict",
            "adapting under tight deadlines, failure recovery, and lessons learned",
        ]
        focus_hint = hr_themes[(q_idx - 1) % len(hr_themes)]
        q_type = "behavioral"
    elif q_idx == 1 and projects and sess.interview_focus in ("resume_jd", "resume"):
        focus_hint = f"their actual resume project: {projects[0].get('title', 'Resume Project')} ({projects[0].get('description', '')})"
        q_type = "project"
    elif sess.interview_focus == "resume_jd" and jd_reqs and q_idx == 2:
        focus_jd_title = active_jd.get("jobTitle") or "target JD"
        focus_hint = f"aligning their resume experience with {focus_jd_title} requirement(s): {', '.join((active_jd.get('requiredSkills') or jd_reqs)[:4])}"
        q_type = "technical"
    elif q_idx % 3 == 0:
        focus_hint = "a practical real-world production debugging or architecture scenario"
        q_type = "scenario"
    elif q_idx == sess.max_questions:
        focus_hint = "teamwork, technical ownership, or engineering trade-offs tied to their work"
        q_type = "behavioral"
    elif is_fe:
        focus_hint = "frontend rendering, state management, API latency, or full-stack integration"
    elif is_aiml:
        focus_hint = "ML modeling, evaluation metrics, data quality, NLP/LLM/CV pipelines, or deployment"
    elif is_swe:
        focus_hint = "software architecture, data structures, databases, APIs, and reliability"

    already_asked = [q.original_question for q in sess.completed_questions]
    target_skill = skills[(q_idx - 1) % len(skills)] if skills else (jd_reqs[0] if jd_reqs else sess.role)

    llm_q, llm_ms = ollama_client.generate_json(
        f"""You are CHARLIE, a senior interviewer conducting a personalized live interview.
Role: {sess.role}
Interview Basis: {sess.interview_focus}
Difficulty: {diff}
Question #{q_idx} of {sess.max_questions}
Focus: {focus_hint}
Candidate skills: {skills[:12]}
Candidate projects: {projects[:4]}
Portfolio/Career interests: {sess.portfolio_data.get('careerInterests', '')}
Target JDs ({len(jd_summaries) or 1}): {jd_summaries or [{'jobTitle': sess.role, 'requiredSkills': jd_reqs[:8]}]}
Active JD focus for this question: {active_jd.get('jobTitle', sess.role)}
Cross-JD shared requirements: {shared_reqs[:6]}
Skill gaps to explore: {skill_gaps[:5]}
Already asked (DO NOT repeat): {already_asked}
Recent interview memory: {recent_qa}

Generate ONE natural, conversational, specific interview question tailored to this role, resume, and JD.
{"Focus on behavioral STAR storytelling grounded in their resume/projects." if is_hr else "Do not ask generic trivia if they have specific projects/skills."}
Keep it 1-2 spoken sentences.
Return ONLY valid JSON:
{{"question": "...", "topic": "short topic name", "skillTarget": "primary skill being tested", "questionType": "{q_type}"}}""",
        temperature=0.35,
        timeout=16.0,
        max_tokens=300,
    )

    if llm_q and isinstance(llm_q.get("question"), str) and len(llm_q["question"].strip()) > 12:
        q_text = llm_q["question"].strip()
        topic = str(llm_q.get("topic") or target_skill).strip()
        sk_target = str(llm_q.get("skillTarget") or target_skill).strip()
        qt = str(llm_q.get("questionType") or q_type).strip()
    else:
        if q_type == "project" and projects:
            p0 = projects[0]
            q_text = f"I saw '{p0.get('title', 'your project')}' on your resume. Walk me through the architecture you chose and one tough technical problem you solved while building it."
            topic = p0.get("title", "Project Deep-Dive")
        elif q_type == "scenario":
            q_text = f"Imagine your {target_skill} service suddenly starts degrading in production with higher latency and inconsistent outputs. How would you diagnose the root cause step by step?"
            topic = f"{target_skill} Production Scenario"
        elif q_type == "behavioral":
            q_text = f"Tell me about a challenging engineering trade-off or team disagreement you faced on a recent project, and how you measured the final outcome."
            topic = "Engineering Ownership"
        else:
            q_text = f"How have you applied {target_skill} in a real project, and what design trade-offs or failure cases did you have to handle?"
            topic = target_skill
        sk_target = target_skill
        qt = q_type

    ctx = QuestionContext(
        question_id=f"q_{q_idx}",
        original_question=q_text,
        current_prompt=q_text,
        topic=topic,
        skill_target=sk_target,
        difficulty=diff,
        question_type=qt,
    )
    return ctx, llm_ms


def generate_dynamic_scenario(sess: AdaptiveSession, ctx: QuestionContext, gap: str) -> Tuple[str, int]:
    """Generate a dynamic practical real-world scenario from the candidate's skill and JD."""
    skills = _candidate_skills(sess)
    llm_sc, llm_ms = ollama_client.generate_json(
        f"""You are CHARLIE, helping a candidate understand a concept through a practical real-world scenario.
Role: {sess.role}
Topic: {ctx.topic} ({ctx.skill_target})
Original question: "{ctx.original_question}"
Identified knowledge gap: "{gap}"
Candidate skills: {skills[:8]}
Previous scenarios already used: {ctx.scenarios_asked}

Create ONE realistic, concise real-world engineering scenario (2 sentences) where this concept matters in production, ending with a practical question that guides them toward the core idea without giving away the answer.
Return ONLY valid JSON:
{{"scenarioQuestion": "..."}}""",
        temperature=0.35,
        timeout=18.0,
        max_tokens=260,
    )
    if llm_sc and isinstance(llm_sc.get("scenarioQuestion"), str) and len(llm_sc["scenarioQuestion"].strip()) > 15:
        return llm_sc["scenarioQuestion"].strip(), llm_ms

    fallback = (
        f"Let's make this concrete. Suppose in a live {sess.role} project using {ctx.skill_target}, "
        f"things work cleanly on local test samples but fail or slow down on real unseen user data — what would you check first and why?"
    )
    return fallback, llm_ms

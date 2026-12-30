"""Structured answer evaluator distinguishing knowledge gaps from STT/silence issues."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from interview_state import AdaptiveSession, QuestionContext
from ollama_client import ollama_client

STRUGGLE_PHRASES = (
    "i don't know",
    "i do not know",
    "not sure",
    "no idea",
    "forgot",
    "can't remember",
    "cannot remember",
    "confused",
    "stuck",
    "skip",
    "don't understand",
    "help me",
    "give me a hint",
)


def _clamp(val: Any, lo: int = 0, hi: int = 100) -> int:
    try:
        return max(lo, min(hi, int(round(float(val)))))
    except Exception:
        return 50


def _heuristic_evaluate(answer_text: str, ctx: QuestionContext, prior_score: int = 0) -> Dict[str, Any]:
    clean = (answer_text or "").strip()
    low = clean.lower()
    words = re.findall(r"[a-z0-9']+", low)
    wc = len(words)

    explicit_stuck = any(p in low for p in STRUGGLE_PHRASES)
    has_tech_signal = bool(re.search(
        r"\b(because|therefore|latency|cache|index|model|train|validation|regulariz|overfit|memory|thread|async|token|embedding|retriev|vector|api|database|query|metric|precision|recall|error|exception|tests?|debug(?:ging|ged)?|logs?|faults?|telemetry|regression|benchmark|complexity|trade-?offs?|siem|mitre|firewall|packet|exploit|owasp|iam|tls|encryption|uart|spi|i2c|can|rtos|mutex|deadlock|interrupt|isr|dma|verilog|timing|setup|hold|cdc|pcb|impedance|emi|mqtt|ble|adc|pwm|oscilloscope|firmware)\b",
        low,
    ))
    has_soft_signal = ctx.question_type in ("aptitude", "behavioral", "hr_panel") and bool(re.search(
        r"\b(prioritiz|deadline|stakeholder|communicat|team|collaborat|impact|align|resolv|plan|learn|owner|pressure|metric|root cause)",
        low,
    ))
    has_signal = has_tech_signal or has_soft_signal
    topic_words = [w for w in re.findall(r"[a-z0-9]+", f"{ctx.topic} {ctx.skill_target}".lower()) if len(w) > 2]
    topic_hits = sum(1 for w in topic_words if w in low)

    if wc == 0:
        return {
            "sttOrSilenceIssue": True,
            "struggleDetected": False,
            "knowledgeGap": "",
            "technicalCorrectness": 0,
            "answerRelevance": 0,
            "conceptualUnderstanding": 0,
            "explanationQuality": 0,
            "depthOfKnowledge": 0,
            "problemSolving": 0,
            "practicalApplication": 0,
            "communication": 0,
            "overallTurnScore": 0,
            "improvedOverPrior": False,
            "strengths": [],
            "weaknesses": ["No speech captured yet."],
            "tip": "Your audio wasn't clear — you can retry transcription or speak a bit closer to the mic.",
        }

    struggle = explicit_stuck or wc < 12 or (not has_signal and topic_hits == 0 and wc < 28)
    base = 35 if explicit_stuck else (44 if wc < 14 else 62 + min(20, wc // 3))
    if has_signal:
        base += 12
    if topic_hits > 0:
        base += min(10, topic_hits * 5)
    score = _clamp(base, 15, 94)

    return {
        "sttOrSilenceIssue": False,
        "struggleDetected": struggle,
        "knowledgeGap": f"Needs clearer explanation of {ctx.skill_target} mechanics and practical trade-offs" if struggle else "",
        "technicalCorrectness": score,
        "answerRelevance": _clamp(score + (6 if topic_hits else -6)),
        "conceptualUnderstanding": _clamp(score - (10 if explicit_stuck else 0)),
        "explanationQuality": _clamp(score - (6 if wc < 16 else 0)),
        "depthOfKnowledge": _clamp(score - 4 if wc < 25 else score + 3),
        "problemSolving": _clamp(score + (5 if has_signal else -5)),
        "practicalApplication": _clamp(score + (4 if re.search(r"\b(project|production|real|example|built|deployed)\b", low) else -6)),
        "communication": _clamp(58 + min(24, wc // 2) - (12 if explicit_stuck else 0)),
        "overallTurnScore": score,
        "improvedOverPrior": score > prior_score + 6 if prior_score > 0 else False,
        "strengths": ["Addressed the topic with relevant reasoning."] if not struggle else ["Honest engagement with the prompt."],
        "weaknesses": ["Answer needed deeper technical specifics and practical examples."] if struggle else [],
        "tip": "Walk through a concrete cause-and-effect example." if struggle else "Good clarity — connect it to measurable production impact.",
    }


def evaluate_candidate_answer(
    sess: AdaptiveSession,
    ctx: QuestionContext,
    answer_text: str,
    *,
    stt_confidence_note: str = "",
) -> Tuple[Dict[str, Any], int]:
    """Evaluate candidate answer using Ollama structured JSON with safe fallback."""
    prior_score = ctx.answers[-1]["evaluation"]["overallTurnScore"] if ctx.answers else 0
    heur = _heuristic_evaluate(answer_text, ctx, prior_score=prior_score)
    if heur["sttOrSilenceIssue"]:
        return heur, 0

    prior_ctx = [
        {"prompt": a["prompt"], "answer": a["answer"], "score": a["evaluation"]["overallTurnScore"]}
        for a in ctx.answers[-2:]
    ]

    llm_ev, llm_ms = ollama_client.generate_json(
        f"""You are CHARLIE, evaluating a candidate's live spoken answer in a {sess.role} interview.
Current prompt asked: "{ctx.current_prompt}"
Original main question: "{ctx.original_question}"
Topic / Skill Target: {ctx.topic} / {ctx.skill_target}
Previous attempts on this question: {prior_ctx}
Candidate transcript: "{answer_text}"
{f'Audio/STT note: {stt_confidence_note}' if stt_confidence_note else ''}

Important rules:
- Distinguish minor speech-to-text transcription typos from real conceptual gaps.
- Set "struggleDetected": true if the candidate is stuck, says they don't know, is factually wrong, irrelevant, or gives an incomplete surface-level answer (<60 conceptual understanding).
- If "struggleDetected" is true, describe the exact "knowledgeGap" in 1 sentence.

Return ONLY valid JSON:
{{
  "technicalCorrectness": 0-100,
  "answerRelevance": 0-100,
  "conceptualUnderstanding": 0-100,
  "explanationQuality": 0-100,
  "depthOfKnowledge": 0-100,
  "problemSolving": 0-100,
  "practicalApplication": 0-100,
  "communication": 0-100,
  "struggleDetected": true/false,
  "knowledgeGap": "exact concept gap or empty string",
  "strengths": ["1 short strength"],
  "weaknesses": ["1 short weakness"],
  "tip": "1 short constructive tip",
  "coachAcknowledgement": "Concise 2-sentence natural spoken feedback praising what worked and giving one actionable improvement"
}}""",
        temperature=0.15,
        timeout=22.0,
        max_tokens=550,
    )

    if not llm_ev:
        return heur, llm_ms

    dims = (
        "technicalCorrectness",
        "answerRelevance",
        "conceptualUnderstanding",
        "explanationQuality",
        "depthOfKnowledge",
        "problemSolving",
        "practicalApplication",
        "communication",
    )
    for d in dims:
        if isinstance(llm_ev.get(d), (int, float)):
            heur[d] = _clamp(llm_ev[d])

    # Recompute overallTurnScore from the 7 core evaluation criteria
    core_vals = [heur[d] for d in dims[:7]]
    heur["overallTurnScore"] = _clamp(sum(core_vals) / len(core_vals))
    if isinstance(llm_ev.get("struggleDetected"), bool):
        heur["struggleDetected"] = llm_ev["struggleDetected"] or heur["overallTurnScore"] < 58
    if isinstance(llm_ev.get("knowledgeGap"), str) and llm_ev["knowledgeGap"].strip():
        heur["knowledgeGap"] = llm_ev["knowledgeGap"].strip()
    if isinstance(llm_ev.get("strengths"), list) and llm_ev["strengths"]:
        heur["strengths"] = [str(s).strip() for s in llm_ev["strengths"] if str(s).strip()][:3]
    if isinstance(llm_ev.get("weaknesses"), list) and llm_ev["weaknesses"]:
        heur["weaknesses"] = [str(s).strip() for s in llm_ev["weaknesses"] if str(s).strip()][:3]
    if isinstance(llm_ev.get("tip"), str) and llm_ev["tip"].strip():
        heur["tip"] = llm_ev["tip"].strip()
    if isinstance(llm_ev.get("coachAcknowledgement"), str) and llm_ev["coachAcknowledgement"].strip():
        heur["coachAcknowledgement"] = llm_ev["coachAcknowledgement"].strip()

    heur["improvedOverPrior"] = (
        heur["overallTurnScore"] > prior_score + 5
        if prior_score > 0
        else not heur["struggleDetected"]
    )
    return heur, llm_ms

"""Dynamic, domain-aware 3-round question and real-world scenario generator."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from interview_state import AdaptiveSession, QuestionContext
from ollama_client import ollama_client

ROUND_LABELS: Dict[int, str] = {
    0: "Warm-Up",
    1: "Round 1 · Aptitude & Soft Skills",
    2: "Round 2 · Technical",
    3: "Round 3 · HR & Final Panel",
}

# Structured multi-domain role profiles for Round 1 & Round 2 specialization
ROLE_PROFILES: Dict[str, Dict[str, Any]] = {
    "AI / ML Engineer": {
        "domain": "Software & AI",
        "keywords": ("ai", "ml", "machine learning", "deep learning", "nlp", "llm", "computer vision", "ai / ml"),
        "core_topics": [
            "Model Generalization & Regularization",
            "Feature Engineering & Data Quality",
            "RAG / LLM / Inference Latency",
            "Training & Evaluation Pipelines",
        ],
        "tech_fallbacks": [
            "How do you detect overfitting early in a model you trained, and which regularization or data strategies work best?",
            "Walk me through how you would debug an ML or LLM pipeline whose accuracy drops on unseen production inputs.",
        ],
    },
    "Software Developer / Backend Engineer": {
        "domain": "Software & AI",
        "keywords": ("software developer", "backend", "sde", "full-stack", "fullstack", "frontend", "api"),
        "core_topics": [
            "REST APIs & Database Indexing",
            "Concurrency & Caching Trade-Offs",
            "System Reliability & Error Handling",
            "Data Structures & Latency Optimization",
        ],
        "tech_fallbacks": [
            "How do you decide between SQL and NoSQL for a new backend service, and how do indexing and transactions factor in?",
            "If a production API endpoint suddenly spikes in latency, how do you isolate the bottleneck step by step?",
        ],
    },
    "Data Analyst / Data Scientist": {
        "domain": "Software & AI",
        "keywords": ("data analyst", "data scientist", "analytics", "bi", "sql"),
        "core_topics": [
            "Data Cleaning & Anomaly Checks",
            "SQL Joins, Window Functions & Query Tuning",
            "A/B Testing & Statistical Significance",
            "Metric Validation & Stakeholder Storytelling",
        ],
        "tech_fallbacks": [
            "How do you clean messy datasets and verify metric integrity before sharing conclusions with leadership?",
            "Suppose a key conversion metric drops 15 percent overnight in a dashboard. How do you investigate the root cause?",
        ],
    },
    "Cybersecurity Analyst (SOC / Blue Team)": {
        "domain": "Cybersecurity",
        "keywords": ("soc", "blue team", "cybersecurity analyst", "incident response", "siem"),
        "core_topics": [
            "SIEM Alert Triage & Log Correlation",
            "MITRE ATT&CK & Threat Hunting",
            "Phishing & Malware Containment",
            "Incident Response & False-Positive Reduction",
        ],
        "tech_fallbacks": [
            "When a SIEM raises a high-severity suspicious login and PowerShell execution alert, walk me through your triage and containment steps.",
            "How do you distinguish a true-positive lateral movement indicator from noisy benign admin activity in endpoint and firewall logs?",
        ],
    },
    "Ethical Hacker / Penetration Tester (Red Team)": {
        "domain": "Cybersecurity",
        "keywords": ("ethical hacker", "penetration tester", "pentester", "red team", "offsec", "appsec"),
        "core_topics": [
            "OWASP Top 10 & Web Exploitation",
            "Reconnaissance & Attack Surface Mapping",
            "Privilege Escalation & Active Directory",
            "Vulnerability Validation & Remediation Reporting",
        ],
        "tech_fallbacks": [
            "Walk me through your methodology from reconnaissance to reporting when testing a web application for broken access control and injection.",
            "After gaining initial low-privilege shell access on an internal host, what enumeration checks do you run to identify safe privilege escalation paths?",
        ],
    },
    "Network & Cloud Security Engineer": {
        "domain": "Cybersecurity",
        "keywords": ("network", "cloud security", "devsecops", "zero trust", "iam", "firewall"),
        "core_topics": [
            "Zero-Trust Architecture & Least-Privilege IAM",
            "VPC Segmentation, Firewalls & IDS/IPS",
            "TLS/PKI & Secrets Management",
            "Cloud Posture & Misconfiguration Hardening",
        ],
        "tech_fallbacks": [
            "How do you design least-privilege IAM roles and VPC network segmentation to isolate a sensitive database workload in the cloud?",
            "What packet-level and TLS checks would you inspect if users report intermittent handshake failures behind a reverse proxy or WAF?",
        ],
    },
    "Electronics & Communication Engineer (ECE)": {
        "domain": "Electronics & Hardware",
        "keywords": ("ece", "electronics & communication", "communication engineer", "rf", "signal processing"),
        "core_topics": [
            "Analog & Digital Signal Processing",
            "Modulation Schemes & Noise Margin",
            "Op-Amp / Filter Design & ADC/DAC Sampling",
            "Wired & Wireless Communication Protocols",
        ],
        "tech_fallbacks": [
            "How do aliasing, quantization noise, and Nyquist sampling rate affect your choice of anti-aliasing filter before an ADC?",
            "Compare amplitude, frequency, and phase modulation trade-offs when designing a noisy low-power wireless link.",
        ],
    },
    "Embedded Systems Engineer": {
        "domain": "Electronics & Hardware",
        "keywords": ("embedded", "firmware", "rtos", "microcontroller", "mcu", "bare-metal"),
        "core_topics": [
            "Interrupt Service Routines (ISR) & DMA",
            "RTOS Task Scheduling, Mutexes & Deadlocks",
            "SPI, I2C, UART & CAN Bus Debugging",
            "Flash/RAM Budgeting & Watchdog Recovery",
        ],
        "tech_fallbacks": [
            "Why should Interrupt Service Routines stay short, and how do you safely pass sensor data from an ISR to an RTOS task?",
            "If an I2C peripheral intermittently hangs or holds SDA low in firmware, how do you diagnose and recover the bus reliably?",
        ],
    },
    "VLSI / Digital Design Engineer": {
        "domain": "Electronics & Hardware",
        "keywords": ("vlsi", "digital design", "rtl", "verilog", "systemverilog", "asic", "fpga"),
        "core_topics": [
            "RTL Design (Verilog / SystemVerilog) & FSMs",
            "Static Timing Analysis (Setup & Hold Violations)",
            "Clock Domain Crossing (CDC) & Synchronizers",
            "Synthesis, Area, Power & Pipelining Trade-Offs",
        ],
        "tech_fallbacks": [
            "Explain the difference between setup time and hold time violations in Static Timing Analysis, and how you fix each in RTL or synthesis.",
            "How do you safely transfer a multi-bit control or data bus across two asynchronous clock domains without metastability?",
        ],
    },
    "Hardware Engineer / PCB Design": {
        "domain": "Electronics & Hardware",
        "keywords": ("hardware engineer", "pcb", "schematic", "signal integrity", "power integrity", "emi"),
        "core_topics": [
            "Schematic Capture & Decoupling / Power Integrity",
            "High-Speed Differential Pairs & Controlled Impedance",
            "Ground Planes, Return Paths & EMI/EMC",
            "Thermal Management & Board Bring-Up Testing",
        ],
        "tech_fallbacks": [
            "What layout rules do you follow for return paths, controlled impedance, and decoupling capacitors on a mixed-signal multi-layer PCB?",
            "During first board bring-up, a switching regulator shows excessive ripple and resets the MCU — how do you probe and fix it?",
        ],
    },
    "IoT Engineer": {
        "domain": "Electronics & Hardware",
        "keywords": ("iot", "internet of things", "mqtt", "lorawan", "ble", "edge"),
        "core_topics": [
            "Low-Power Edge Architecture & Sleep Budgeting",
            "MQTT / CoAP / BLE / LoRaWAN Connectivity",
            "Secure OTA Firmware Updates & Device Identity",
            "Sensor Calibration & Offline Edge Buffering",
        ],
        "tech_fallbacks": [
            "How do you budget battery life and design reliable MQTT/BLE reconnection when an IoT node operates over an unstable cellular or LoRa link?",
            "What cryptographic and rollback safeguards are needed for over-the-air (OTA) firmware updates on deployed IoT devices?",
        ],
    },
}


def resolve_role_profile(role: str) -> Tuple[str, Dict[str, Any]]:
    """Resolve role title to the closest domain profile (supporting custom roles cleanly)."""
    if role in ROLE_PROFILES:
        return role, ROLE_PROFILES[role]
    low = (role or "").lower().strip()
    for name, prof in ROLE_PROFILES.items():
        if any(kw in low for kw in prof["keywords"]):
            return name, prof
    return role or "Engineering Role", {
        "domain": "Custom",
        "keywords": (),
        "core_topics": [
            f"{role or 'Role'} Core Architecture",
            "Debugging & Failure Analysis",
            "System Trade-Offs & Testing",
        ],
        "tech_fallbacks": [
            f"How have you applied your core {role or 'engineering'} skills on a real project, and what technical trade-offs mattered most?",
            f"Walk me through a tough production or lab failure you debugged in a {role or 'technical'} build and how you verified the fix.",
        ],
    }


def compute_round_for_question(q_idx: int, max_questions: int, questions_per_round: int = 2) -> Tuple[int, int, int]:
    """Return (round_number 1..3, index_within_round 1..N, total_in_round) for question q_idx."""
    total = max(3, int(max_questions or 6))
    if questions_per_round > 0 and total == questions_per_round * 3:
        r1_end = questions_per_round
        r2_end = questions_per_round * 2
    else:
        r1_end = max(1, round(total / 3))
        r2_end = max(r1_end + 1, round((total * 2) / 3))
        if r2_end >= total:
            r2_end = max(r1_end + 1, total - 1)

    if q_idx <= r1_end:
        return 1, q_idx, r1_end
    if q_idx <= r2_end:
        return 2, q_idx - r1_end, r2_end - r1_end
    return 3, q_idx - r2_end, max(1, total - r2_end)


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
    """Generate the next 3-round question tailored to Round (1/2/3), Domain Role, Resume & JDs."""
    q_idx = len(sess.completed_questions) + 1
    round_num, in_round_idx, in_round_total = compute_round_for_question(
        q_idx, sess.max_questions, sess.questions_per_round
    )
    round_label = ROUND_LABELS[round_num]
    sess.current_round = round_num

    profile_name, profile = resolve_role_profile(sess.role)
    domain = profile["domain"]
    core_topics = profile["core_topics"]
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
        {"round": q.round_label, "topic": q.topic, "q": q.original_question, "resolved": q.resolved, "skipped": q.skipped}
        for q in sess.completed_questions[-4:]
    ]
    already_asked = [q.original_question for q in sess.completed_questions]

    # Calibrate difficulty dynamically
    diff = sess.difficulty
    if diff == "Adaptive":
        if round_num == 1:
            diff = "Medium"
        elif round_num == 2 and sess.completed_questions and sess.completed_questions[-1].resolved and sess.completed_questions[-1].recovery_step == 0:
            diff = "Hard"
        else:
            diff = "Medium"

    # Build round-specific instruction & deterministic fallback
    if round_num == 1:
        # ROUND 1: APTITUDE & SOFT SKILLS
        r1_themes = [
            ("Logical & Analytical Reasoning", "Problem Solving",
             f"Suppose you have two competing priorities on a {sess.role} deadline and limited time to test everything. How do you decide what to tackle first and communicate the trade-offs?"),
            ("Communication & Teamwork", "Communication",
             "Tell me about a time you had to explain a complex problem or disagreement clearly to a teammate or non-technical stakeholder. How did you align?"),
            ("Time Management & Situational Judgment", "Time Management",
             "Describe a situation where requirements changed mid-project under a tight deadline. How did you reorganize your plan and keep quality high?"),
        ]
        theme_topic, target_skill, fallback_q = r1_themes[(in_round_idx - 1) % len(r1_themes)]
        q_type = "aptitude"
        round_instruction = (
            f"ROUND 1 — APTITUDE & SOFT SKILLS. Focus on {theme_topic}: logical reasoning, analytical problem-solving scenarios, "
            f"communication clarity, teamwork, or time management tailored lightly to {sess.role}. Keep it 1-2 short spoken sentences."
        )
    elif round_num == 2:
        # ROUND 2: TECHNICAL ROUND (STRICTLY ROLE-SPECIFIC + RESUME/JD)
        q_type = "project" if (in_round_idx == 1 and projects and sess.interview_focus in ("resume_jd", "resume")) else "technical"
        target_skill = (
            skills[(in_round_idx - 1) % len(skills)]
            if (skills and sess.interview_focus != "role" and in_round_idx > 1)
            else (jd_reqs[0] if (jd_reqs and sess.interview_focus == "resume_jd" and in_round_idx == 2) else core_topics[(in_round_idx - 1) % len(core_topics)])
        )
        theme_topic = core_topics[(in_round_idx - 1) % len(core_topics)]
        if q_type == "project" and projects:
            p0 = projects[0]
            fallback_q = (
                f"I saw '{p0.get('title', 'your project')}' on your resume. "
                f"Walk me through the {sess.role} architecture you chose and one tough technical issue you debugged."
            )
            theme_topic = p0.get("title", theme_topic)
        else:
            fallbacks = profile["tech_fallbacks"]
            fallback_q = fallbacks[(in_round_idx - 1) % len(fallbacks)]

        round_instruction = (
            f"ROUND 2 — TECHNICAL ROUND ({domain} · {sess.role}). "
            f"Strictly ask a domain-specific technical question for {sess.role} covering {theme_topic} "
            f"(grounded in their resume projects/skills or JD requirements if relevant, NEVER drifting into unrelated domains). "
            f"Keep it 1-2 concise spoken sentences."
        )
    else:
        # ROUND 3: IN-PERSON / HR & FINAL PANEL ROUND
        is_closing_turn = in_round_idx == in_round_total
        q_type = "hr_panel"
        if is_closing_turn:
            theme_topic = "Candidate Questions & Closing"
            target_skill = "Role Fit & Curiosity"
            fallback_q = f"Before we wrap up your {sess.role} interview, do you have any questions for us about the role, team, or technical roadmap?"
            llm_ms = 0
            ctx = QuestionContext(
                question_id=f"q_{q_idx}",
                original_question=fallback_q,
                current_prompt=fallback_q,
                topic=theme_topic,
                skill_target=target_skill,
                difficulty=diff,
                question_type=q_type,
                round_number=round_num,
                round_label=round_label,
            )
            return ctx, llm_ms

        r3_themes = [
            ("Project Ownership & Pressure", "Ownership & Resilience",
             f"Tell me about a time a project or release didn't go as planned under pressure. What did you take ownership of, and what did you change afterward?"),
            ("Role Fit, Ethics & Career Goals", "Role Fit & Ethics",
             f"Why does this {sess.role} path excite you right now, and how would you handle being asked to ship something that cuts an engineering or security corner?"),
        ]
        theme_topic, target_skill, fallback_q = r3_themes[(in_round_idx - 1) % len(r3_themes)]
        round_instruction = (
            f"ROUND 3 — IN-PERSON / HR & FINAL PANEL ({sess.role}). Focus on {theme_topic}: role fit, career goals, "
            f"project ownership reflection, handling pressure/failures, or workplace ethics. Keep it 1-2 concise spoken sentences."
        )

    llm_q, llm_ms = ollama_client.generate_json(
        f"""You are CHARLIE, a senior interviewer conducting a fast-paced spoken 3-round interview.
Role: {sess.role} (Domain: {domain})
Current Round: {round_label} (Question {in_round_idx} of {in_round_total} in this round)
Difficulty: {diff}
Instruction: {round_instruction}
Candidate skills: {skills[:10]}
Candidate projects: {projects[:3]}
Target JDs ({len(jd_summaries) or 1}): {jd_summaries or [{'jobTitle': sess.role, 'requiredSkills': jd_reqs[:6]}]}
Active JD: {active_jd.get('jobTitle', sess.role)}
Cross-JD shared requirements: {shared_reqs[:5]}
Skill gaps: {skill_gaps[:4]}
Already asked (DO NOT repeat): {already_asked}
Recent memory: {recent_qa}

Keep the question natural, sharp, and 1-2 short spoken sentences max for low-latency TTS.
Return ONLY valid JSON:
{{"question": "...", "topic": "{theme_topic}", "skillTarget": "{target_skill}", "questionType": "{q_type}"}}""",
        temperature=0.32,
        timeout=14.0,
        max_tokens=200,
    )

    if llm_q and isinstance(llm_q.get("question"), str) and len(llm_q["question"].strip()) > 12:
        q_text = llm_q["question"].strip()
        topic = str(llm_q.get("topic") or theme_topic).strip()
        sk_target = str(llm_q.get("skillTarget") or target_skill).strip()
        qt = str(llm_q.get("questionType") or q_type).strip()
    else:
        q_text = fallback_q
        topic = theme_topic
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
        round_number=round_num,
        round_label=round_label,
    )
    return ctx, llm_ms


def generate_dynamic_scenario(sess: AdaptiveSession, ctx: QuestionContext, gap: str) -> Tuple[str, int]:
    """Generate a dynamic practical real-world scenario tailored to the domain role and JD."""
    skills = _candidate_skills(sess)
    _, profile = resolve_role_profile(sess.role)
    llm_sc, llm_ms = ollama_client.generate_json(
        f"""You are CHARLIE, helping a candidate understand a concept through a practical real-world scenario.
Role: {sess.role} (Domain: {profile['domain']})
Round: {ctx.round_label}
Topic: {ctx.topic} ({ctx.skill_target})
Original question: "{ctx.original_question}"
Identified knowledge gap: "{gap}"
Candidate skills: {skills[:8]}
Previous scenarios already used: {ctx.scenarios_asked}

Create ONE realistic, concise real-world {sess.role} scenario (2 short spoken sentences max) that guides them toward the core idea without giving away the answer.
Return ONLY valid JSON:
{{"scenarioQuestion": "..."}}""",
        temperature=0.35,
        timeout=14.0,
        max_tokens=180,
    )
    if llm_sc and isinstance(llm_sc.get("scenarioQuestion"), str) and len(llm_sc["scenarioQuestion"].strip()) > 15:
        return llm_sc["scenarioQuestion"].strip(), llm_ms

    fallback = (
        f"Let's make this concrete in a {sess.role} setting. Suppose {ctx.skill_target} works in basic checks "
        f"but fails under real load or edge-case inputs — what would you inspect first and why?"
    )
    return fallback, llm_ms

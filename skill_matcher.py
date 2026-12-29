"""Resume-to-JD skill matching engine with transparent score explanation."""

from __future__ import annotations

from typing import Any, Dict, List

from ollama_client import ollama_client


def _norm_set(items: List[str]) -> Dict[str, str]:
    return {str(x).strip().lower(): str(x).strip() for x in (items or []) if str(x).strip()}


def match_resume_to_jd(resume_parsed: Dict[str, Any], jd_parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Compare structured resume data against structured JD data."""
    res_pool = _norm_set(
        (resume_parsed.get("technicalSkills") or [])
        + (resume_parsed.get("programmingLanguages") or [])
        + (resume_parsed.get("frameworks") or [])
    )
    jd_req = _norm_set(
        (jd_parsed.get("requiredSkills") or [])
        + (jd_parsed.get("programmingLanguages") or [])
        + (jd_parsed.get("frameworks") or [])
        + (jd_parsed.get("tools") or [])
    )
    jd_pref = _norm_set(jd_parsed.get("preferredSkills") or [])

    matching_skills = [jd_req[k] for k in jd_req if k in res_pool]
    matching_pref = [jd_pref[k] for k in jd_pref if k in res_pool and k not in jd_req]
    missing_skills = [jd_req[k] for k in jd_req if k not in res_pool]
    additional_skills = [res_pool[k] for k in res_pool if k not in jd_req and k not in jd_pref]

    projects = resume_parsed.get("projects") or []
    relevant_projects: List[Dict[str, str]] = []
    jd_terms = set(jd_req.keys()) | set(jd_pref.keys()) | {
        str(c).lower() for c in (jd_parsed.get("technicalCompetencies") or [])
    }
    for proj in projects:
        title = str(proj.get("title", "")).strip()
        desc = str(proj.get("description", "")).strip()
        blob = f"{title} {desc}".lower()
        overlap = [t for t in jd_terms if len(t) > 2 and t in blob]
        if overlap or len(relevant_projects) < 2:
            relevant_projects.append({
                "title": title or "Project",
                "description": desc,
                "matchedTopics": overlap[:5],
            })

    # Transparent weighted relevance formula:
    # - 70% Required JD skill coverage
    # - 15% Preferred skill coverage
    # - 15% Project-to-JD alignment
    req_ratio = (len(matching_skills) / len(jd_req)) if jd_req else 0.7
    pref_ratio = (len(matching_pref) / len(jd_pref)) if jd_pref else req_ratio
    proj_aligned = sum(1 for p in relevant_projects if p.get("matchedTopics"))
    proj_ratio = min(1.0, proj_aligned / max(1, min(len(projects), 2))) if projects else 0.35

    relevance_score = round((req_ratio * 70) + (pref_ratio * 15) + (proj_ratio * 15))
    relevance_score = max(0, min(100, relevance_score))

    score_explanation = (
        f"Score ({relevance_score}/100) reflects document alignment only (not verified interview proficiency): "
        f"Required JD skill overlap {len(matching_skills)}/{max(len(jd_req), 1)} (70% weight), "
        f"Preferred skill overlap {len(matching_pref)}/{max(len(jd_pref), 1)} (15% weight), "
        f"and {proj_aligned} JD-aligned project(s) (15% weight)."
    )

    strong_competencies = matching_skills[:6] or list(res_pool.values())[:4]
    skill_gaps = missing_skills[:8]
    recommended_topics = [
        f"Practical architecture & failure modes in {s}" for s in skill_gaps[:4]
    ] or ["Deep-dive system design and trade-offs across your core projects"]

    # Ask Ollama for sharper personalized prep topics & difficulty suggestion if online
    job_title = jd_parsed.get("jobTitle") or "AI / Software Engineer"
    difficulty = "Hard" if relevance_score >= 78 else "Medium" if relevance_score >= 48 else "Foundational"
    main_topics = list(dict.fromkeys(
        (strong_competencies[:3] + skill_gaps[:3] + (jd_parsed.get("technicalCompetencies") or [])[:3])
    ))[:6]

    llm_summary, _ = ollama_client.generate_json(
        f"""Create a concise interview preparation summary comparing this candidate's resume to the target JD.
Role: {job_title}
Candidate matching skills: {matching_skills}
Missing JD skills: {missing_skills}
Projects: {[p.get('title') for p in relevant_projects]}

Note: Do NOT assume keyword matches prove proficiency; treat them as claims to verify in the interview.
Return ONLY valid JSON:
{{
  "recommendedTopics": ["topic1", "topic2", "topic3"],
  "mainTopics": ["topic1", "topic2", "topic3", "topic4"],
  "portfolioStrengths": ["strength1", "strength2"],
  "portfolioSuggestions": ["suggestion1", "suggestion2"]
}}""",
        temperature=0.2,
        timeout=16.0,
        max_tokens=500,
    )

    portfolio_strengths = [
        f"Covers {len(matching_skills)} required JD skill(s): {', '.join(matching_skills[:4])}" if matching_skills else "Demonstrates foundational engineering experience.",
        f"Includes {len(projects)} documented project(s) for practical verification." if projects else "Add concrete project case studies to strengthen evidence.",
    ]
    portfolio_suggestions = [
        "Verify every claimed skill with measurable benchmarks (latency, accuracy, throughput) rather than keyword lists.",
        f"Add a focused build covering missing JD area(s): {', '.join(skill_gaps[:3])}." if skill_gaps else "Document production failure modes and testing strategies for top projects.",
    ]

    if llm_summary:
        if isinstance(llm_summary.get("recommendedTopics"), list) and llm_summary["recommendedTopics"]:
            recommended_topics = [str(x) for x in llm_summary["recommendedTopics"][:5]]
        if isinstance(llm_summary.get("mainTopics"), list) and llm_summary["mainTopics"]:
            main_topics = [str(x) for x in llm_summary["mainTopics"][:6]]
        if isinstance(llm_summary.get("portfolioStrengths"), list) and llm_summary["portfolioStrengths"]:
            portfolio_strengths = [str(x) for x in llm_summary["portfolioStrengths"][:4]]
        if isinstance(llm_summary.get("portfolioSuggestions"), list) and llm_summary["portfolioSuggestions"]:
            portfolio_suggestions = [str(x) for x in llm_summary["portfolioSuggestions"][:4]]

    return {
        "matchingSkills": matching_skills + matching_pref,
        "missingSkills": missing_skills,
        "additionalSkills": additional_skills[:12],
        "relevantProjects": relevant_projects,
        "strongCompetencies": strong_competencies,
        "skillGaps": skill_gaps,
        "recommendedTopics": recommended_topics,
        "overallRelevanceScore": relevance_score,
        "scoreExplanation": score_explanation,
        "portfolioStrengths": portfolio_strengths,
        "portfolioSuggestions": portfolio_suggestions,
        "prepSummary": {
            "selectedRole": job_title,
            "candidateSkills": list(res_pool.values())[:14],
            "jdRequirements": list(jd_req.values())[:12],
            "difficulty": difficulty,
            "mainTopics": main_topics or ["Core Fundamentals", "Project Deep-Dive", "Problem Solving"],
            "suggestedQuestions": 6,
        },
    }


def match_resume_to_multiple_jds(resume_parsed: Dict[str, Any], jd_list: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compare 1 structured resume against 1 to 3 Job Descriptions and synthesize a unified prep plan."""
    clean_jds = [j for j in (jd_list or []) if isinstance(j, dict) and j][:3]
    if not clean_jds:
        clean_jds = [{}]
    if len(clean_jds) == 1:
        single = match_resume_to_jd(resume_parsed, clean_jds[0])
        single["jdCount"] = 1
        single["perJdMatches"] = [{
            "index": 0,
            "jobTitle": single["prepSummary"]["selectedRole"],
            "relevanceScore": single["overallRelevanceScore"],
            "matchingSkills": single["matchingSkills"],
            "missingSkills": single["missingSkills"],
            "scoreExplanation": single["scoreExplanation"],
        }]
        single["coreSharedRequirements"] = single["matchingSkills"][:6]
        return single

    per_jd: List[Dict[str, Any]] = []
    req_freq: Dict[str, int] = {}
    req_display: Dict[str, str] = {}
    all_matched: List[str] = []
    all_missing: List[str] = []
    all_proj: Dict[str, Dict[str, Any]] = {}
    all_rec_topics: List[str] = []
    all_strengths: List[str] = []
    all_suggestions: List[str] = []
    all_jd_reqs: List[str] = []
    titles: List[str] = []

    for idx, jd in enumerate(clean_jds):
        m = match_resume_to_jd(resume_parsed, jd)
        title = (jd.get("jobTitle") or f"Target Role #{idx + 1}").strip()
        titles.append(title)
        per_jd.append({
            "index": idx,
            "jobTitle": title,
            "relevanceScore": m["overallRelevanceScore"],
            "matchingSkills": m["matchingSkills"],
            "missingSkills": m["missingSkills"],
            "scoreExplanation": m["scoreExplanation"],
        })
        all_matched.extend(m["matchingSkills"])
        all_missing.extend(m["missingSkills"])
        all_rec_topics.extend(m["recommendedTopics"])
        all_strengths.extend(m["portfolioStrengths"])
        all_suggestions.extend(m["portfolioSuggestions"])
        all_jd_reqs.extend(m["prepSummary"]["jdRequirements"])
        for s in (jd.get("requiredSkills") or []) + (jd.get("programmingLanguages") or []) + (jd.get("frameworks") or []):
            k = str(s).strip().lower()
            if k:
                req_freq[k] = req_freq.get(k, 0) + 1
                req_display.setdefault(k, str(s).strip())
        for p in m.get("relevantProjects") or []:
            t = p.get("title") or "Project"
            if t not in all_proj:
                all_proj[t] = p

    shared_reqs = [req_display[k] for k, cnt in sorted(req_freq.items(), key=lambda x: (-x[1], x[0])) if cnt >= 2][:10]
    matching_unique = list(dict.fromkeys(all_matched))
    missing_unique = [s for s in dict.fromkeys(all_missing) if s.lower() not in {x.lower() for x in matching_unique}]
    avg_score = round(sum(x["relevanceScore"] for x in per_jd) / len(per_jd))
    combined_title = " / ".join(dict.fromkeys(titles))[:90]

    res_pool = _norm_set(
        (resume_parsed.get("technicalSkills") or [])
        + (resume_parsed.get("programmingLanguages") or [])
        + (resume_parsed.get("frameworks") or [])
    )
    additional_skills = [v for k, v in res_pool.items() if k not in req_freq][:12]
    difficulty = "Hard" if avg_score >= 78 else "Medium" if avg_score >= 48 else "Foundational"
    main_topics = list(dict.fromkeys(shared_reqs[:4] + matching_unique[:3] + missing_unique[:3]))[:8]

    per_str = "; ".join(f"JD #{x['index'] + 1} ({x['jobTitle']}): {x['relevanceScore']}%" for x in per_jd)
    explanation = (
        f"Multi-JD Combined Score ({avg_score}/100 across {len(per_jd)} JDs — document alignment only, not verified proficiency): "
        f"{per_str}."
    )

    return {
        "jdCount": len(per_jd),
        "perJdMatches": per_jd,
        "coreSharedRequirements": shared_reqs,
        "matchingSkills": matching_unique,
        "missingSkills": missing_unique[:10],
        "additionalSkills": additional_skills,
        "relevantProjects": list(all_proj.values())[:5],
        "strongCompetencies": matching_unique[:6] or list(res_pool.values())[:4],
        "skillGaps": missing_unique[:8],
        "recommendedTopics": list(dict.fromkeys(all_rec_topics))[:6],
        "overallRelevanceScore": avg_score,
        "scoreExplanation": explanation,
        "portfolioStrengths": list(dict.fromkeys(all_strengths))[:4],
        "portfolioSuggestions": list(dict.fromkeys(all_suggestions))[:4],
        "prepSummary": {
            "selectedRole": combined_title,
            "jdCount": len(per_jd),
            "targetRoles": titles,
            "candidateSkills": list(res_pool.values())[:16],
            "jdRequirements": list(dict.fromkeys(all_jd_reqs))[:16],
            "difficulty": difficulty,
            "mainTopics": main_topics or ["Cross-JD Core Skills", "Project Deep-Dive", "System Scenarios"],
            "suggestedQuestions": max(6, min(10, len(per_jd) * 2 + 2)),
        },
    }

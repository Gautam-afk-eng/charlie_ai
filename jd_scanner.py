"""Job Description (JD) scanner supporting PDF, DOCX, scanned images (OCR), and direct text."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from ollama_client import ollama_client
from resume_parser import (
    CONCEPT_TAXONOMY,
    FW_TAXONOMY,
    LANG_TAXONOMY,
    SOFT_TAXONOMY,
    _find_taxonomy_matches,
    extract_text_from_document,
)

TOOLS_TAXONOMY = [
    "Git", "Docker", "Kubernetes", "AWS", "Azure", "GCP", "Linux",
    "Jenkins", "GitHub Actions", "Terraform", "Postman", "Jira", "VS Code",
    "Power BI", "Tableau", "PostgreSQL", "MySQL", "MongoDB", "Redis",
]


def _heuristic_parse_jd(text: str) -> Dict[str, Any]:
    low = text.lower()
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    languages = _find_taxonomy_matches(low, LANG_TAXONOMY)
    frameworks = _find_taxonomy_matches(low, FW_TAXONOMY)
    tools = _find_taxonomy_matches(low, TOOLS_TAXONOMY)
    concepts = _find_taxonomy_matches(low, CONCEPT_TAXONOMY)
    soft_skills = _find_taxonomy_matches(low, SOFT_TAXONOMY)
    required_skills = list(dict.fromkeys(languages + frameworks + concepts))

    preferred_lines = [ln for ln in lines if re.search(r"\b(preferred|nice to have|bonus|plus|good to have)\b", ln, re.I)]
    preferred_skills = _find_taxonomy_matches(" ".join(preferred_lines).lower(), LANG_TAXONOMY + FW_TAXONOMY + CONCEPT_TAXONOMY)
    required_only = [s for s in required_skills if s not in preferred_skills] or required_skills

    resp_lines = [
        re.sub(r"^[-•*]+\s*", "", ln)
        for ln in lines
        if len(ln) > 22 and re.search(r"\b(build|design|develop|implement|maintain|collaborate|deploy|optimize|analyze|lead|manage|create)\b", ln, re.I)
    ]
    exp_lines = [
        ln for ln in lines
        if re.search(r"\b(\d+\+?\s*years?|fresher|entry[- ]level|bachelor|degree|experience in)\b", ln, re.I)
    ]

    title = ""
    for ln in lines[:5]:
        if 3 <= len(ln) <= 75 and not re.search(r"@|http|about us|equal opportunity", ln, re.I):
            title = re.sub(r"^(job title|role|position)\s*:\s*", "", ln, flags=re.I).strip()
            break

    return {
        "jobTitle": title or "Target Engineering Role",
        "requiredSkills": required_only[:16],
        "preferredSkills": preferred_skills[:10],
        "technicalCompetencies": concepts[:12] or required_only[:8],
        "responsibilities": resp_lines[:6],
        "programmingLanguages": languages,
        "frameworks": frameworks,
        "tools": tools,
        "experienceRequirements": exp_lines[:4],
        "softSkills": soft_skills or ["Communication", "Problem Solving"],
    }


def scan_jd_document(file_bytes: Optional[bytes] = None, filename: str = "", raw_text: str = "") -> Dict[str, Any]:
    """Scan a JD file or pasted text into structured JD intelligence."""
    if file_bytes:
        extracted_text, method = extract_text_from_document(file_bytes, filename)
    else:
        extracted_text, method = (raw_text or "").strip(), "direct_text"

    if not extracted_text:
        hint = (
            " Install PDF/DOCX/OCR dependencies from requirements.txt or paste text directly."
            if method in ("pdf_unavailable_or_unreadable", "docx_unavailable_or_unreadable", "ocr_unavailable")
            else ""
        )
        return {
            "ok": False,
            "error": f"Could not extract readable text from the job description ({method}).{hint}",
            "extractionMethod": method,
            "rawText": "",
        }

    parsed = _heuristic_parse_jd(extracted_text)

    llm_data, llm_ms = ollama_client.generate_json(
        f"""Extract structured Job Description (JD) intelligence from the text below. Only include details explicitly mentioned.
JD TEXT:
{extracted_text[:4500]}

Return ONLY valid JSON:
{{
  "jobTitle": "...",
  "requiredSkills": ["..."],
  "preferredSkills": ["..."],
  "technicalCompetencies": ["..."],
  "responsibilities": ["..."],
  "programmingLanguages": ["..."],
  "frameworks": ["..."],
  "tools": ["..."],
  "experienceRequirements": ["..."],
  "softSkills": ["..."]
}}""",
        temperature=0.1,
        timeout=24.0,
        max_tokens=850,
    )

    if llm_data:
        if isinstance(llm_data.get("jobTitle"), str) and llm_data["jobTitle"].strip():
            parsed["jobTitle"] = llm_data["jobTitle"].strip()
        for key in (
            "requiredSkills", "preferredSkills", "technicalCompetencies",
            "responsibilities", "programmingLanguages", "frameworks",
            "tools", "experienceRequirements", "softSkills",
        ):
            val = llm_data.get(key)
            if isinstance(val, list) and val:
                cleaned = [str(x).strip() for x in val if str(x).strip()]
                if cleaned:
                    merged = list(dict.fromkeys(cleaned + (parsed.get(key) or [])))
                    parsed[key] = merged[:16]

    return {
        "ok": True,
        "extractionMethod": method,
        "llmUsed": bool(llm_data),
        "llmLatencyMs": llm_ms,
        "rawText": extracted_text[:18000],
        "parsed": parsed,
    }

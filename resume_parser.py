"""Resume parsing engine supporting PDF, DOCX, TXT, and scanned images (OCR)."""

from __future__ import annotations

import io
import re
from typing import Any, Dict, List, Optional, Tuple

from ollama_client import ollama_client

_OCR_INSTANCE = None

LANG_TAXONOMY = [
    "Python", "JavaScript", "TypeScript", "Java", "C++", "C", "C#", "Go",
    "Rust", "SQL", "HTML", "CSS", "R", "MATLAB", "Kotlin", "Swift",
]
FW_TAXONOMY = [
    "React", "Next.js", "Angular", "Vue", "Node.js", "Express", "FastAPI",
    "Django", "Flask", "Spring Boot", "PyTorch", "TensorFlow", "Keras",
    "Scikit-learn", "Hugging Face", "LangChain", "OpenCV", "YOLO", "Ultralytics",
    "Faster-Whisper", "Tailwind", "Docker", "Kubernetes", "PostgreSQL",
    "MySQL", "MongoDB", "Redis", "AWS", "Azure", "GCP", "Pandas", "NumPy",
    "Power BI", "Tableau", "Git", "CI/CD", "Linux",
]
CONCEPT_TAXONOMY = [
    "Machine Learning", "Deep Learning", "NLP", "LLM", "RAG", "OCR",
    "Computer Vision", "Data Structures", "Algorithms", "System Design",
    "REST API", "GraphQL", "WebSockets", "Microservices", "Cybersecurity",
    "Unit Testing", "MLOps", "Fine-tuning", "Prompt Engineering",
]
SOFT_TAXONOMY = [
    "Leadership", "Communication", "Teamwork", "Problem Solving", "Mentoring",
    "Stakeholder Management", "Agile", "Presentation", "Ownership", "Collaboration",
]


def _get_ocr():
    global _OCR_INSTANCE
    if _OCR_INSTANCE is None:
        try:
            from rapidocr import RapidOCR
            _OCR_INSTANCE = RapidOCR()
        except Exception:
            from rapidocr_onnxruntime import RapidOCR
            _OCR_INSTANCE = RapidOCR()
    return _OCR_INSTANCE


def ocr_image_bytes(image_bytes: bytes) -> Tuple[str, str]:
    """Run OCR on PNG/JPG bytes via RapidOCR -> EasyOCR -> PyTesseract fallback."""
    try:
        import numpy as np
        from PIL import Image
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        arr = np.array(img)
    except Exception:
        return "", "ocr_unavailable"

    try:
        ocr = _get_ocr()
        out = ocr(arr)
        lines: List[str] = []
        if hasattr(out, "txts") and out.txts:
            lines = [str(t).strip() for t in out.txts if str(t).strip()]
        else:
            result = out[0] if isinstance(out, tuple) and len(out) >= 1 else out
            if result:
                lines = [str(item[1]).strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
        if lines:
            return "\n".join(lines), "rapidocr"
    except Exception:
        pass

    try:
        import easyocr
        reader = easyocr.Reader(["en"], gpu=False, verbose=False)
        lines = [str(t).strip() for t in reader.readtext(arr, detail=0) if str(t).strip()]
        if lines:
            return "\n".join(lines), "easyocr"
    except Exception:
        pass

    try:
        import pytesseract
        txt = (pytesseract.image_to_string(img) or "").strip()
        if txt:
            return txt, "pytesseract"
    except Exception:
        pass

    return "", "ocr_unavailable"


def extract_text_from_document(file_bytes: bytes, filename: str) -> Tuple[str, str]:
    """Extract clean text from PDF, DOCX, scanned images, or plain text.

    Returns (extracted_text, extraction_method).
    """
    name = (filename or "").lower().strip()

    if name.endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp")):
        text, ocr_method = ocr_image_bytes(file_bytes)
        return text, ocr_method

    if name.endswith(".pdf"):
        text_parts: List[str] = []
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(file_bytes))
            for page in reader.pages[:15]:
                txt = (page.extract_text() or "").strip()
                if txt:
                    text_parts.append(txt)
            joined = "\n".join(text_parts).strip()
            if len(joined) >= 60:
                return joined, "pypdf"
            # Scanned PDF fallback 1: extract embedded images and run OCR
            ocr_pages: List[str] = []
            for page in reader.pages[:6]:
                for img_file in getattr(page, "images", []):
                    try:
                        ocr_txt, _ = ocr_image_bytes(img_file.data)
                        if ocr_txt:
                            ocr_pages.append(ocr_txt)
                    except Exception:
                        continue
            if ocr_pages:
                return "\n".join(ocr_pages).strip(), "pdf_ocr"
            if joined:
                return joined, "pypdf"
        except Exception:
            pass

        # Scanned PDF fallback 2: render pages via PyMuPDF and run OCR
        try:
            try:
                import pymupdf as fitz
            except ImportError:
                import fitz
            doc = fitz.open(stream=file_bytes, filetype="pdf")
            fitz_text = [page.get_text().strip() for page in doc[:15] if page.get_text().strip()]
            joined_fitz = "\n".join(fitz_text).strip()
            if len(joined_fitz) >= 60:
                return joined_fitz, "pymupdf"
            ocr_pages = []
            for page in doc[:6]:
                pix = page.get_pixmap(dpi=160)
                ocr_txt, _ = ocr_image_bytes(pix.tobytes("png"))
                if ocr_txt:
                    ocr_pages.append(ocr_txt)
            if ocr_pages:
                return "\n".join(ocr_pages).strip(), "pymupdf_ocr"
        except Exception:
            pass
        return "", "pdf_unavailable_or_unreadable"

    if name.endswith(".docx"):
        try:
            import docx
            doc = docx.Document(io.BytesIO(file_bytes))
            chunks = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    row_txt = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                    if row_txt:
                        chunks.append(row_txt)
            return "\n".join(chunks).strip(), "python_docx"
        except Exception:
            pass
        return "", "docx_unavailable_or_unreadable"

    decoded = file_bytes.decode("utf-8", errors="ignore").strip()
    return decoded, "plain_text"


def _find_taxonomy_matches(text_lower: str, pool: List[str]) -> List[str]:
    found: List[str] = []
    for item in pool:
        escaped = re.escape(item.lower())
        pattern = rf"(?<![a-z0-9]){escaped}(?![a-z0-9])" if len(item) <= 3 else escaped
        if re.search(pattern, text_lower):
            found.append(item)
    return found


def _heuristic_parse_resume(text: str) -> Dict[str, Any]:
    low = text.lower()
    languages = _find_taxonomy_matches(low, LANG_TAXONOMY)
    frameworks = _find_taxonomy_matches(low, FW_TAXONOMY)
    concepts = _find_taxonomy_matches(low, CONCEPT_TAXONOMY)
    soft_skills = _find_taxonomy_matches(low, SOFT_TAXONOMY)
    technical_skills = list(dict.fromkeys(languages + frameworks + concepts))

    email_m = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    phone_m = re.search(r"(\+?\d[\d\s\-()]{7,16}\d)", text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    edu_lines = [ln for ln in lines if re.search(r"\b(b\.?tech|b\.?e|m\.?tech|b\.?sc|m\.?sc|bachelor|master|university|college|institute|cgpa|gpa)\b", ln, re.I)]
    proj_lines = [ln for ln in lines if re.search(r"\b(project|built|developed|created|designed|implemented|architecture|pipeline|engine|model|platform|app)\b", ln, re.I)]
    intern_lines = [ln for ln in lines if re.search(r"\b(intern|internship|trainee)\b", ln, re.I)]
    exp_lines = [ln for ln in lines if re.search(r"\b(experience|engineer|developer|analyst|worked at|company|role)\b", ln, re.I)]
    cert_lines = [ln for ln in lines if re.search(r"\b(certif|coursera|udemy|aws certified|google|microsoft|nvidia)\b", ln, re.I)]
    ach_lines = [ln for ln in lines if re.search(r"\b(achiev|winner|hackathon|finalist|award|rank|scholarship|published)\b", ln, re.I)]

    projects = []
    for i, ln in enumerate(proj_lines[:6]):
        clean = re.sub(r"^[-•*]+\s*", "", ln)
        parts = re.split(r"[:\-–|]", clean, maxsplit=1)
        projects.append({
            "title": parts[0].strip()[:70] if len(parts) > 1 else f"Project {i + 1}",
            "description": parts[1].strip() if len(parts) > 1 else clean,
        })

    return {
        "candidateInfo": {
            "name": lines[0][:60] if lines and len(lines[0]) < 60 else "",
            "email": email_m.group(0) if email_m else "",
            "phone": phone_m.group(0).strip() if phone_m else "",
        },
        "education": edu_lines[:3],
        "technicalSkills": technical_skills,
        "programmingLanguages": languages,
        "frameworks": frameworks,
        "softSkills": soft_skills or ["Communication", "Problem Solving"],
        "projects": projects,
        "internships": [re.sub(r"^[-•*]+\s*", "", x) for x in intern_lines[:4]],
        "experience": [re.sub(r"^[-•*]+\s*", "", x) for x in exp_lines[:4]],
        "certifications": [re.sub(r"^[-•*]+\s*", "", x) for x in cert_lines[:5]],
        "achievements": [re.sub(r"^[-•*]+\s*", "", x) for x in ach_lines[:5]],
    }


def parse_resume_document(file_bytes: Optional[bytes] = None, filename: str = "", raw_text: str = "") -> Dict[str, Any]:
    """Parse resume file or text into structured candidate intelligence."""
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
            "error": f"Could not extract readable text from the uploaded resume ({method}).{hint}",
            "extractionMethod": method,
            "rawText": "",
        }

    parsed = _heuristic_parse_resume(extracted_text)

    llm_data, llm_ms = ollama_client.generate_json(
        f"""Extract structured resume intelligence from the following text. Only include facts actually present in the text.
RESUME TEXT:
{extracted_text[:4500]}

Return ONLY valid JSON:
{{
  "candidateInfo": {{"name": "", "email": "", "phone": ""}},
  "education": ["degree/institution"],
  "technicalSkills": ["skill1", "skill2"],
  "programmingLanguages": ["Python"],
  "frameworks": ["PyTorch"],
  "softSkills": ["Communication"],
  "projects": [{{"title": "...", "description": "..."}}],
  "internships": ["..."],
  "experience": ["..."],
  "certifications": ["..."],
  "achievements": ["..."]
}}""",
        temperature=0.1,
        timeout=24.0,
        max_tokens=900,
    )

    if llm_data:
        for list_key in (
            "education", "technicalSkills", "programmingLanguages", "frameworks",
            "softSkills", "internships", "experience", "certifications", "achievements",
        ):
            val = llm_data.get(list_key)
            if isinstance(val, list) and val:
                cleaned = [str(x).strip() for x in val if str(x).strip()]
                if cleaned:
                    # Merge deterministic matches with LLM extraction for completeness
                    merged = list(dict.fromkeys(cleaned + (parsed.get(list_key) or [])))
                    parsed[list_key] = merged[:18]
        if isinstance(llm_data.get("projects"), list) and llm_data["projects"]:
            projs = [
                {"title": str(p.get("title", "")).strip(), "description": str(p.get("description", "")).strip()}
                for p in llm_data["projects"]
                if isinstance(p, dict) and (p.get("title") or p.get("description"))
            ]
            if projs:
                parsed["projects"] = projs[:8]
        ci = llm_data.get("candidateInfo")
        if isinstance(ci, dict):
            for k in ("name", "email", "phone"):
                if str(ci.get(k, "")).strip():
                    parsed["candidateInfo"][k] = str(ci[k]).strip()

    return {
        "ok": True,
        "extractionMethod": method,
        "llmUsed": bool(llm_data),
        "llmLatencyMs": llm_ms,
        "rawText": extracted_text[:18000],
        "parsed": parsed,
    }

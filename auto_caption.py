"""
Auto-caption generator for Unacademy Centre, Chhatrapati Sambhajinagar (@unacademy_chh.sambhajinagar).

Uses Gemini Vision when GEMINI_API_KEY is available, with a local Tesseract OCR +
education topic-rule fallback when no API key is configured.
"""

import base64
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import requests

GEMINI_MODEL = os.getenv("GEMINI_CAPTION_MODEL", "gemini-2.5-flash")
CONTACT_PHONE = "+91 9011800027"

TOPIC_RULES: list[tuple[list[str], str, list[str]]] = [
    (["neet", "mbbs", "medical", "biology", "doctor"], "neet", ["#NEETPrep", "#NEETUG", "#MedicalAspirants"]),
    (["jee", "iit", "nit", "engineering", "physics", "maths"], "jee", ["#JEEPrep", "#IITJEE", "#EngineeringAspirants"]),
    (["mht-cet", "mhtcet", "cet"], "cet", ["#MHTCET", "#MaharashtraCET", "#CETPrep"]),
    (["foundation", "olympiad", "ntse", "class 8", "class 9", "class 10"], "foundation", ["#FoundationBatch", "#Class9", "#Class10"]),
    (["unsat", "scholarship", "test", "mock"], "scholarship", ["#UNSAT", "#ScholarshipTest", "#UnacademyCentre"]),
    (["result", "topper", "rank", "air", "score", "congratulations"], "result", ["#StudentSuccess", "#UnacademyResults", "#Toppers"]),
    (["admission", "batch", "enroll", "enrol", "registration", "demo"], "admission", ["#AdmissionsOpen", "#NewBatch", "#OfflineCoaching"]),
    (["board", "10th", "12th", "cbse", "ssc", "hsc"], "boards", ["#BoardExams", "#Class12", "#Class10"]),
]


def clean_topic_from_filename(image_path: Path) -> str:
    stem = re.sub(r"^[0-9]+[-_ ]*", "", image_path.stem)
    stem = re.sub(r"[-_]+", " ", stem).strip()
    return stem.title() if stem else "Unacademy Centre Chh. Sambhajinagar"


def extract_ocr_text(image_path: Path) -> str:
    if not shutil.which("tesseract"):
        return ""
    try:
        proc = subprocess.run(
            ["tesseract", str(image_path), "stdout", "--psm", "6"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        return (proc.stdout or "").strip()
    except Exception:
        return ""


def generate_with_gemini(image_path: Path, api_key: str) -> Optional[dict[str, str]]:
    img_b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    prompt = (
        "You write Instagram captions for Unacademy Centre, Chhatrapati Sambhajinagar "
        "(@unacademy_chh.sambhajinagar). Look closely at the attached post image and return JSON with "
        'keys "caption" and "alt_text".\n'
        "Rules for caption:\n"
        "- Line 1: A clear, student-and-parent-friendly hook matching the exact topic/batch/date in the image.\n"
        "- Body: 1-2 short paragraphs summarizing the key offer, batch, exam (NEET/JEE/MHT-CET/Foundation), "
        "or takeaway shown in the image without inventing numbers or claims not visible.\n"
        f"- CTA: Invite students/parents in Chhatrapati Sambhajinagar to DM us or call {CONTACT_PHONE} for "
        "counselling and batch details.\n"
        "- Finish with 4 relevant hashtags on their own line (always include #UnacademyCSN and "
        "#ChhatrapatiSambhajinagar, never #viral or #fyp).\n"
        "- Never use em dashes or AI buzzwords like delve, elevate, game-changer, unlock, unleash.\n"
        "- Never include URLs in the caption."
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    resp = requests.post(
        url,
        params={"key": api_key},
        json={
            "contents": [{
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/jpeg", "data": img_b64}},
                ]
            }],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.5},
        },
        timeout=45,
    )
    if not resp.ok:
        print(f"[auto_caption] Gemini API warning ({resp.status_code}): {resp.text[:200]}")
        return None
    try:
        raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(raw_text)
        if parsed.get("caption"):
            return {
                "caption": parsed["caption"].strip(),
                "alt_text": parsed.get("alt_text", "").strip(),
            }
    except Exception as exc:
        print(f"[auto_caption] Gemini parse warning: {exc}")
    return None


def generate_with_ocr_rules(image_path: Path) -> dict[str, str]:
    topic_label = clean_topic_from_filename(image_path)
    ocr_text = extract_ocr_text(image_path)
    combined = f"{topic_label} {ocr_text}".lower()

    matched_category = "general"
    extra_tags = ["#NEETPrep", "#JEEPrep", "#OfflineCoaching"]
    for keywords, category, tags in TOPIC_RULES:
        if any(kw in combined for kw in keywords):
            matched_category = category
            extra_tags = tags
            break

    hashtags = ["#UnacademyCSN", "#ChhatrapatiSambhajinagar"]
    for tag in extra_tags:
        if tag not in hashtags:
            hashtags.append(tag)
        if len(hashtags) == 4:
            break

    snippet = ""
    if ocr_text:
        clean_ocr = re.sub(r"\s+", " ", ocr_text).strip()
        words = [w for w in clean_ocr.split() if len(w) <= 24]
        if len(words) >= 4:
            snippet = " ".join(words[:18]).rstrip(".,;:") + "."

    if matched_category == "neet":
        hook = f"{topic_label} at Unacademy Centre, Chhatrapati Sambhajinagar."
        body = (f"{snippet} " if snippet else "") + (
            "Structured offline NEET preparation with experienced faculty, regular mock tests, "
            "and dedicated doubt-solving sessions."
        )
    elif matched_category == "jee":
        hook = f"{topic_label} for IIT-JEE aspirants in Chhatrapati Sambhajinagar."
        body = (f"{snippet} " if snippet else "") + (
            "Build strong concepts in Physics, Chemistry, and Mathematics with offline classroom "
            "mentoring and test series."
        )
    elif matched_category == "cet":
        hook = f"{topic_label} for MHT-CET aspirants."
        body = (f"{snippet} " if snippet else "") + (
            "Focused speed, accuracy, and board-aligned practice at Unacademy Centre, Chh. Sambhajinagar."
        )
    elif matched_category == "foundation":
        hook = f"{topic_label}: strong fundamentals start early."
        body = (f"{snippet} " if snippet else "") + (
            "Classroom coaching for Classes 8 to 10 covering Boards, Olympiads, and early NEET/JEE foundations."
        )
    elif matched_category == "scholarship":
        hook = f"{topic_label} at Unacademy Centre, Chh. Sambhajinagar."
        body = (f"{snippet} " if snippet else "") + (
            "Test your preparation level and check scholarship eligibility for upcoming offline batches."
        )
    elif matched_category == "result":
        hook = f"Proud moment at Unacademy Centre, Chhatrapati Sambhajinagar: {topic_label}."
        body = (f"{snippet} " if snippet else "") + (
            "Consistent hard work, daily practice, and personal mentorship make the difference."
        )
    elif matched_category == "admission":
        hook = f"{topic_label} at Unacademy Centre, Chhatrapati Sambhajinagar."
        body = (f"{snippet} " if snippet else "") + (
            "Visit our Chh. Sambhajinagar centre for academic counselling, batch timings, and demo class details."
        )
    else:
        hook = f"{topic_label} | Unacademy Centre, Chhatrapati Sambhajinagar."
        body = (f"{snippet} " if snippet else "") + (
            "Offline classroom coaching, regular assessments, and personal mentorship for NEET, JEE, MHT-CET, and Foundation."
        )

    cta = f"DM us or call {CONTACT_PHONE} for batch details and academic counselling."
    caption = f"{hook}\n\n{body}\n\n{cta}\n\n{' '.join(hashtags)}"
    alt_text = f"Unacademy Centre Chhatrapati Sambhajinagar Instagram post about {topic_label}."
    return {"caption": caption, "alt_text": alt_text}


def generate_caption_for_image(image_path: Path) -> dict[str, str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key:
        result = generate_with_gemini(image_path, api_key)
        if result:
            return result
    return generate_with_ocr_rules(image_path)

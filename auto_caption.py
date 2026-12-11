"""
Auto-caption generator for Unacademy Centre, Chhatrapati Sambhajinagar (@unacademy_chh.sambhajinagar).

Uses Gemini Vision when GEMINI_API_KEY is available, with a Tesseract OCR +
topic-aware rule fallback when no API key is configured.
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
    (["scholarship", "90%"], "scholarship", ["#UnacademyScholarship", "#NEETPrep", "#JEEPrep"]),
    (["demo class", "free offline demo"], "demo", ["#FreeDemoClass", "#OfflineCoaching", "#NEETJEE"]),
    (["dropper", "repeater"], "dropper", ["#NEETDropper", "#JEERepeater", "#RankBooster"]),
    (["counselling", "1-on-1"], "counselling", ["#AcademicCounselling", "#ParentsGuide", "#NEETJEE"]),
    (["test series", "aits"], "test_series", ["#TestSeries", "#NEETMocks", "#JEEMocks"]),
    (["visit unacademy", "centre"], "centre", ["#UnacademySambhajinagar", "#OfflineCoaching", "#LetsCrackIt"]),
    (["organic", "sn1", "sn2", "named reaction", "aldol", "cannizzaro"], "organic", ["#OrganicChemistry", "#JEEPrep", "#NEETPrep"]),
    (["electrostatics", "optics", "mechanics", "newton", "rotational", "thermodynamics", "numerical"], "physics", ["#JEEPhysics", "#NEETPhysics", "#PhysicsTips"]),
    (["biology", "ncert", "mitosis", "meiosis", "mitochondria", "dna", "cardiac", "plant hormone"], "biology", ["#NEETBiology", "#NCERTBiology", "#NEETUG"]),
    (["calculus", "maths", "high-yield", "high yield"], "maths", ["#JEEMaths", "#JEEMain2027", "#IITJEE"]),
    (["inorganic", "periodic", "bonding", "vsepr", "mole", "electrochemistry"], "chemistry", ["#ChemistryPrep", "#JEENEET", "#NEET2027"]),
    (["mht-cet", "mht cet", "cet"], "cet", ["#MHTCET", "#MaharashtraCET", "#JEEMain"]),
    (["foundation", "class 8", "class 9", "class 10"], "foundation", ["#FoundationBatch", "#Class9", "#Class10"]),
    (["board", "class 12"], "boards", ["#Class12Boards", "#NEET2027", "#JEE2027"]),
    (["myth", "16-hour", "16 hour"], "myth", ["#MythVsReality", "#SmartStudy", "#NEETJEE"]),
    (["burnout", "consistency", "low mock", "mindset", "study buddy", "post exam", "sunday mock"], "mindset", ["#AspirantMindset", "#StudentLife", "#LetsCrackIt"]),
    (["parent"], "parents", ["#ParentsGuide", "#NEETJourney", "#JEEJourney"]),
    (["mock", "omr", "negative marking", "error notebook", "mistake", "spaced", "exemplar", "exam", "toolkit"], "strategy", ["#ExamStrategy", "#TopperHabits", "#NEETJEE"]),
    (["neet"], "neet", ["#NEET2027", "#NEETUG", "#MedicalAspirants"]),
    (["jee"], "jee", ["#IITJEE2027", "#JEEMain", "#EngineeringAspirants"]),
]

NOISE_PATTERNS = (
    "unacademy",
    "9011800027",
    "letscrackit",
    "sambhajinagar",
    "mht-cet",
    "foundation",
    "what you get",
)


def clean_topic_from_filename(image_path: Path) -> str:
    stem = re.sub(r"^[0-9]+[-_ ]*(edu|promo|other)[-_ ]*", "", image_path.stem, flags=re.I)
    stem = re.sub(r"^[0-9]+[-_ ]*", "", stem)
    stem = re.sub(r"[-_]+", " ", stem).strip()
    # Fix common uppercase acronyms
    replacements = {
        "Neet": "NEET",
        "Jee": "JEE",
        "Ncert": "NCERT",
        "Sn1": "SN1",
        "Sn2": "SN2",
        "Dna": "DNA",
        "Vsepr": "VSEPR",
        "Moi": "MOI",
        "Mht Cet": "MHT-CET",
        "Pyqs": "PYQs",
        "Omr": "OMR",
        "Fbd": "FBD",
        "Aits": "AITS",
        "Unsat": "Scholarship Test",
    }
    title = stem.title() if stem else "Unacademy Centre Chh. Sambhajinagar"
    for src, dst in replacements.items():
        title = re.sub(rf"\b{re.escape(src)}\b", dst, title)
    return title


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


def summarize_ocr_lines(ocr_text: str) -> str:
    if not ocr_text:
        return ""
    kept: list[str] = []
    for raw_line in ocr_text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip(" |-•●✓")
        if len(line) < 18:
            continue
        low = line.lower()
        if any(pat in low for pat in NOISE_PATTERNS):
            continue
        if re.fullmatch(r"[A-Z0-9 •.%+\-=/]+", line) and len(line) < 28:
            continue
        kept.append(line.rstrip(".,;:"))
        if len(kept) >= 2:
            break
    if not kept:
        return ""
    return ". ".join(kept) + "."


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
    ocr_summary = summarize_ocr_lines(ocr_text)
    stem_low = image_path.stem.lower()
    combined = f"{stem_low} {topic_label} {ocr_summary}".lower()

    matched_category = "general"
    extra_tags = ["#NEETPrep", "#JEEPrep"]
    # Check filename + topic first for category-specific tags, then OCR summary
    for target in (f"{stem_low} {topic_label}".lower(), combined):
        found = False
        for keywords, category, tags in TOPIC_RULES:
            if any(kw in target for kw in keywords):
                matched_category = category
                extra_tags = tags
                found = True
                break
        if found:
            break

    hashtags = ["#UnacademyCSN", "#ChhatrapatiSambhajinagar"]
    for tag in extra_tags:
        if tag not in hashtags:
            hashtags.append(tag)
        if len(hashtags) == 4:
            break

    if "_promo_" in stem_low:
        is_promo, is_other = True, False
    elif "_other_" in stem_low:
        is_promo, is_other = False, True
    elif "_edu_" in stem_low:
        is_promo, is_other = False, False
    else:
        is_promo = matched_category in ("scholarship", "demo", "dropper", "counselling", "test_series", "centre")
        is_other = matched_category in ("myth", "mindset", "parents")

    if is_promo:
        hook = f"{topic_label} at Unacademy Centre, Chhatrapati Sambhajinagar."
        body = (
            ocr_summary + " " if ocr_summary else ""
        ) + "Structured offline classroom mentoring, daily doubt counters, and regular NTA-pattern tests built for serious aspirants."
        cta = f"Call or WhatsApp {CONTACT_PHONE} or DM us to book your counselling slot."
    elif is_other:
        hook = f"{topic_label}: a quick reminder for every JEE & NEET aspirant."
        body = (
            ocr_summary + " " if ocr_summary else ""
        ) + "Steady daily habits and calm execution always beat last-minute panic."
        cta = f"Save this post and share it with your study partner! Connect with Unacademy CSN at {CONTACT_PHONE}."
    else:
        hook = f"{topic_label} — quick revision guide for JEE & NEET."
        body = (
            ocr_summary + " " if ocr_summary else ""
        ) + "Keep this high-yield concept checklist handy for your next mock test and daily NCERT revision."
        cta = f"Save this post for revision! For offline batch details in Chh. Sambhajinagar, call {CONTACT_PHONE}."

    caption = f"{hook}\n\n{body}\n\n{cta}\n\n{' '.join(hashtags)}"
    alt_text = f"Unacademy Centre Chhatrapati Sambhajinagar Instagram graphic on {topic_label}."
    return {"caption": caption, "alt_text": alt_text}


def generate_caption_for_image(image_path: Path) -> dict[str, str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key:
        result = generate_with_gemini(image_path, api_key)
        if result:
            return result
    return generate_with_ocr_rules(image_path)

# Unacademy CSN Instagram Auto-Poster (`@unacademy_chh.sambhajinagar`)

Automated **every-2-days** Instagram posting pipeline for **Unacademy Centre, Chhatrapati Sambhajinagar** using **GitHub Actions** and Meta's **Instagram API (Unified Login)** — no Facebook Page link required.

## Schedule & Content Mix
- **50 Branded Graphics** in `unacademy csn posts/` (`1080 × 1350` PNGs, 30 Educational + 10 Promotional + 10 Other) and Instagram-ready JPEGs in `posts/ready/`.
- **Cadence:** Publishes **1 post every 2 days at 6:00 PM IST (`12:30 UTC`)** automatically (`POST_INTERVAL_DAYS=2` enforced in IST by `publish_agent.py`).
- **Auto-Captioning:** `auto_caption.py` automatically reads each graphic via Tesseract OCR (or Gemini Vision when `GEMINI_API_KEY` is configured) and generates a tailored caption + hashtags right before publishing.

## GitHub Secrets
- `IG_USER_ID` — Instagram Business Account ID (`17841472815206817`)
- `IG_ACCESS_TOKEN` — Meta Unified Login System-User Access Token
- `GEMINI_API_KEY` *(optional)* — For Gemini Vision captions (falls back to Tesseract OCR + Unacademy CSN rules)

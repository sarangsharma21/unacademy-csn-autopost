# Unacademy CSN Instagram Auto-Poster (`@unacademy_chh.sambhajinagar`)

Automated Instagram posting pipeline for **Unacademy Centre, Chhatrapati Sambhajinagar** using **GitHub Actions** and Meta's **Instagram API with Instagram Login** (`graph.instagram.com`) — no Facebook Page link required.

## How It Works
1. Drop raw `.png`, `.jpg`, or `.webp` graphics into `posts/raw/` (or add entries directly to `queue.json` for single images, carousels, or Reels).
2. On schedule (daily at **6:00 PM IST / 12:30 UTC**) or manual trigger (`workflow_dispatch`):
   - `prepare_images.py` converts images to Instagram-compliant sRGB JPEGs (`posts/ready/`).
   - `publish_agent.py` auto-generates captions (using Gemini Vision if `GEMINI_API_KEY` is set, or OCR + topic rules otherwise) when `caption` is blank.
   - Publishes the next pending post to `@unacademy_chh.sambhajinagar` via `graph.instagram.com` and records the result in `queue.json`.

## GitHub Secrets Required
- `IG_USER_ID` — Instagram account numeric ID for `@unacademy_chh.sambhajinagar`
- `IG_ACCESS_TOKEN` — Long-lived Instagram User Access Token (`IG...`)
- `GEMINI_API_KEY` *(optional)* — For AI vision-based captions
- `GH_PAT` *(optional)* — Fine-grained GitHub PAT with `Secrets: Read and write` so `refresh-token.yml` auto-updates `IG_ACCESS_TOKEN` every month
- `CLOUDINARY_CLOUD_NAME` & `CLOUDINARY_UPLOAD_PRESET` *(optional)* — Required only if you make this repo private

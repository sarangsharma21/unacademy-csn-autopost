"""
Unacademy Centre, Chh. Sambhajinagar (@unacademy_chh.sambhajinagar)
Autonomous Instagram Posting Agent for GitHub Actions.

Uses the official Instagram API with Instagram Login (graph.instagram.com)
which works with Professional (Business/Creator) accounts without requiring a
linked Facebook Page. Also supports standard graph.facebook.com tokens if used.

Supports:
- Single image posts ("image": "posts/ready/foo.jpg")
- Carousel posts ("images": ["posts/ready/1.jpg", "posts/ready/2.jpg"])
- Reels ("video": "https://.../reel.mp4" or "posts/ready/reel.mp4")

Media hosting (when passing local files):
1. Public GitHub Raw URL (default when repository is public)
2. Cloudinary Free Tier (set CLOUDINARY_CLOUD_NAME + CLOUDINARY_UPLOAD_PRESET
   if you keep the GitHub repository private)
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

import requests
from PIL import Image

from auto_caption import generate_caption_for_image

BASE_DIR = Path(__file__).resolve().parent
QUEUE_FILE = BASE_DIR / os.getenv("QUEUE_FILE", "queue.json")
READY_DIR = BASE_DIR / "posts" / "ready"
API_VERSION = os.getenv("IG_API_VERSION", "v21.0")
POST_INTERVAL_DAYS = int(os.getenv("POST_INTERVAL_DAYS", "2"))
IST = timezone(timedelta(hours=5, minutes=30))
CONTAINER_POLL_SECONDS = 5
CONTAINER_MAX_WAIT_SECONDS = 120


def load_queue(queue_path: Path) -> list[dict[str, Any]]:
    if not queue_path.exists():
        return []
    with open(queue_path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_queue(queue_path: Path, queue: list[dict[str, Any]]) -> None:
    with open(queue_path, "w", encoding="utf-8") as f:
        json.dump(queue, f, indent=2, ensure_ascii=False)
        f.write("\n")


def sync_new_images(queue: list[dict[str, Any]]) -> bool:
    """Auto-discover any new JPEGs in posts/ready/ not yet tracked in queue.json."""
    if not READY_DIR.exists():
        return False
    known_paths: set[str] = set()
    for item in queue:
        if item.get("image"):
            known_paths.add(item["image"].replace("\\", "/"))
        for img in item.get("images", []) or []:
            known_paths.add(img.replace("\\", "/"))

    existing_ids = {item.get("id", "") for item in queue}
    added = False

    for jpg in sorted(READY_DIR.glob("*.jpg")):
        rel = f"posts/ready/{jpg.name}"
        if rel in known_paths:
            continue
        base_id = jpg.stem.lower().replace(" ", "_")
        post_id = base_id
        suffix = 2
        while post_id in existing_ids:
            post_id = f"{base_id}_{suffix}"
            suffix += 1
        existing_ids.add(post_id)
        known_paths.add(rel)
        queue.append({
            "id": post_id,
            "image": rel,
            "caption": "",
            "alt_text": "",
            "status": "pending",
            "scheduled_for": "",
        })
        added = True
        print(f"[sync] Discovered new post image: {rel} -> queued as {post_id}")
    return added


def resolve_api_host(access_token: str) -> str:
    explicit = os.getenv("IG_API_HOST", "").strip()
    if explicit:
        return explicit.rstrip("/")
    # Meta Graph / Unified Login System-User tokens start with "EA..." (e.g. EAA, EAG)
    # and use graph.facebook.com; standalone Instagram Login tokens start with "IG...".
    if access_token.startswith("EA"):
        return "https://graph.facebook.com"
    return "https://graph.instagram.com"


def validate_jpeg(image_path: Path) -> tuple[int, int, int]:
    if not image_path.exists():
        raise FileNotFoundError(f"Post image missing: {image_path}")
    size_bytes = image_path.stat().st_size
    if size_bytes > 8 * 1024 * 1024:
        raise ValueError(f"{image_path.name} is {size_bytes} bytes (max 8 MB)")
    with Image.open(image_path) as img:
        if img.format != "JPEG":
            raise ValueError(
                f"{image_path.name} has format {img.format}, but Instagram requires JPEG. "
                "Run `python prepare_images.py` first."
            )
        w, h = img.size
        ratio = w / h
        if not (0.80 <= ratio <= 1.91):
            raise ValueError(
                f"{image_path.name} aspect ratio {ratio:.2f} is outside [0.80, 1.91]. "
                "Run `python prepare_images.py` first."
            )
    return w, h, size_bytes


def get_last_published_date_ist(queue: list[dict[str, Any]]) -> Optional[datetime.date]:
    """Return the most recent published_at date in IST across all queue items."""
    dates = []
    for item in queue:
        ts = item.get("published_at")
        if not ts:
            continue
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        dates.append(dt.astimezone(IST).date())
    return max(dates) if dates else None


def is_interval_due(queue: list[dict[str, Any]], interval_days: int) -> tuple[bool, str]:
    """Enforce N-day spacing between published posts in IST."""
    last_date = get_last_published_date_ist(queue)
    if last_date is None:
        return True, "No posts published yet; first post is due immediately."
    today_ist = datetime.now(IST).date()
    days_since = (today_ist - last_date).days
    next_due = last_date + timedelta(days=interval_days)
    if days_since >= interval_days:
        return True, f"Last posted on {last_date} ({days_since} days ago >= {interval_days}). Due today ({today_ist})."
    remaining = interval_days - days_since
    return False, f"Last posted on {last_date} ({days_since} day(s) ago). Next post due in {remaining} day(s) on {next_due}."


def is_due(item: dict[str, Any], now_utc: datetime) -> bool:
    if item.get("status") != "pending":
        return False
    sched = (item.get("scheduled_for") or "").strip()
    if not sched:
        return True
    parsed = datetime.fromisoformat(sched.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed <= now_utc


def select_next_post(
    queue: list[dict[str, Any]], post_id: Optional[str] = None
) -> Optional[dict[str, Any]]:
    if post_id:
        for item in queue:
            if item.get("id") == post_id:
                return item
        raise ValueError(f"Post id '{post_id}' not found in queue.json")
    now_utc = datetime.now(timezone.utc)
    for item in queue:
        if is_due(item, now_utc):
            return item
    return None


def upload_to_cloudinary(media_path: Path, resource_type: str = "image") -> str:
    cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
    upload_preset = os.getenv("CLOUDINARY_UPLOAD_PRESET", "").strip()
    if not (cloud_name and upload_preset):
        raise RuntimeError(
            "CLOUDINARY_CLOUD_NAME and CLOUDINARY_UPLOAD_PRESET must both be set."
        )
    url = f"https://api.cloudinary.com/v1_1/{cloud_name}/{resource_type}/upload"
    with open(media_path, "rb") as f:
        resp = requests.post(
            url,
            data={"upload_preset": upload_preset},
            files={"file": f},
            timeout=90,
        )
    if not resp.ok:
        raise RuntimeError(f"Cloudinary upload failed ({resp.status_code}): {resp.text}")
    return resp.json()["secure_url"]


def build_public_media_url(rel_or_url: str, abs_path: Optional[Path], resource_type: str = "image") -> str:
    if rel_or_url.startswith(("http://", "https://")):
        return rel_or_url

    if abs_path is None:
        abs_path = BASE_DIR / rel_or_url

    if os.getenv("CLOUDINARY_CLOUD_NAME") and os.getenv("CLOUDINARY_UPLOAD_PRESET"):
        return upload_to_cloudinary(abs_path, resource_type=resource_type)

    base = os.getenv("PUBLIC_MEDIA_BASE_URL", "").strip().rstrip("/")
    if not base:
        repo = os.getenv("GITHUB_REPOSITORY", "").strip()
        ref = os.getenv("GITHUB_REF_NAME", "main").strip() or "main"
        if not repo:
            raise RuntimeError(
                "No public media URL source configured. Push to a public GitHub repo, "
                "set PUBLIC_MEDIA_BASE_URL, or configure Cloudinary secrets."
            )
        base = f"https://raw.githubusercontent.com/{repo}/{ref}"

    encoded_rel = "/".join(quote(part) for part in rel_or_url.replace("\\", "/").lstrip("/").split("/"))
    return f"{base}/{encoded_rel}"


def wait_for_container(api_host: str, container_id: str, access_token: str) -> None:
    deadline = time.time() + CONTAINER_MAX_WAIT_SECONDS
    while time.time() < deadline:
        resp = requests.get(
            f"{api_host}/{API_VERSION}/{container_id}",
            params={"fields": "status_code,status", "access_token": access_token},
            timeout=30,
        )
        if not resp.ok:
            raise RuntimeError(f"Container status check failed ({resp.status_code}): {resp.text}")
        payload = resp.json()
        status = payload.get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Media container failed with status={status}: {payload}")
        print(f"[wait] Container {container_id} status={status}; polling again in {CONTAINER_POLL_SECONDS}s...")
        time.sleep(CONTAINER_POLL_SECONDS)
    raise TimeoutError(f"Media container {container_id} did not finish within {CONTAINER_MAX_WAIT_SECONDS}s")


def publish_container(api_host: str, ig_user_id: str, access_token: str, creation_id: str) -> str:
    wait_for_container(api_host, creation_id, access_token)
    resp = requests.post(
        f"{api_host}/{API_VERSION}/{ig_user_id}/media_publish",
        data={"creation_id": creation_id, "access_token": access_token},
        timeout=45,
    )
    if not resp.ok:
        raise RuntimeError(f"Media publish failed ({resp.status_code}): {resp.text}")
    media_id = resp.json()["id"]
    print(f"[SUCCESS] Published Instagram post ID: {media_id}")
    return media_id


def create_single_image_container(
    api_host: str,
    ig_user_id: str,
    access_token: str,
    image_url: str,
    caption: str,
    alt_text: str = "",
    is_carousel_item: bool = False,
) -> str:
    head = requests.head(image_url, allow_redirects=True, timeout=20)
    if head.status_code >= 400:
        raise RuntimeError(
            f"Public image URL returned HTTP {head.status_code} ({image_url}). "
            "Ensure the repository is public or PUBLIC_MEDIA_BASE_URL is configured."
        )

    payload: dict[str, Any] = {
        "image_url": image_url,
        "access_token": access_token,
    }
    if is_carousel_item:
        payload["is_carousel_item"] = "true"
    else:
        payload["caption"] = caption

    resp = requests.post(
        f"{api_host}/{API_VERSION}/{ig_user_id}/media",
        data=payload,
        timeout=45,
    )
    if not resp.ok:
        raise RuntimeError(f"Image container creation failed ({resp.status_code}): {resp.text}")
    return resp.json()["id"]


def publish_post(ig_user_id: str, access_token: str, post: dict[str, Any]) -> str:
    api_host = resolve_api_host(access_token)
    caption = post.get("caption", "")
    alt_text = post.get("alt_text", "")

    if post.get("video"):
        video_ref = post["video"]
        video_url = build_public_media_url(video_ref, None if video_ref.startswith("http") else BASE_DIR / video_ref, "video")
        print(f"[publish] Creating REELS container via {api_host}...")
        resp = requests.post(
            f"{api_host}/{API_VERSION}/{ig_user_id}/media",
            data={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "access_token": access_token,
            },
            timeout=60,
        )
        if not resp.ok:
            raise RuntimeError(f"Reels container creation failed ({resp.status_code}): {resp.text}")
        return publish_container(api_host, ig_user_id, access_token, resp.json()["id"])

    if post.get("images"):
        children_ids = []
        for img_ref in post["images"]:
            img_url = build_public_media_url(img_ref, None if img_ref.startswith("http") else BASE_DIR / img_ref, "image")
            cid = create_single_image_container(
                api_host, ig_user_id, access_token, img_url, "", "", is_carousel_item=True
            )
            wait_for_container(api_host, cid, access_token)
            children_ids.append(cid)
        print(f"[publish] Creating CAROUSEL container ({len(children_ids)} slides) via {api_host}...")
        resp = requests.post(
            f"{api_host}/{API_VERSION}/{ig_user_id}/media",
            data={
                "media_type": "CAROUSEL",
                "children": ",".join(children_ids),
                "caption": caption,
                "access_token": access_token,
            },
            timeout=45,
        )
        if not resp.ok:
            raise RuntimeError(f"Carousel container creation failed ({resp.status_code}): {resp.text}")
        return publish_container(api_host, ig_user_id, access_token, resp.json()["id"])

    img_ref = post["image"]
    img_url = build_public_media_url(img_ref, None if img_ref.startswith("http") else BASE_DIR / img_ref, "image")
    print(f"[publish] Creating IMAGE container via {api_host}...")
    cid = create_single_image_container(
        api_host, ig_user_id, access_token, img_url, caption, alt_text=alt_text
    )
    return publish_container(api_host, ig_user_id, access_token, cid)


def refresh_ig_login_token(access_token: str, write_github_env: bool = False) -> str:
    """Refresh a long-lived graph.instagram.com token (valid 60 days)."""
    if access_token.startswith("EA"):
        print("Token is a Meta Graph / System-User token (EA...); ig_refresh_token rotation is not needed.")
        return access_token
    resp = requests.get(
        "https://graph.instagram.com/refresh_access_token",
        params={"grant_type": "ig_refresh_token", "access_token": access_token},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    new_token = data["access_token"]
    expires_days = int(data.get("expires_in", 0)) // 86400
    print(f"Token refreshed successfully. Valid for ~{expires_days} days.")
    if write_github_env and os.getenv("GITHUB_ENV"):
        print(f"::add-mask::{new_token}")
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as env_file:
            env_file.write(f"REFRESHED_IG_TOKEN={new_token}\n")
    return new_token


def verify_credentials(ig_user_id: str, access_token: str) -> None:
    api_host = resolve_api_host(access_token)
    resp = requests.get(
        f"{api_host}/{API_VERSION}/{ig_user_id}",
        params={"fields": "id,username", "access_token": access_token},
        timeout=30,
    )
    if not resp.ok:
        raise RuntimeError(f"Credential check failed ({resp.status_code}): {resp.text}")
    info = resp.json()
    print(f"Verified Instagram account: @{info.get('username', '?')} (id={info.get('id', ig_user_id)}) via {api_host}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Unacademy CSN Instagram Auto-Publisher")
    parser.add_argument("--dry-run", action="store_true", help="Validate queue and image without posting")
    parser.add_argument("--force", action="store_true", help="Bypass the 2-day interval check")
    parser.add_argument("--post-id", default="", help="Optional specific post id from queue.json")
    parser.add_argument("--refresh-token", action="store_true", help="Refresh long-lived Instagram token")
    parser.add_argument("--write-github-env", action="store_true", help="Export refreshed token to GITHUB_ENV (masked)")
    args = parser.parse_args()

    access_token = os.getenv("IG_ACCESS_TOKEN", "").strip()
    ig_user_id = os.getenv("IG_USER_ID", "").strip()

    if args.refresh_token:
        if not access_token:
            print("ERROR: IG_ACCESS_TOKEN is required for --refresh-token", file=sys.stderr)
            return 1
        refresh_ig_login_token(access_token, write_github_env=args.write_github_env)
        return 0

    queue = load_queue(QUEUE_FILE)
    if sync_new_images(queue) and not args.dry_run:
        save_queue(QUEUE_FILE, queue)

    due, schedule_msg = is_interval_due(queue, POST_INTERVAL_DAYS)
    print(f"[schedule] {schedule_msg}")
    if not due and not args.force and not args.post_id and not args.dry_run:
        print("[skip] Interval has not elapsed yet. Nothing to post today.")
        return 0

    post = select_next_post(queue, args.post_id or None)
    if not post:
        if args.dry_run and ig_user_id and access_token:
            verify_credentials(ig_user_id, access_token)
        print("No pending due posts in queue.json. Nothing to publish today.")
        return 0

    # Validate local images if applicable
    local_images: list[str] = []
    if post.get("image") and not post["image"].startswith("http"):
        local_images.append(post["image"])
    for img in post.get("images", []) or []:
        if not img.startswith("http"):
            local_images.append(img)

    for rel_img in local_images:
        w, h, size_bytes = validate_jpeg(BASE_DIR / rel_img)
        print(f"[validate] {rel_img}: {w}x{h}, {size_bytes // 1024} KB, JPEG")

    if not (post.get("caption") or "").strip():
        first_local = BASE_DIR / local_images[0] if local_images else None
        if first_local and first_local.exists():
            print(f"[auto_caption] Generating caption & hashtags for {post['id']}...")
            generated = generate_caption_for_image(first_local)
            post["caption"] = generated["caption"]
            if not (post.get("alt_text") or "").strip() and generated.get("alt_text"):
                post["alt_text"] = generated["alt_text"]

    print("=" * 64)
    print(f"Selected post : {post['id']}")
    print(f"Caption preview:\n{post.get('caption', '')}\n")
    print("=" * 64)

    if args.dry_run:
        if ig_user_id and access_token:
            verify_credentials(ig_user_id, access_token)
        print("[DRY RUN] Validation passed. No post was published and queue.json was not modified.")
        return 0

    if not ig_user_id or not access_token:
        print("ERROR: Missing IG_USER_ID or IG_ACCESS_TOKEN environment variables.", file=sys.stderr)
        return 1

    media_id = publish_post(ig_user_id=ig_user_id, access_token=access_token, post=post)
    post["status"] = "published"
    post["published_at"] = datetime.now(timezone.utc).isoformat()
    post["ig_media_id"] = media_id
    save_queue(QUEUE_FILE, queue)
    print("Updated queue.json with published status.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

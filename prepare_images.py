"""
Prepare raw post images in posts/raw/ into Instagram Graph API-compliant JPEGs in posts/ready/.

Meta's Instagram API requires:
- Format: JPEG (PNG/WebP are rejected with HTTP 400)
- Color space: sRGB (RGB)
- File size: <= 8 MB
- Width: 320 px to 1440 px
- Aspect ratio (width / height): between 0.80 (4:5) and 1.91 (1.91:1)
"""

from pathlib import Path
from PIL import Image, ImageOps

BASE_DIR = Path(__file__).resolve().parent
RAW_DIRS = [BASE_DIR / "posts" / "raw", BASE_DIR / "unacademy csn posts"]
READY_DIR = BASE_DIR / "posts" / "ready"

SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
MIN_ASPECT = 0.80
MAX_ASPECT = 1.91
MAX_WIDTH = 1440
MIN_WIDTH = 320
MAX_BYTES = 8 * 1024 * 1024
CANVAS_BG = (15, 23, 42)  # Deep slate navy for clean padding


def to_rgb(img: Image.Image) -> Image.Image:
    """Flatten transparency onto dark slate and convert to sRGB."""
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, CANVAS_BG)
        bg.paste(rgba, mask=rgba.split()[3])
        return bg
    return img.convert("RGB")


def enforce_aspect_and_size(img: Image.Image) -> Image.Image:
    """Pad to valid Instagram aspect ratio [0.80, 1.91] if needed, and clamp width."""
    w, h = img.size
    ratio = w / h

    if ratio < MIN_ASPECT:
        target_w = int(round(h * MIN_ASPECT))
        canvas = Image.new("RGB", (target_w, h), CANVAS_BG)
        canvas.paste(img, ((target_w - w) // 2, 0))
        img = canvas
    elif ratio > MAX_ASPECT:
        target_h = int(round(w / MAX_ASPECT))
        canvas = Image.new("RGB", (w, target_h), CANVAS_BG)
        canvas.paste(img, (0, (target_h - h) // 2))
        img = canvas

    w, h = img.size
    if w > MAX_WIDTH:
        new_h = int(round(h * (MAX_WIDTH / w)))
        img = img.resize((MAX_WIDTH, new_h), Image.Resampling.LANCZOS)
    elif w < MIN_WIDTH:
        new_h = int(round(h * (MIN_WIDTH / w)))
        img = img.resize((MIN_WIDTH, new_h), Image.Resampling.LANCZOS)

    return img


def save_compliant_jpeg(img: Image.Image, dest_path: Path) -> int:
    """Save JPEG under 8 MB, stepping down quality if needed."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    for quality in (92, 85, 78, 70):
        img.save(dest_path, format="JPEG", quality=quality, optimize=True, progressive=True)
        size = dest_path.stat().st_size
        if size <= MAX_BYTES:
            return size
    return dest_path.stat().st_size


def prepare_all() -> int:
    for d in RAW_DIRS:
        d.mkdir(parents=True, exist_ok=True)
    READY_DIR.mkdir(parents=True, exist_ok=True)

    raw_files = sorted(
        p
        for raw_dir in RAW_DIRS
        for p in raw_dir.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS
    )
    if not raw_files:
        print("No raw images found in posts/raw/ or 'unacademy csn posts/'.")
        return 0

    converted = 0
    for src in raw_files:
        dest = READY_DIR / f"{src.stem}.jpg"
        if dest.exists() and dest.stat().st_mtime >= src.stat().st_mtime:
            continue
        with Image.open(src) as im:
            rgb = to_rgb(im)
            fitted = enforce_aspect_and_size(rgb)
            size_bytes = save_compliant_jpeg(fitted, dest)
            w, h = fitted.size
        print(f"[prepare] {src.name} -> {dest.name} ({w}x{h}, {size_bytes // 1024} KB)")
        converted += 1

    print(f"Prepared {converted} image(s) into posts/ready/.")
    return converted


if __name__ == "__main__":
    prepare_all()

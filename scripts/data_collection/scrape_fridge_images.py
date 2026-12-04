"""
Collect refrigerator-interior photographs from Wikimedia Commons.

Images are saved to data/fridge_dataset/images.
Metadata (source, author, license, dimensions, etc.) is saved to metadata.csv.

This script does not modify or delete data/images.
"""

import csv
import hashlib
import io
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from PIL import Image, UnidentifiedImageError


ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT / "data" / "fridge_dataset"
IMAGE_DIR = OUTPUT_DIR / "images"
METADATA_FILE = OUTPUT_DIR / "metadata.csv"

API_URL = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = (
    "LebaneseMealGroceryPlannerDatasetCollector/1.0 "
    "(educational project; contact: add-your-contact-email)"
)

TARGET_IMAGES = 100
DELAY_SECONDS = 3
MAX_SEARCH_RESULTS_PER_QUERY = 50
MIN_WIDTH = 640
MIN_HEIGHT = 400
MAX_FILE_SIZE = 15 * 1024 * 1024

SEARCH_QUERIES = [
    "refrigerator interior food",
    "open fridge with food",
    "refrigerator shelves vegetables",
    "fridge stocked with groceries",
    "inside refrigerator vegetables fruit",
    "refrigerator food containers shelves",
]

# Only accept licenses with reuse permissions. Preserve the exact license
# and author metadata in the CSV; check each file page before redistribution.
ALLOWED_LICENSE_TERMS = (
    "creative commons attribution",
    "creative commons attribution-sharealike",
    "cc by",
    "cc by-sa",
    "public domain",
    "cc0",
)

session = requests.Session()
session.headers.update({"User-Agent": USER_AGENT})


def pause():
    """Wait between API/download tasks to avoid sending rapid requests."""
    time.sleep(DELAY_SECONDS)


def clean_text(value):
    value = re.sub(r"<[^>]+>", " ", str(value or ""))
    return re.sub(r"\s+", " ", value).strip()


def get_metadata_value(extmetadata, key):
    item = extmetadata.get(key, {})
    return clean_text(item.get("value", "")) if isinstance(item, dict) else ""


def license_is_reusable(license_name, license_url):
    text = f"{license_name} {license_url}".lower()
    return any(term in text for term in ALLOWED_LICENSE_TERMS)


def load_existing_hashes():
    hashes = set()
    if METADATA_FILE.exists():
        with METADATA_FILE.open("r", newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                if row.get("sha1"):
                    hashes.add(row["sha1"])
    return hashes


def search_commons(query):
    params = {
        "action": "query",
        "generator": "search",
        "gsrsearch": query,
        "gsrnamespace": 6,
        "gsrlimit": MAX_SEARCH_RESULTS_PER_QUERY,
        "prop": "imageinfo",
        "iiprop": "url|size|mime|sha1|extmetadata",
        "iiurlwidth": 1280,
        "format": "json",
        "maxlag": 5,
    }
    response = session.get(API_URL, params=params, timeout=40)
    response.raise_for_status()
    data = response.json()
    pages = data.get("query", {}).get("pages", {})
    return list(pages.values())


def download_image(url):
    response = session.get(url, timeout=60, stream=True)
    response.raise_for_status()

    content = bytearray()
    for chunk in response.iter_content(chunk_size=64 * 1024):
        if chunk:
            content.extend(chunk)
            if len(content) > MAX_FILE_SIZE:
                raise ValueError("Image exceeds maximum file size")
    return bytes(content)


def main():
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    existing_hashes = load_existing_hashes()
    csv_exists = METADATA_FILE.exists()
    saved_count = len(list(IMAGE_DIR.glob("*")))

    fieldnames = [
        "filename", "title", "source_page", "image_url", "author",
        "license_name", "license_url", "description", "width", "height",
        "mime", "sha1", "search_query",
    ]

    print(f"Target: {TARGET_IMAGES} images")
    print(f"Already in folder: {saved_count}")
    print(f"Delay after each API/download task: {DELAY_SECONDS} seconds")
    print("Starting Wikimedia Commons collection...")

    with METADATA_FILE.open("a", newline="", encoding="utf-8-sig") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        if not csv_exists:
            writer.writeheader()

        for query in SEARCH_QUERIES:
            if saved_count >= TARGET_IMAGES:
                break

            print(f"\nSearching: {query}")
            try:
                pages = search_commons(query)
            except (requests.RequestException, ValueError) as exc:
                print(f"Search failed: {exc}")
                pause()
                continue
            pause()

            for page in pages:
                if saved_count >= TARGET_IMAGES:
                    break

                title = page.get("title", "unknown")
                imageinfo = page.get("imageinfo") or []
                if not imageinfo:
                    continue

                info = imageinfo[0]
                mime = info.get("mime", "")
                width = int(info.get("width", 0) or 0)
                height = int(info.get("height", 0) or 0)
                size = int(info.get("size", 0) or 0)
                sha1 = info.get("sha1", "")

                if not mime.startswith("image/"):
                    continue
                if width < MIN_WIDTH or height < MIN_HEIGHT:
                    continue
                if size > MAX_FILE_SIZE:
                    continue
                if sha1 and sha1 in existing_hashes:
                    continue

                extmetadata = info.get("extmetadata", {})
                license_name = get_metadata_value(extmetadata, "LicenseShortName")
                license_url = get_metadata_value(extmetadata, "LicenseUrl")
                if not license_is_reusable(license_name, license_url):
                    print(f"Skipped (license not verified): {title}")
                    continue

                image_url = info.get("thumburl") or info.get("url")
                source_page = "https://commons.wikimedia.org/wiki/" + title.replace(" ", "_")
                if not image_url or urlparse(image_url).scheme != "https":
                    continue

                safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(title).stem)[:70]
                filename = f"{saved_count + 1:04d}_{safe_stem}.jpg"
                destination = IMAGE_DIR / filename

                try:
                    raw = download_image(image_url)
                    # Verify that the downloaded bytes are a valid image.
                    with Image.open(io.BytesIO(raw)) as img:
                        img.verify()
                    with Image.open(io.BytesIO(raw)) as img:
                        img = img.convert("RGB")
                        img.save(destination, format="JPEG", quality=92, optimize=True)

                    author = get_metadata_value(extmetadata, "Artist")
                    description = get_metadata_value(extmetadata, "ImageDescription")
                    writer.writerow({
                        "filename": filename,
                        "title": title,
                        "source_page": source_page,
                        "image_url": image_url,
                        "author": author,
                        "license_name": license_name,
                        "license_url": license_url,
                        "description": description,
                        "width": width,
                        "height": height,
                        "mime": mime,
                        "sha1": sha1,
                        "search_query": query,
                    })
                    csvfile.flush()

                    if sha1:
                        existing_hashes.add(sha1)
                    saved_count += 1
                    print(f"Saved {saved_count}/{TARGET_IMAGES}: {filename}")

                except (
                    requests.RequestException,
                    UnidentifiedImageError,
                    OSError,
                    ValueError,
                ) as exc:
                    print(f"Skipped {title}: {exc}")
                finally:
                    pause()

    print("\nCollection finished.")
    print(f"Images saved: {saved_count}")
    print(f"Image folder: {IMAGE_DIR}")
    print(f"Metadata file: {METADATA_FILE}")
    print("Review every image manually: search results may include irrelevant pictures.")


if __name__ == "__main__":
    main()

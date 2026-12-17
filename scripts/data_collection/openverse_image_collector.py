
import csv
import io
import json
import time
import logging
from pathlib import Path
from urllib.parse import urlparse

import requests
from PIL import Image
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


# ==========================================
# CONFIGURATION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

OUTPUT_DIR = PROJECT_ROOT / "data" / "images" / "openverse"
METADATA_FILE = OUTPUT_DIR / "metadata.csv"

API_URL = "https://api.openverse.org/v1/images/"

SEARCH_QUERIES = [
    "fridge full of food",
    "open refrigerator vegetables",
    "food inside refrigerator",
    "vegetables in fridge",
    "fruits in refrigerator",
    "meat inside refrigerator",
    "eggs milk cheese refrigerator",
    "fresh vegetables kitchen",
    "food pantry ingredients",
]

# Maximum results per search query
MAX_RESULTS_PER_QUERY = 15

# Delay between API requests
API_DELAY = 3

# Delay between image downloads
DOWNLOAD_DELAY = 2

# Maximum image size
MAX_IMAGE_SIZE_MB = 15

# Only these licenses are included by default.
# Check the license conditions before using images
# for model training or redistribution.
ALLOWED_LICENSES = "cc0,by"

# Request settings
TIMEOUT = (15, 90)

# ==========================================
# LOGGING
# ==========================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger(__name__)

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ==========================================
# HTTP SESSION WITH RETRIES
# ==========================================

session = requests.Session()

retry_strategy = Retry(
    total=4,
    connect=4,
    read=4,
    backoff_factor=3,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["GET"],
    respect_retry_after_header=True,
)

adapter = HTTPAdapter(max_retries=retry_strategy)

session.mount("https://", adapter)

session.headers.update({
    "User-Agent": "LebaneseMealGroceryPlanner/1.0"
})


# ==========================================
# METADATA
# ==========================================

def load_existing_ids():
    existing = set()

    if METADATA_FILE.exists():
        with open(
            METADATA_FILE,
            "r",
            encoding="utf-8",
            newline=""
        ) as file:
            reader = csv.DictReader(file)

            for row in reader:
                existing.add(row["image_id"])

    return existing


def initialize_csv():
    if not METADATA_FILE.exists():
        with open(
            METADATA_FILE,
            "w",
            encoding="utf-8",
            newline=""
        ) as file:

            writer = csv.writer(file)

            writer.writerow([
                "image_id",
                "query",
                "title",
                "creator",
                "creator_url",
                "image_url",
                "source_url",
                "license",
                "license_version",
                "license_url",
                "attribution",
                "local_path",
            ])


# ==========================================
# SEARCH OPENVERSE
# ==========================================

def search_images(query, page=1):

    params = {
        "q": query,
        "page": page,
        "page_size": min(MAX_RESULTS_PER_QUERY, 20),
        "license": ALLOWED_LICENSES,
        "filter_dead": "true",
        "mature": "false",
    }

    try:
        response = session.get(
            API_URL,
            params=params,
            timeout=TIMEOUT
        )

        response.raise_for_status()

        return response.json().get("results", [])

    except requests.RequestException as error:
        logger.error("Search failed for %s: %s", query, error)
        return []


# ==========================================
# DOWNLOAD IMAGE
# ==========================================

def download_image(item, query_folder):

    image_id = item.get("id")

    if not image_id:
        return None

    image_url = item.get("url")

    if not image_url:
        return None

    destination = query_folder / f"{image_id}.jpg"

    if destination.exists():
        logger.info("Already downloaded: %s", image_id)
        return None

    try:
        response = session.get(
            image_url,
            timeout=TIMEOUT,
            stream=True
        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if not content_type.startswith("image/"):
            logger.warning("Not an image: %s", image_url)
            return None

        max_bytes = MAX_IMAGE_SIZE_MB * 1024 * 1024

        content = bytearray()

        for chunk in response.iter_content(8192):

            if not chunk:
                continue

            content.extend(chunk)

            if len(content) > max_bytes:
                logger.warning("Image too large: %s", image_id)
                return None

        # Validate image before saving
        with Image.open(io.BytesIO(content)) as image:

            image.verify()

        with Image.open(io.BytesIO(content)) as image:

            image = image.convert("RGB")

            image.save(
                destination,
                format="JPEG",
                quality=95
            )

        logger.info("Downloaded: %s", destination.name)

        return str(destination.relative_to(PROJECT_ROOT))

    except Exception as error:

        logger.warning(
            "Download failed for %s: %s",
            image_id,
            error
        )

        return None


# ==========================================
# SAVE METADATA
# ==========================================

def save_metadata(item, query, local_path):

    with open(
        METADATA_FILE,
        "a",
        encoding="utf-8",
        newline=""
    ) as file:

        writer = csv.writer(file)

        writer.writerow([
            item.get("id", ""),
            query,
            item.get("title", ""),
            item.get("creator", ""),
            item.get("creator_url", ""),
            item.get("url", ""),
            item.get("foreign_landing_url", ""),
            item.get("license", ""),
            item.get("license_version", ""),
            item.get("license_url", ""),
            item.get("attribution", ""),
            local_path,
        ])


# ==========================================
# MAIN COLLECTOR
# ==========================================

def collect_images():

    initialize_csv()

    existing_ids = load_existing_ids()

    downloaded_count = 0

    for query in SEARCH_QUERIES:

        logger.info("=" * 60)
        logger.info("Searching: %s", query)

        query_folder = OUTPUT_DIR / (
            query.replace(" ", "_")
        )

        query_folder.mkdir(
            parents=True,
            exist_ok=True
        )

        results = search_images(query)

        logger.info("Results returned: %s", len(results))

        time.sleep(API_DELAY)

        for item in results:

            image_id = item.get("id")

            if not image_id or image_id in existing_ids:
                continue

            local_path = download_image(
                item,
                query_folder
            )

            if local_path:

                save_metadata(
                    item,
                    query,
                    local_path
                )

                existing_ids.add(image_id)
                downloaded_count += 1

            time.sleep(DOWNLOAD_DELAY)

            if downloaded_count >= (
                MAX_RESULTS_PER_QUERY * len(SEARCH_QUERIES)
            ):
                break

    logger.info("=" * 60)
    logger.info("Collection completed.")
    logger.info("New images downloaded: %s", downloaded_count)
    logger.info("Images folder: %s", OUTPUT_DIR)
    logger.info("Metadata: %s", METADATA_FILE)


if __name__ == "__main__":
    collect_images()

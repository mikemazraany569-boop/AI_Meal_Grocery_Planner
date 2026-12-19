import sys
from pathlib import Path
from collections import Counter

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.vision.nutrichef_ingredient_detector import NutriChefIngredientDetector

IMAGE_FOLDER = Path(
    r"C:\Users\HP\Downloads\archive (1)\train\images"
)

TARGETS = {
    "egg": "egg",
    "cabbage": "cabbage",
    "chicken_thighs": "chicken",
    "cucumber": "cucumber",
}

detector = NutriChefIngredientDetector()

for prefix, expected in TARGETS.items():

    images = sorted(
        IMAGE_FOLDER.glob(f"{prefix}_*.jpg")
    )

    print(f"\n{'=' * 50}")
    print(f"EXPECTED: {expected} | IMAGES: {len(images)}")
    print("=" * 50)

    counts = Counter()

    for image_path in images:
        detections = detector.detect(
            image_path,
            confidence=0.25
        )

        labels = [
            detection["label"]
            for detection in detections
        ]

        counts.update(labels)

        if labels:
            print(f"{image_path.name}: {labels}")

    print("\nPrediction totals:")
    print(counts)
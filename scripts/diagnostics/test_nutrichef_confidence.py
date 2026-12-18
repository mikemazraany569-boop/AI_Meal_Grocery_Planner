
from pathlib import Path
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.vision.nutrichef_ingredient_detector import (
    NutriChefIngredientDetector,
)

detector = NutriChefIngredientDetector()

IMAGE_FOLDER = Path(
    r"C:\Users\HP\Downloads\archive (1)\train\images"
)

TARGETS = {
    "egg",
    "cabbage",
    "cucumber",
    "chilli",
    "bell pepper",
}

THRESHOLDS = [0.25, 0.40, 0.50, 0.60, 0.70]


def main():
    images = [
        path
        for path in IMAGE_FOLDER.iterdir()
        if path.suffix.lower() in {
            ".jpg", ".jpeg", ".png", ".webp"
        }
    ]

    print(f"Testing {len(images)} images")

    for image_path in images:
        print(f"\n{'=' * 60}")
        print(f"IMAGE: {image_path.name}")

        for threshold in THRESHOLDS:
            detections = detector.detect(
                image_path,
                confidence=threshold,
            )

            matching = [
                detection
                for detection in detections
                if detection["label"] in TARGETS
            ]

            if matching:
                print(f"\nThreshold: {threshold}")
                for detection in matching:
                    print(
                        f"  {detection['label']:12} "
                        f"confidence={detection['confidence']}"
                    )


if __name__ == "__main__":
    main()

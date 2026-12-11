from pathlib import Path
from time import perf_counter
import sys

# Add project root to Python import path
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.vision.ingredient_detector import IngredientDetector
from src.vision.nutrichef_ingredient_detector import (
    NutriChefIngredientDetector,
)

CONFIDENCE = 0.7

MODEL_PATH = (
    Path(__file__).resolve().parents[2]
    / "models"
    / "ingredient_detection"
    / "best.pt"
)

IMAGE_FOLDER = (
    Path(__file__).resolve().parents[2]
    / "data"
    /"fridge_dataset"
    /"images"
)


def test_detector(name, detector, image_paths):
    print(f"\n{'=' * 60}")
    print(f"MODEL: {name}")
    print("=" * 60)

    for image_path in image_paths:
        start = perf_counter()

        detections = detector.detect(
            image_path,
            confidence=CONFIDENCE,
        )

        elapsed = perf_counter() - start

        print(f"\nImage: {image_path.name}")
        print(f"Time: {elapsed:.3f} seconds")
        print(f"Detections: {len(detections)}")

        for detection in detections:
            print(
                f"  {detection['label']:<22}"
                f" {detection['confidence']:.3f}"
                f"  {detection['box']}"
            )


def main():
    if not MODEL_PATH.exists():
        raise FileNotFoundError(MODEL_PATH)

    if not IMAGE_FOLDER.exists():
        raise FileNotFoundError(IMAGE_FOLDER)

    image_paths = [
        path
        for path in IMAGE_FOLDER.iterdir()
        if path.suffix.lower() in {
            ".jpg", ".jpeg", ".png", ".webp"
        }
    ]

    if not image_paths:
        print("No test images found.")
        return

    detectors = {
        "FoodVision / 55-class checkpoint": IngredientDetector(
            model_path=MODEL_PATH
        ),
        "NutriChef": NutriChefIngredientDetector(),
    }

    for name, detector in detectors.items():
        test_detector(name, detector, image_paths)


if __name__ == "__main__":
    main()
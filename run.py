from pathlib import Path

from src.vision.convnext_ingredient_detector import (
    ConvNeXtIngredientDetector,
)

IMAGE_DIR = Path(
    r"C:\Users\HP\Downloads\archive (1)\train\images"
)

detector = ConvNeXtIngredientDetector()

for ingredient in ["carrot", "lemon", "cucumber", "tomato"]:

    matches = list(
        IMAGE_DIR.glob(f"{ingredient}_*.jpg")
    )

    print(f"\n{ingredient.upper()}")

    if not matches:
        print("No matching image found.")
        continue

    predictions = detector.detect(
        matches[0],
        confidence=0.7,
    )

    if not predictions:
        print("No prediction above 0.7")
        continue

    for prediction in predictions:
        print(
            prediction["label"],
            prediction["confidence"],
            prediction["ingredient_id"],
            prediction["canonical_name"],
        )
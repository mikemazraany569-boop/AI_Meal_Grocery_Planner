import sys
from pathlib import Path

PROJECT_ROOT = Path(
    r"D:\pythonproject\AI_Meal_Grocery_Planner"
)

sys.path.insert(0, str(PROJECT_ROOT))

from src.vision.convnext_ingredient_detector import (
    ConvNeXtIngredientDetector,
)

from models.ingredient_detection.convnext_food_clf.inference import (
    predict_from_path,
)

IMAGE_DIR = Path(
    r"C:\Users\HP\Downloads\archive (1)\train\images"
)

detector = ConvNeXtIngredientDetector()

for ingredient in ["carrot", "lemon", "cucumber", "tomato"]:

    images = sorted(
        IMAGE_DIR.glob(f"{ingredient}_*.jpg")
    )[:5]

    print(f"\n{'=' * 50}")
    print(f"EXPECTED INGREDIENT: {ingredient.upper()}")
    print(f"{'=' * 50}")

    if not images:
        print("No images found.")
        continue

    for image_path in images:

        _, probabilities, _ = predict_from_path(
            image_path,
            detector.model,
            detector.ingredient_list,
            detector.device,
            threshold=0.0,
        )

        top_indices = probabilities.argsort()[-5:][::-1]

        print(f"\nImage: {image_path.name}")

        for index in top_indices:
            print(
                f"  {detector.ingredient_list[index]:20s}"
                f"{float(probabilities[index]):.4f}"
            )
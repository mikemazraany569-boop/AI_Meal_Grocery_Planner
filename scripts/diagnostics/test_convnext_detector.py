
import sys
from pathlib import Path

ROOT = Path(r"D:\pythonproject\AI_Meal_Grocery_Planner")
sys.path.insert(0, str(ROOT))

from src.vision.convnext_ingredient_detector import (
    ConvNeXtIngredientDetector,
)

# Change this to an existing test image.
IMAGE_PATH = Path(
    r"C:\Users\HP\Downloads\archive (1)\train\images\egg_00001.jpg"
)

if not IMAGE_PATH.is_file():
    raise FileNotFoundError(
        f"Test image not found: {IMAGE_PATH}"
    )

detector = ConvNeXtIngredientDetector()

results = detector.detect(
    IMAGE_PATH,
    confidence=0.7,
)

print("\nConvNeXt predictions:")
print("-" * 50)

if not results:
    print("No mapped ingredients above 0.7 confidence.")

for item in results:
    print(
        f"{item['label']:20} "
        f"{item['confidence']:.4f} "
        f"{item['ingredient_id']:8} "
        f"{item['canonical_name']}"
    )

print("-" * 50)
print("Total mapped predictions:", len(results))

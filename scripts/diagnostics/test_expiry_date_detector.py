
from pathlib import Path
import sys

PROJECT_ROOT = Path(r"D:\pythonproject\AI_Meal_Grocery_Planner")
sys.path.insert(0, str(PROJECT_ROOT))

from src.vision.expiry_date_detector import ExpiryDateDetector

image_path = PROJECT_ROOT / "data" / "test_images" / "tuna_can_expiry.jpg"

if not image_path.exists():
    raise FileNotFoundError(f"Image not found: {image_path}")

detector = ExpiryDateDetector()
result = detector.detect(str(image_path))

print("\nExtracted text:")
for item in result["extracted_text"]:
    print(item)

print("\nDate candidates:")
for candidate in result["candidates"]:
    print(candidate)

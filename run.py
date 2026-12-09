
from pathlib import Path

from src.vision.nutrichef_ingredient_detector import (
    NutriChefIngredientDetector,
)

# Folder containing your test images
image_dir = Path("data/fridge_dataset/images")

# Supported image formats
image_extensions = {
    ".jpg", ".jpeg", ".png", ".bmp", ".webp"
}

image_paths = sorted(
    path
    for path in image_dir.iterdir()
    if path.is_file()
    and path.suffix.lower() in image_extensions
)

if not image_paths:
    raise FileNotFoundError(
        f"No images found in: {image_dir.resolve()}"
    )

detector = NutriChefIngredientDetector()

print(f"Found {len(image_paths)} images.")

for image_path in image_paths:

    print(f"\nImage: {image_path.name}")

    detections = detector.detect(
        image_path,
        confidence=0.7,
    )

    if not detections:
        print("No ingredients detected.")
        continue

    for detection in detections:
        print(
            f"{detection['label']} | "
            f"Confidence: {detection['confidence']:.2%} | "
            f"Box: {detection['box']}"
        )

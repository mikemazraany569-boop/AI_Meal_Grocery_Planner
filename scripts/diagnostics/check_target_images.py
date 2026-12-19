from pathlib import Path

IMAGE_FOLDER = Path(
    r"C:\Users\HP\Downloads\archive (1)\train\images"
)

TARGETS = [
    "egg",
    "cabbage",
    "cheese",
    "chicken",
    "zucchini",
    "cucumber",
]

extensions = {".jpg", ".jpeg", ".png", ".webp"}

images = [
    p for p in IMAGE_FOLDER.iterdir()
    if p.is_file() and p.suffix.lower() in extensions
]

for target in TARGETS:
    matches = [
        p for p in images
        if p.stem.lower().startswith(target + "_")
    ]

    print(f"\n{target:12}: {len(matches)} images")

    for image in matches[:5]:
        print(f"    {image.name}")

from pathlib import Path

ROOT = Path(r"D:\pythonproject\AI_Meal_Grocery_Planner")

required_files = {
    "ConvNeXt checkpoint":
        ROOT / "models/ingredient_detection/checkpoint.pth.tar",

    "ConvNeXt model architecture":
        ROOT / "models/ingredient_detection/convnext_food_clf/model.py",

    "ConvNeXt inference":
        ROOT / "models/ingredient_detection/convnext_food_clf/inference.py",

    "Classifier mapping":
        ROOT / "data/ingredients/classifier_mapping.json",

    "Excluded classes":
        ROOT / "data/ingredients/classifier_excluded_classes.json",

    "Ingredient dictionary":
        ROOT / "data/ingredients/ingredients_multilingual.json",
}

print("=" * 55)
print("CONVNEXT FILE VERIFICATION")
print("=" * 55)

print("Project root:", ROOT)
print("Project exists:", ROOT.is_dir())

all_found = True

for name, path in required_files.items():
    exists = path.is_file()

    print(f"\n{'FOUND' if exists else 'MISSING'}: {name}")
    print(" ", path)

    if exists:
        print("  Size:", round(path.stat().st_size / 1024, 2), "KB")
    else:
        all_found = False

print("\n" + "=" * 55)

if all_found:
    print("SUCCESS: All required files were found.")
else:
    print("ERROR: Some files are still missing.")

print("=" * 55)

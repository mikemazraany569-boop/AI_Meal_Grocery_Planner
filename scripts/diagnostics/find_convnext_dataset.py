from pathlib import Path

PROJECT_ROOT = Path(r"D:\pythonproject\AI_Meal_Grocery_Planner")

keywords = [
    "train",
    "val",
    "valid",
    "dataset",
    "annotation",
    "label",
    "ingredient",
]

for path in PROJECT_ROOT.rglob("*"):
    if any(word in path.name.lower() for word in keywords):
        if path.is_dir():
            print("[DIR]", path.relative_to(PROJECT_ROOT))
        elif path.suffix.lower() in {
            ".py", ".json", ".csv", ".txt", ".yaml", ".yml", ".pkl"
        }:
            print("[FILE]", path.relative_to(PROJECT_ROOT))
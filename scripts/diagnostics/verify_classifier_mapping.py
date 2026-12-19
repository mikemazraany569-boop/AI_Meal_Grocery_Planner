
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

DICTIONARY = ROOT / "data/ingredients/ingredients_multilingual.json"
MAPPING = ROOT / "data/ingredients/classifier_mapping.json"

with open(DICTIONARY, encoding="utf-8") as f:
    dictionary = json.load(f)

with open(MAPPING, encoding="utf-8") as f:
    mapping = json.load(f)

valid_ids = {
    ingredient["id"]
    for ingredient in dictionary["ingredients"]
}

matched = 0
invalid = []
manual_review = []
excluded = []

for class_name, entry in mapping["classes"].items():

    status = entry["status"]

    if status == "matched":
        matched += 1
        ingredient_id = entry["ingredient_id"]

        if ingredient_id not in valid_ids:
            invalid.append((class_name, ingredient_id))

    elif status == "manual_review":
        manual_review.append(class_name)

    elif status == "excluded":
        excluded.append(class_name)

print("Total classifier classes:", len(mapping["classes"]))
print("Matched classes:", matched)
print("Manual review:", len(manual_review))
print("Excluded:", len(excluded))
print("Invalid ingredient IDs:", len(invalid))

if invalid:
    print("\nInvalid mappings:")
    for item in invalid:
        print(item)

print("\nManual review classes:", manual_review)

if not invalid and matched == 46:
    print("\nMapping validation successful!")
else:
    print("\nMapping validation failed!")

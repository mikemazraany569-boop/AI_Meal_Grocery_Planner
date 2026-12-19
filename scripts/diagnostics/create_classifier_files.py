
import json
import re
import torch
from pathlib import Path
from collections import defaultdict, Counter

ROOT = Path(__file__).resolve().parents[2]

CHECKPOINT = ROOT / "models/ingredient_detection/checkpoint.pth.tar"
DICTIONARY = ROOT / "data/ingredients/ingredients_multilingual.json"
OUTPUT = ROOT / "data/ingredients"

# Explicit mapping for the 23 newly added canonical ingredients
new_ingredient_ids = {
    "almond": "ING109",
    "asparagus": "ING110",
    "avocado": "ING111",
    "broccoli": "ING112",
    "cashew": "ING113",
    "cauliflower": "ING114",
    "celery stick": "ING115",
    "corn": "ING116",
    "crab": "ING117",
    "date": "ING118",
    "fish": "ING119",
    "ginger": "ING120",
    "kiwi": "ING121",
    "mango": "ING122",
    "mushroom": "ING123",
    "olives": "ING124",
    "peanut": "ING125",
    "pear": "ING126",
    "peach": "ING127",
    "pineapple": "ING128",
    "pumpkin": "ING129",
    "shrimp": "ING130",
    "strawberry": "ING131"
}

# Labels that cannot safely represent one ingredient
manual_review = [
    "beans",
    "meat",
    "pepper",
    "shellfish",
    "sprouts",
    "steak",
]

excluded = [
    "biscuit",
    "bread",
    "cake",
    "chocolate",
    "coffee",
    "french fries",
    "ice cream",
    "juice",
    "noodle",
    "pasta",
    "pizza",
    "salad",
    "sauce",
    "sausage",
    "seaweed",
    "soup",
    "tea",
    "tofu",
    "wonton dumplings",
    "cheese butter",
    "chicken duck",
    "cilantro mint",
    "pork",
]


def normalize(value):
    value = value.lower().strip()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


# Load classifier vocabulary
checkpoint = torch.load(
    CHECKPOINT,
    map_location="cpu",
    weights_only=False
)

classes = checkpoint["ingredient_list"]

# Load canonical ingredients
with open(DICTIONARY, encoding="utf-8") as f:
    dictionary = json.load(f)

ingredients = dictionary["ingredients"]

# Validate dictionary IDs
ingredient_ids = {
    ingredient["id"] for ingredient in ingredients
}

if len(ingredient_ids) != len(ingredients):
    raise ValueError("Duplicate ingredient IDs found in dictionary.")

# Validate new ingredient ID assignments
for class_name, ingredient_id in new_ingredient_ids.items():
    if ingredient_id not in ingredient_ids:
        raise ValueError(
            f"{class_name} references missing ID: {ingredient_id}"
        )

# Build English alias lookup
alias_lookup = defaultdict(set)

for ingredient in ingredients:
    for alias in ingredient["names"].get("en", []):
        alias_lookup[normalize(alias)].add(ingredient["id"])


# Build classifier mapping
mapping = {
    "model": "ConvNeXt-Tiny",
    "total_classes": len(classes),
    "classes": {}
}

excluded_data = {
    "model": "ConvNeXt-Tiny",
    "excluded_classes": [],
    "manual_review_classes": []
}

for class_name in classes:

    key = normalize(class_name)
    matches = sorted(alias_lookup.get(key, set()))

    # Existing dictionary match
    if len(matches) == 1:
        entry = {
            "ingredient_id": matches[0],
            "status": "matched"
        }

    # More than one possible canonical ingredient
    elif len(matches) > 1:
        entry = {
            "ingredient_id": None,
            "status": "ambiguous",
            "candidate_ids": matches
        }

    # Newly added canonical ingredient
    elif class_name in new_ingredient_ids:
        entry = {
            "ingredient_id": new_ingredient_ids[class_name],
            "status": "matched"
        }

    # Ambiguous classifier labels
    elif class_name in manual_review:
        entry = {
            "ingredient_id": None,
            "status": "manual_review"
        }
        excluded_data["manual_review_classes"].append(class_name)

    # Excluded classifier labels
    elif class_name in excluded:
        entry = {
            "ingredient_id": None,
            "status": "excluded"
        }
        excluded_data["excluded_classes"].append(class_name)

    # Unexpected labels
    else:
        entry = {
            "ingredient_id": None,
            "status": "unclassified"
        }

    mapping["classes"][class_name] = entry


# Verify all 75 classes are accounted for
counts = Counter(
    entry["status"] for entry in mapping["classes"].values()
)

expected_counts = {
    "matched": 46,
    "manual_review": 6,
    "excluded": 23
}

if len(classes) != 75:
    raise ValueError(
        f"Expected 75 classifier classes, found {len(classes)}."
    )

if dict(counts) != expected_counts:
    raise ValueError(
        f"Unexpected mapping counts: {dict(counts)}. "
        f"Expected: {expected_counts}"
    )

# Save files
OUTPUT.mkdir(parents=True, exist_ok=True)

with open(
    OUTPUT / "classifier_mapping.json",
    "w",
    encoding="utf-8"
) as f:
    json.dump(mapping, f, ensure_ascii=False, indent=2)

with open(
    OUTPUT / "classifier_excluded_classes.json",
    "w",
    encoding="utf-8"
) as f:
    json.dump(excluded_data, f, ensure_ascii=False, indent=2)


# Display summary
print("Classifier mapping generated successfully.")
print("Total classes:", len(classes))

for status, count in sorted(counts.items()):
    print(f"{status}: {count}")

print("\nFiles created:")
print(OUTPUT / "classifier_mapping.json")
print(OUTPUT / "classifier_excluded_classes.json")

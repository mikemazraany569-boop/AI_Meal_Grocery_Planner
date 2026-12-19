
import json
import torch
import re
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[2]

CHECKPOINT = ROOT / "models/ingredient_detection/checkpoint.pth.tar"
DICTIONARY = ROOT / "data/ingredients/ingredients_multilingual.json"

checkpoint = torch.load(
    CHECKPOINT,
    map_location="cpu",
    weights_only=False
)

with open(DICTIONARY, encoding="utf-8") as f:
    dictionary = json.load(f)

ingredient_list = checkpoint["ingredient_list"]

def normalize(text):
    text = text.lower().strip()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()

# Build alias-to-ID lookup
alias_lookup = defaultdict(list)

for ingredient in dictionary["ingredients"]:
    ingredient_id = ingredient["id"]

    for language, aliases in ingredient["names"].items():
        for alias in aliases:
            alias_lookup[normalize(alias)].append(ingredient_id)

print(f"Classifier classes: {len(ingredient_list)}")
print("=" * 65)

matched = []
unmatched = []

for class_name in ingredient_list:
    key = normalize(class_name)
    ids = sorted(set(alias_lookup.get(key, [])))

    if len(ids) == 1:
        matched.append((class_name, ids[0]))
        print(f"MATCH    | {class_name:22} | {ids[0]}")

    elif len(ids) > 1:
        print(f"AMBIGUOUS| {class_name:22} | {ids}")

    else:
        unmatched.append(class_name)
        print(f"NEW/REVIEW| {class_name}")

print("\nSUMMARY")
print("Matched:", len(matched))
print("Unmatched:", len(unmatched))

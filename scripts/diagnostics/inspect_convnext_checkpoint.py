from pathlib import Path
import torch

checkpoint_path = Path(
    "models/ingredient_detection/checkpoint.pth.tar"
)

print("Loading checkpoint...")
checkpoint = torch.load(
    checkpoint_path,
    map_location="cpu",
    weights_only=False
)

print("\nCheckpoint keys:")
for key in checkpoint.keys():
    print("-", key)

print("\nIngredient vocabulary:")
ingredients = checkpoint.get("ingredient_list")

if ingredients:
    print("Number of classes:", len(ingredients))
    for i, ingredient in enumerate(ingredients):
        print(f"{i}: {ingredient}")
else:
    print("Ingredient vocabulary not found.")

print("\nModel weights:")
state_dict = checkpoint.get("model_state_dict")

if state_dict:
    print("Number of parameter tensors:", len(state_dict))
    print("First 10 parameter names:")
    for key in list(state_dict.keys())[:10]:
        print("-", key)
else:
    print("model_state_dict not found.")
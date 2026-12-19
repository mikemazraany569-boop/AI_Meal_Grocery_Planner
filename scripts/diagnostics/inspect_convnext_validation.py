import torch
from pathlib import Path

checkpoint_path = Path(
    r"D:\pythonproject\AI_Meal_Grocery_Planner\models\ingredient_detection\checkpoint.pth.tar"
)

checkpoint = torch.load(
    checkpoint_path,
    map_location="cpu",
    weights_only=False,
)

print("Checkpoint keys:", list(checkpoint.keys()))

print("\nValidation information:")

val_indices = checkpoint.get("val_indices")

if val_indices is not None:
    print("Validation samples:", len(val_indices))
    print("First 10 indices:", val_indices[:10])
else:
    print("val_indices not found.")

print("\nIngredient information:")
print("Number of classes:", checkpoint.get("NUM_INGREDIENTS"))
print("Vocabulary size:", len(checkpoint.get("ingredient_list", [])))

print("\nTraining metrics:")
print("Best validation F1:", checkpoint.get("best_val_f1"))
print("Validation mAP:", checkpoint.get("mAP"))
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

print("Best validation F1:", checkpoint.get("best_val_f1"))
print("Validation mAP:", checkpoint.get("mAP"))
print("Checkpoint epoch:", checkpoint.get("epoch"))
print("Number of classes:", checkpoint.get("NUM_INGREDIENTS"))
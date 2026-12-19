
import sys
from pathlib import Path
import torch

ROOT = Path(r"D:\pythonproject\AI_Meal_Grocery_Planner")
sys.path.insert(0, str(ROOT))

CHECKPOINT = (
    ROOT / "models/ingredient_detection/checkpoint.pth.tar"
)

try:
    from models.ingredient_detection.convnext_food_clf.inference import (
        load_model_and_vocab,
    )

    print("Import successful.")

    device = torch.device("cpu")

    print("Loading ConvNeXt checkpoint...")
    model, ingredient_list = load_model_and_vocab(
        CHECKPOINT,
        device,
    )

    print("\nModel loaded successfully!")
    print("Architecture: ConvNeXt-Tiny")
    print("Device:", device)
    print("Number of classes:", len(ingredient_list))
    print("First 10 classes:", ingredient_list[:10])

    assert len(ingredient_list) == 75, (
        "Expected 75 classifier classes."
    )

    assert model.training is False, (
        "Model should be in evaluation mode."
    )

    print("\nCheckpoint loading validation successful!")

except Exception as error:
    print("\nConvNeXt loading failed:")
    print(type(error).__name__, error)
    raise

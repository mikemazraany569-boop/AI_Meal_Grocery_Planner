
import json
from pathlib import Path

import torch

import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from models.ingredient_detection.convnext_food_clf.inference import (
    load_model_and_vocab,
    predict_from_path,
)

class ConvNeXtIngredientDetector:
    """Image-level ingredient classification using ConvNeXt-Tiny."""

    def __init__(
        self,
        checkpoint_path=None,
        mapping_path=None,
        dictionary_path=None,
        device=None,
    ):
        self.project_root = Path(__file__).resolve().parents[2]

        self.checkpoint_path = (
            Path(checkpoint_path)
            if checkpoint_path
            else self.project_root
            / "models/ingredient_detection/checkpoint.pth.tar"
        )

        self.mapping_path = (
            Path(mapping_path)
            if mapping_path
            else self.project_root
            / "data/ingredients/classifier_mapping.json"
        )

        self.dictionary_path = (
            Path(dictionary_path)
            if dictionary_path
            else self.project_root
            / "data/ingredients/ingredients_multilingual.json"
        )

        # Validate required files.
        for path in (
            self.checkpoint_path,
            self.mapping_path,
            self.dictionary_path,
        ):
            if not path.is_file():
                raise FileNotFoundError(
                    f"Required ConvNeXt file not found: {path}"
                )

        # Select inference device.
        self.device = device or torch.device(
            "cuda" if torch.cuda.is_available() else "cpu"
        )

        # Load classifier mapping.
        with self.mapping_path.open(
            "r", encoding="utf-8"
        ) as file:
            self.mapping = json.load(file)

        # Load canonical ingredient names.
        with self.dictionary_path.open(
            "r", encoding="utf-8"
        ) as file:
            dictionary = json.load(file)

        self.canonical_names = {}

        for ingredient in dictionary["ingredients"]:
            names = ingredient.get("names", {})
            english_names = names.get("en", [])

            if english_names:
                self.canonical_names[ingredient["id"]] = (
                    english_names[0]
                )

        # Load trained ConvNeXt model and vocabulary.
        self.model, self.ingredient_list = load_model_and_vocab(
            self.checkpoint_path,
            self.device,
        )

        # Validate vocabulary against mapping.
        mapped_classes = set(self.mapping["classes"])

        if set(self.ingredient_list) != mapped_classes:
            raise ValueError(
                "ConvNeXt vocabulary does not match "
                "classifier_mapping.json."
            )

        print("ConvNeXtIngredientDetector initialized.")
        print("Device:", self.device)
        print("Classifier classes:", len(self.ingredient_list))

    def detect(self, image_path, confidence=0.7):
        """
        Predict ingredients in one image.

        Only classifier classes with status 'matched'
        are returned.
        """

        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not 0 < confidence <= 1
        ):
            raise ValueError(
                "Confidence must be greater than 0 and "
                "less than or equal to 1."
            )

        predicted_labels, probabilities, _ = predict_from_path(
            image_path,
            self.model,
            self.ingredient_list,
            self.device,
            threshold=confidence,
        )

        detections = []

        for label in predicted_labels:

            entry = self.mapping["classes"].get(label, {})

            # Exclude manual-review, excluded, and other statuses.
            if entry.get("status") != "matched":
                continue

            ingredient_id = entry.get("ingredient_id")

            if not ingredient_id:
                continue

            canonical_name = self.canonical_names.get(
                ingredient_id
            )

            if not canonical_name:
                continue

            class_index = self.ingredient_list.index(label)
            score = float(probabilities[class_index])

            detections.append({
                "label": label,
                "ingredient_id": ingredient_id,
                "canonical_name": canonical_name,
                "confidence": round(score, 4),
                "model": "ConvNeXt-Tiny",
                "source_type": "image_level",
            })

        detections.sort(
            key=lambda item: item["confidence"],
            reverse=True,
        )

        return detections

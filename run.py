from src.normalization.ingredient_normalizer import IngredientNormalizer

normalizer = IngredientNormalizer()

for label in ["egg", "eggs", "بيض", "œuf", "oeuf"]:
    print(f"{label:12} -> {normalizer.normalize(label)}")

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.rag.recipe_retriever import RecipeRetriever
from src.rag.recipe_index_manager import RecipeIndexManager


def main():
    retriever = RecipeRetriever()
    index_manager = RecipeIndexManager()

    info = index_manager.load(retriever)

    print("\nINDEX INFORMATION")
    print(info)

    # Available inventory
    ingredient_ids = [
        "ING005",  # Lentils
        "ING006",  # Rice
        "ING002",  # Onion
        "ING007",  # Olive oil
    ]

    results = retriever.search(
        query="Lebanese meals with lentils and rice",
        top_k=10,
        ingredient_ids=ingredient_ids
    )

    print("\nAVAILABLE INGREDIENTS")
    print("Lentils, Rice, Onion, Olive oil")
    print("Ingredient IDs:", ingredient_ids)

    print("\nTOP 10 INGREDIENT-BASED RECIPES")

    for rank, result in enumerate(results, 1):
        metadata = result["metadata"]

        print(f"\n{rank}. {metadata.get('name_en')}")
        print("Recipe ID:", metadata.get("id"))
        print("Combined score:", round(result["score"], 4))
        print(
            "Semantic score:",
            round(result["semantic_score"], 4)
        )
        print(
            "Ingredient coverage:",
            f"{result['ingredient_coverage'] * 100:.2f}%"
        )
        print(
            "Matched required groups:",
            result["matched_required_ingredients"],
            "/",
            result["total_required_ingredients"]
        )
        print(
            "Missing required groups:",
            result["missing_required_groups"]
        )

    print("\nTEST COMPLETED")


if __name__ == "__main__":
    main()

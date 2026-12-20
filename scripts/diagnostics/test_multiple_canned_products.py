
import sys
from pathlib import Path

PROJECT_ROOT = Path(r"D:\pythonproject\AI_Meal_Grocery_Planner")
sys.path.insert(0, str(PROJECT_ROOT))

from src.inventory.inventory_manager import InventoryManager

inventory = InventoryManager()

inventory.add_product_instance(
    "tuna", 1, "can", "2027-06-15"
)

inventory.add_product_instance(
    "tuna", 1, "can", "2027-08-20"
)

inventory.add_product_instance(
    "chickpeas", 1, "can", "2027-09-10"
)

print("\nInventory:")
for item in inventory.get_inventory_details():
    print(item)

print("\nExpiring products:")
for item in inventory.get_expiring_ingredients(within_days=365):
    print(item)


import sys
from pathlib import Path

PROJECT_ROOT = Path(r"D:\pythonproject\AI_Meal_Grocery_Planner")
sys.path.insert(0, str(PROJECT_ROOT))

from src.vision.detection_inventory_service import DetectionInventoryService

service = DetectionInventoryService()

products = [
    {
        "product_name": "tuna",
        "quantity": 1,
        "unit": "can",
        "expiry_date": "2027-06-15",
        "confirmed": True,
    },
    {
        "product_name": "tuna",
        "quantity": 1,
        "unit": "can",
        "expiry_date": "2027-08-20",
        "confirmed": True,
    },
    {
        "product_name": "chickpeas",
        "quantity": 1,
        "unit": "can",
        "expiry_date": "2027-09-10",
        "confirmed": True,
    },
]

result = service.add_confirmed_products(products)

print("\nAdded:", result["added"])
print("\nRejected:", result["rejected"])
print("\nInventory:")

for item in result["inventory"]:
    print(item)

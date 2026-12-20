import os
import requests

os.makedirs("tuna_pairs", exist_ok=True)

headers = {
    "User-Agent": "TunaDatasetFetcher/1.0 (contact@example.com)"
}

# Search canned tunas on Open Food Facts API v2
url = "https://openfoodfacts.org"
params = {
    "categories_tags_en": "canned-tunas",
    "fields": "code,product_name,image_front_url,images",
    "page_size": 100
}

resp = requests.get(url, params=params, headers=headers).json()
products = resp.get("products", [])

saved_pairs = 0

for p in products:
    if saved_pairs >= 20:
        break

    code = p.get("code")
    front_url = p.get("image_front_url")
    images = p.get("images", {})

    if not code or not front_url or not images:
        continue

    # Look for an explicit expiration/packaging image key or extra raw photo
    expiry_img_url = None
    for key, val in images.items():
        if "expiration" in key or "packaging" in key:
            # Construct full image URL from Open Food Facts folder structure
            folder = f"{code[:3]}/{code[3:6]}/{code[6:9]}/{code[9:]}" if len(code) > 9 else code
            rev = val.get("rev")
            if rev:
                expiry_img_url = f"https://images.openfoodfacts.org/images/products/{folder}/{key}.{rev}.400.jpg"
                break

    # Fallback: grab a secondary raw uploaded photo (often the lid/bottom stamp)
    if not expiry_img_url:
        raw_ids = sorted([k for k in images.keys() if k.isdigit()], key=int)
        if len(raw_ids) >= 2:
            folder = f"{code[:3]}/{code[3:6]}/{code[6:9]}/{code[9:]}" if len(code) > 9 else code
            expiry_img_url = f"https://images.openfoodfacts.org/images/products/{folder}/{raw_ids[-1]}.400.jpg"

    if expiry_img_url:
        try:
            front_data = requests.get(front_url, headers=headers, timeout=10).content
            exp_data = requests.get(expiry_img_url, headers=headers, timeout=10).content

            if len(front_data) > 2000 and len(exp_data) > 2000:
                with open(f"tuna_pairs/{saved_pairs+1:02d}_{code}_front.jpg", "wb") as f:
                    f.write(front_data)
                with open(f"tuna_pairs/{saved_pairs+1:02d}_{code}_expiry.jpg", "wb") as f:
                    f.write(exp_data)
                saved_pairs += 1
                print(f"[{saved_pairs}/20] Saved {code} ({p.get('product_name', 'Tuna')})")
        except Exception as e:
            continue

print(f"Done! Downloaded {saved_pairs} paired sets to ./tuna_pairs/")

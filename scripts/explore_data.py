import json
from pathlib import Path

# change this to where you cloned tau2-bench
DB_PATH = Path(r"C:\Users\saksh\OneDrive\Desktop\SupportPilot\SupportPilot\db\db.json")

db = json.loads(DB_PATH.read_text(encoding="utf-8"))

print("Top-level keys:", list(db.keys()))
for key, value in db.items():
    print(f"{key}: {len(value)} records")

# show one full order so we can see its shape
first_order = next(iter(db["orders"].values()))
print(json.dumps(first_order, indent=2))

from collections import Counter

print(Counter(o["status"] for o in db["orders"].values()))

first_user = next(iter(db["users"].values()))
print(json.dumps(first_user, indent=2))

first_product = next(iter(db["products"].values()))
first_product["variants"] = dict(list(first_product["variants"].items())[:2])
print(json.dumps(first_product, indent=2))
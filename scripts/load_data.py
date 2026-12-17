
import json
import os
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb
from dotenv import load_dotenv


# --------------------------------------------------
# 1. Load configuration and source data
# --------------------------------------------------

load_dotenv()

DB_PATH = Path("db/db.json")

if not DB_PATH.exists():
    raise FileNotFoundError(f"Dataset not found: {DB_PATH}")

with DB_PATH.open("r", encoding="utf-8") as file:
    data = json.load(file)

conn_config = {
    "host": "localhost",
    "port": 5432,
    "dbname": "supportpilot",
    "user": os.getenv("POSTGRES_USER"),
    "password": os.getenv("POSTGRES_PASSWORD"),
}

if not conn_config["user"] or not conn_config["password"]:
    raise ValueError("Database credentials missing from .env")

# # -----------------------------------------------------------------------------------------------------------
# from collections import Counter

# for order in data["orders"].values():
#     for fulfillment in order["fulfillments"]:
#         counts = Counter(fulfillment["item_ids"])

#         for item_id, count in counts.items():
#             if count > 1:
#                 print(
#                     "Duplicate item ID:",
#                     item_id,
#                     "Count:",
#                     count,
#                     "Order:",
#                     order["order_id"]
#                 )


# for order in data["orders"].values():
#     for fulfillment in order["fulfillments"]:
#         counts = Counter(fulfillment["item_ids"])

#         for item_id, count in counts.items():
#             if count > 1:
#                 order_items = [
#                     item for item in order["items"]
#                     if item["item_id"] == item_id
#                 ]

#                 print("\nOrder:", order["order_id"])
#                 print("Fulfillment:", fulfillment)
#                 print("Matching order items:", order_items)



# order_id = "#W1840144"

# order = data["orders"][order_id]

# print("ORDER ITEMS:")
# for index, item in enumerate(order["items"]):
#     print(index, item["item_id"], item["name"])

# print("\nFULFILLMENT ITEMS:")
# for fulfillment in order["fulfillments"]:
#     print("Tracking ID:", fulfillment["tracking_id"])

#     for index, item_id in enumerate(fulfillment["item_ids"]):
#         print(index, item_id)

# mismatches = []

# for order in data["orders"].values():
#     order_item_ids = [item["item_id"] for item in order["items"]]

#     for fulfillment in order["fulfillments"]:
#         fulfillment_item_ids = fulfillment["item_ids"]

#         if order_item_ids != fulfillment_item_ids:
#             mismatches.append({
#                 "order_id": order["order_id"],
#                 "order_items": order_item_ids,
#                 "fulfillment_items": fulfillment_item_ids
#             })

# print("Mismatches:", len(mismatches))
# print("Total orders checked:", len(data["orders"]))
# print("Examples:", mismatches[:3])
# --------------------------------------------------
# 2. Safety check
# --------------------------------------------------

TABLES = [
    "users",
    "payment_methods",
    "products",
    "variants",
    "orders",
    "order_items",
    "fulfillments",
    "fulfillment_items",
    "payments",
]


# --------------------------------------------------
# 3. Insert all data inside one transaction
# --------------------------------------------------

counts = {
    "users": 0,
    "payment_methods": 0,
    "products": 0,
    "variants": 0,
    "orders": 0,
    "order_items": 0,
    "fulfillments": 0,
    "fulfillment_items": 0,
    "payments": 0,
}

with psycopg.connect(**conn_config) as conn:

    with conn.cursor() as cur:

        # Stop if any target table already contains data
        for table in TABLES:
            cur.execute(
                f"SELECT EXISTS (SELECT 1 FROM {table} LIMIT 1)"
            )

            if cur.fetchone()[0]:
                raise RuntimeError(
                    f"Import stopped: '{table}' already contains data."
                )

        print("Safety check passed. Starting import...")

        # --------------------------------------------------
        # 4. Insert users and payment methods
        # --------------------------------------------------

        for user in data["users"].values():

            address = user["address"]
            name = user["name"]

            cur.execute(
                """
                INSERT INTO users (
                    user_id, first_name, last_name, email,
                    address1, address2, city, state, country, zip
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    user["user_id"],
                    name["first_name"],
                    name["last_name"],
                    user["email"],
                    address.get("address1"),
                    address.get("address2"),
                    address.get("city"),
                    address.get("state"),
                    address.get("country"),
                    address.get("zip"),
                ),
            )

            counts["users"] += 1

            for method in user["payment_methods"].values():

                cur.execute(
                    """
                    INSERT INTO payment_methods (
                        payment_method_id, user_id, source,
                        brand, last_four
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        method["id"],
                        user["user_id"],
                        method["source"],
                        method.get("brand"),
                        method.get("last_four"),
                    ),
                )

                counts["payment_methods"] += 1

        print("Users and payment methods inserted.")

        # --------------------------------------------------
        # 5. Insert products and variants
        # --------------------------------------------------

        for product in data["products"].values():

            cur.execute(
                """
                INSERT INTO products (product_id, name)
                VALUES (%s, %s)
                """,
                (
                    product["product_id"],
                    product["name"],
                ),
            )

            counts["products"] += 1

            for variant in product["variants"].values():

                cur.execute(
                    """
                    INSERT INTO variants (
                        item_id, product_id, price,
                        options, available
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        variant["item_id"],
                        product["product_id"],
                        variant["price"],
                        Jsonb(variant["options"]),
                        variant["available"],
                    ),
                )

                counts["variants"] += 1

        print("Products and variants inserted.")

        # --------------------------------------------------
        # 6. Insert orders and order items
        # --------------------------------------------------

        # Maps each source item ID to its generated database ID.
        order_item_map = {}

        for order in data["orders"].values():

            address = order["address"]

            cur.execute(
                """
                INSERT INTO orders (
                    order_id, user_id, status,
                    address1, address2, city,
                    state, country, zip
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    order["order_id"],
                    order["user_id"],
                    order["status"],
                    address.get("address1"),
                    address.get("address2"),
                    address.get("city"),
                    address.get("state"),
                    address.get("country"),
                    address.get("zip"),
                ),
            )

            counts["orders"] += 1

            for index, item in enumerate(order["items"]):

                cur.execute(
                    """
                    INSERT INTO order_items (
                        order_id, item_id, product_id,
                        name, price, options
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING order_item_id
                    """,
                    (
                        order["order_id"],
                        item["item_id"],
                        item["product_id"],
                        item["name"],
                        item["price"],
                        Jsonb(item["options"]),
                    ),
                )

                order_item_id = cur.fetchone()[0]

                order_item_map[
                    (order["order_id"], index)
                ] = order_item_id

                counts["order_items"] += 1

        print("Orders and order items inserted.")

        # --------------------------------------------------
        # 7. Insert fulfillments and fulfillment items
        # --------------------------------------------------

        for order in data["orders"].values():

            for fulfillment in order["fulfillments"]:

                tracking_ids = fulfillment["tracking_id"]

                # The source contains a list of tracking IDs,
                # while our schema has one TEXT column.
                tracking_id = ", ".join(
                    str(value) for value in tracking_ids
                )

                cur.execute(
                    """
                    INSERT INTO fulfillments (
                        order_id, tracking_id
                    )
                    VALUES (%s, %s)
                    RETURNING fulfillment_id
                    """,
                    (
                        order["order_id"],
                        tracking_id,
                    ),
                )

                fulfillment_id = cur.fetchone()[0]
                counts["fulfillments"] += 1

                for index, item_id in enumerate(fulfillment["item_ids"]):

                    key = (order["order_id"], index)

                    if key not in order_item_map:
                        raise ValueError(
                            f"Fulfillment references unknown item "
                            f"{item_id} at position {index} "
                            f"in order {order['order_id']}"
                        )

                    order_item_id = order_item_map[key]

                    cur.execute(
                        """
                        INSERT INTO fulfillment_items (
                            order_id, fulfillment_id, order_item_id
                        )
                        VALUES (%s, %s, %s)
                        """,
                        (
                            order["order_id"],
                            fulfillment_id,
                            order_item_id,
                        ),
                    )

                    counts["fulfillment_items"] += 1

        print("Fulfillments and fulfillment items inserted.")

        # --------------------------------------------------
        # 8. Insert payment history
        # --------------------------------------------------

        for order in data["orders"].values():

            for payment in order["payment_history"]:

                cur.execute(
                    """
                    INSERT INTO payments (
                        order_id, transaction_type,
                        amount, payment_method_id
                    )
                    VALUES (%s, %s, %s, %s)
                    """,
                    (
                        order["order_id"],
                        payment["transaction_type"],
                        payment["amount"],
                        payment["payment_method_id"],
                    ),
                )

                counts["payments"] += 1

        print("Payment history inserted.")


# --------------------------------------------------
# 9. Transaction committed successfully
# --------------------------------------------------

print("\nImport completed successfully!")
print("\nRecords inserted:")

for table, count in counts.items():
    print(f"{table}: {count}")
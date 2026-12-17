
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database import get_db_connection
from src.tools.lookup_tools import (
    find_customer,
    get_order_details,
    get_product_details,
    list_customer_orders,
)

# Fetch five real IDs from PostgreSQL
with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT user_id
            FROM users
            ORDER BY user_id
            LIMIT 5;
        """)
        user_ids = [row["user_id"] for row in cur.fetchall()]

        cur.execute("""
            SELECT order_id
            FROM orders
            ORDER BY order_id
            LIMIT 5;
        """)
        order_ids = [row["order_id"] for row in cur.fetchall()]

        cur.execute("""
            SELECT product_id
            FROM products
            ORDER BY product_id
            LIMIT 5;
        """)
        product_ids = [row["product_id"] for row in cur.fetchall()]

        cur.execute("""
            SELECT DISTINCT u.user_id
            FROM users u
            JOIN orders o ON o.user_id = u.user_id
            ORDER BY u.user_id
            LIMIT 5;
        """)
        users_with_orders = [row["user_id"] for row in cur.fetchall()]


assert all(len(ids) == 5 for ids in [
    user_ids, order_ids, product_ids, users_with_orders
]), "Could not find five records for every test."


# Test 1: Customer lookup
for user_id in user_ids:
    customer = find_customer(user_id)
    assert customer is not None
    assert customer["user_id"] == user_id

print("1. find_customer: 5/5 PASSED")


# Test 2: Order details
for order_id in order_ids:
    order = get_order_details(order_id)
    assert order is not None
    assert order["order_id"] == order_id
    assert isinstance(order["items"], list)
    assert isinstance(order["fulfillments"], list)
    assert isinstance(order["payments"], list)

print("2. get_order_details: 5/5 PASSED")


# Test 3: Product details
for product_id in product_ids:
    product = get_product_details(product_id)
    assert product is not None
    assert product["product_id"] == product_id
    assert isinstance(product["variants"], list)

print("3. get_product_details: 5/5 PASSED")


# Test 4: Customer orders
for user_id in users_with_orders:
    orders = list_customer_orders(user_id)

    # Every returned order must belong to this customer
    assert all(order["user_id"] == user_id for order in orders)

    # Compare returned order IDs against the database
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT order_id FROM orders WHERE user_id = %s;",
                (user_id,)
            )
            expected_ids = {
                row["order_id"] for row in cur.fetchall()
            }

    actual_ids = {order["order_id"] for order in orders}
    assert actual_ids == expected_ids

print("4. list_customer_orders: 5/5 PASSED")

print("\nALL 20 LOOKUP CHECKS PASSED!")
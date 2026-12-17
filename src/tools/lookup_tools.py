from psycopg.abc import Query
from src.database import get_db_connection


def find_customer(identifier: str):
    """Find a customer by user ID or email address."""

    query = """
        SELECT * FROM users
        WHERE user_id = %s OR email = %s;
    """

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (identifier, identifier))
            return cur.fetchone()

def get_order_details(order_id: str):
    """Get order details by order ID."""

    with get_db_connection() as conn:
        with conn.cursor() as cur:

            # 1. Retrieve the main order
            cur.execute(
                """
                SELECT * FROM orders
                WHERE order_id = %s;
                """,
                (order_id,)
            )
            order = cur.fetchone()

            if order is None:
                return None

            # 2. Retrieve the order items
            cur.execute(
                """
                SELECT * FROM order_items
                WHERE order_id = %s
                ORDER BY order_item_id;
                """,
                (order_id,)
            )
            order["items"] = cur.fetchall()

            # 3. Retrieve fulfilments and their associated items
            cur.execute(
                """
                SELECT
                    f.fulfillment_id,
                    f.tracking_id,
                    oi.order_item_id,
                    oi.name,
                    oi.item_id
                FROM fulfillments f
                LEFT JOIN fulfillment_items fi
                    ON f.fulfillment_id = fi.fulfillment_id
                LEFT JOIN order_items oi
                    ON fi.order_item_id = oi.order_item_id
                WHERE f.order_id = %s
                ORDER BY f.fulfillment_id, oi.order_item_id;
                """,
                (order_id,)
            )
            order["fulfillments"] = cur.fetchall()       


            # 4. Retrieve payment history
            cur.execute(
                """
                SELECT *
                FROM payments
                WHERE order_id = %s
                ORDER BY payment_id;
                """,
                (order_id,)
            )
            order["payments"] = cur.fetchall()

            return order


def get_product_details(product_id: str):
    """Retrieve a product and all its variants."""

    with get_db_connection() as conn:
        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT *
                FROM products
                WHERE product_id = %s;
                """,
                (product_id,)
            )
            product = cur.fetchone()

            if product is None:
                return None

            cur.execute(
                """
                SELECT *
                FROM variants
                WHERE product_id = %s
                ORDER BY item_id;
                """,
                (product_id,)
            )
            product["variants"] = cur.fetchall()

            return product


def list_customer_orders(user_id: str):
    """Retrieve all orders belonging to a customer."""

    query = """
        SELECT *
        FROM orders
        WHERE user_id = %s
        ORDER BY order_id;
    """

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (user_id,))
            return cur.fetchall()

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database import get_db_connection, get_writer_connection
from src.tools.confirmation_tools import (
    create_action_confirmation,
    record_action_confirmation,
)
from src.tools.action_tools import exchange_items


# Find a delivered order with:
# - an original item
# - an available alternative variant of the same product
# - a payment method belonging to the customer
# - no previous exchange
with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                o.order_id,
                o.user_id,
                oi.order_item_id,
                oi.product_id,
                oi.item_id AS original_item_id,
                v.item_id AS replacement_item_id,
                pm.payment_method_id
            FROM orders o
            JOIN order_items oi
              ON oi.order_id = o.order_id
            JOIN variants v
              ON v.product_id = oi.product_id
             AND v.available = TRUE
             AND v.item_id <> oi.item_id
            JOIN payment_methods pm
              ON pm.user_id = o.user_id
            WHERE o.status = 'delivered'
              AND NOT EXISTS (
                  SELECT 1
                  FROM order_actions oa
                  WHERE oa.order_id = o.order_id
                    AND oa.action_type = 'exchange'
              )
            ORDER BY o.order_id
            LIMIT 1
            """
        )
        test_order = cur.fetchone()

if not test_order:
    raise RuntimeError(
        "No eligible delivered order with an available replacement found."
    )

ORDER_ID = test_order["order_id"]
USER_ID = test_order["user_id"]
ORDER_ITEM_ID = test_order["order_item_id"]
ORIGINAL_ITEM_ID = test_order["original_item_id"]
REPLACEMENT_ITEM_ID = test_order["replacement_item_id"]
PAYMENT_METHOD_ID = test_order["payment_method_id"]

VALID_ITEMS = [{
    "order_item_id": ORDER_ITEM_ID,
    "replacement_item_id": REPLACEMENT_ITEM_ID,
}]


# Find a replacement belonging to a different product.
with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT item_id
            FROM variants
            WHERE product_id <> %s
              AND available = TRUE
            LIMIT 1
            """,
            (test_order["product_id"],),
        )
        foreign_variant = cur.fetchone()

        # Find an alternative same-product variant, if available.
        cur.execute(
            """
            SELECT item_id
            FROM variants
            WHERE product_id = %s
              AND available = TRUE
              AND item_id NOT IN (%s, %s)
            LIMIT 1
            """,
            (
                test_order["product_id"],
                ORIGINAL_ITEM_ID,
                REPLACEMENT_ITEM_ID,
            ),
        )
        alternate_variant = cur.fetchone()

        # Find an unavailable variant of the same product, if available.
        cur.execute(
            """
            SELECT item_id
            FROM variants
            WHERE product_id = %s
              AND available = FALSE
              AND item_id <> %s
            LIMIT 1
            """,
            (test_order["product_id"], ORIGINAL_ITEM_ID),
        )
        unavailable_variant = cur.fetchone()

        # Find a payment method belonging to another customer.
        cur.execute(
            """
            SELECT payment_method_id
            FROM payment_methods
            WHERE user_id <> %s
            LIMIT 1
            """,
            (USER_ID,),
        )
        foreign_payment_method = cur.fetchone()

if not foreign_variant or not foreign_payment_method:
    raise RuntimeError("Could not find records for negative tests.")

print("\nTEST ORDER")
print({
    "order_id": ORDER_ID,
    "user_id": USER_ID,
    "original_item_id": ORDER_ITEM_ID,
    "original_variant": ORIGINAL_ITEM_ID,
    "replacement_variant": REPLACEMENT_ITEM_ID,
    "payment_method": PAYMENT_METHOD_ID,
})


def create_confirmed_exchange(items, payment_method):
    details = {
        "items": sorted(
            items,
            key=lambda item: item["order_item_id"],
        ),
        "payment_method_id": payment_method,
    }

    created = create_action_confirmation(
        order_id=ORDER_ID,
        user_id=USER_ID,
        action_type="exchange",
        confirmation_details=details,
    )

    assert created["success"] is True

    confirmation_id = created["confirmation_id"]

    confirmed = record_action_confirmation(
        confirmation_id=confirmation_id,
        order_id=ORDER_ID,
        user_id=USER_ID,
        action_type="exchange",
    )

    assert confirmed["success"] is True

    return confirmation_id


def expire_test_confirmation(confirmation_id):
    with get_writer_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE action_confirmations
                SET status = 'expired'
                WHERE confirmation_id = %s
                  AND status IN ('pending', 'confirmed')
                """,
                (confirmation_id,),
            )


# TEST 1: Exchange without customer approval
pending = create_action_confirmation(
    order_id=ORDER_ID,
    user_id=USER_ID,
    action_type="exchange",
    confirmation_details={
        "items": VALID_ITEMS,
        "payment_method_id": PAYMENT_METHOD_ID,
    },
)

unconfirmed = exchange_items(
    ORDER_ID,
    USER_ID,
    VALID_ITEMS,
    PAYMENT_METHOD_ID,
    pending["confirmation_id"],
)

print("\nTEST 1 - Exchange without approval")
print(unconfirmed)
assert unconfirmed["success"] is False

expire_test_confirmation(pending["confirmation_id"])


# TEST 2: Change replacement variant after approval
confirmation_id = create_confirmed_exchange(
    VALID_ITEMS,
    PAYMENT_METHOD_ID,
)

changed_items = [{
    "order_item_id": ORDER_ITEM_ID,
    "replacement_item_id": (
        alternate_variant["item_id"]
        if alternate_variant
        else foreign_variant["item_id"]
    ),
}]

changed_result = exchange_items(
    ORDER_ID,
    USER_ID,
    changed_items,
    PAYMENT_METHOD_ID,
    confirmation_id,
)

print("\nTEST 2 - Changed replacement after approval")
print(changed_result)
assert changed_result["success"] is False
assert "match" in changed_result["message"].lower()

expire_test_confirmation(confirmation_id)


# TEST 3: Attempt to exchange for a different product
wrong_product_items = [{
    "order_item_id": ORDER_ITEM_ID,
    "replacement_item_id": foreign_variant["item_id"],
}]

confirmation_id = create_confirmed_exchange(
    wrong_product_items,
    PAYMENT_METHOD_ID,
)

wrong_product = exchange_items(
    ORDER_ID,
    USER_ID,
    wrong_product_items,
    PAYMENT_METHOD_ID,
    confirmation_id,
)

print("\nTEST 3 - Different product")
print(wrong_product)
assert wrong_product["success"] is False
assert "same product" in wrong_product["message"].lower()

expire_test_confirmation(confirmation_id)


# TEST 4: Another customer's payment method
foreign_method = foreign_payment_method["payment_method_id"]

confirmation_id = create_confirmed_exchange(
    VALID_ITEMS,
    foreign_method,
)

invalid_payment = exchange_items(
    ORDER_ID,
    USER_ID,
    VALID_ITEMS,
    foreign_method,
    confirmation_id,
)

print("\nTEST 4 - Another customer's payment method")
print(invalid_payment)
assert invalid_payment["success"] is False
assert "does not belong" in invalid_payment["message"].lower()

expire_test_confirmation(confirmation_id)


# TEST 5: Unavailable replacement, if dataset has one
if unavailable_variant:
    unavailable_items = [{
        "order_item_id": ORDER_ITEM_ID,
        "replacement_item_id": unavailable_variant["item_id"],
    }]

    confirmation_id = create_confirmed_exchange(
        unavailable_items,
        PAYMENT_METHOD_ID,
    )

    unavailable_result = exchange_items(
        ORDER_ID,
        USER_ID,
        unavailable_items,
        PAYMENT_METHOD_ID,
        confirmation_id,
    )

    print("\nTEST 5 - Unavailable replacement")
    print(unavailable_result)
    assert unavailable_result["success"] is False
    assert "unavailable" in unavailable_result["message"].lower()

    expire_test_confirmation(confirmation_id)
else:
    print("\nTEST 5 - Unavailable replacement")
    print("SKIPPED: No unavailable alternative found for this product.")


# TEST 6: Valid exchange
confirmation_id = create_confirmed_exchange(
    VALID_ITEMS,
    PAYMENT_METHOD_ID,
)

with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*) AS payment_count
            FROM payments
            WHERE order_id = %s
            """,
            (ORDER_ID,),
        )
        payments_before = cur.fetchone()["payment_count"]

success = exchange_items(
    ORDER_ID,
    USER_ID,
    VALID_ITEMS,
    PAYMENT_METHOD_ID,
    confirmation_id,
)

print("\nTEST 6 - Valid exchange")
print(success)
assert success["success"] is True


# TEST 7: Verify final database state
with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT status
            FROM orders
            WHERE order_id = %s
            """,
            (ORDER_ID,),
        )
        order_state = cur.fetchone()

        cur.execute(
            """
            SELECT action_id, action_type, payment_method_id
            FROM order_actions
            WHERE order_id = %s
              AND action_type = 'exchange'
            """,
            (ORDER_ID,),
        )
        actions = cur.fetchall()

        cur.execute(
            """
            SELECT order_item_id, replacement_item_id, price_difference
            FROM order_action_items
            WHERE action_id = %s
            """,
            (actions[0]["action_id"],),
        )
        action_items = cur.fetchall()

        cur.execute(
            """
            SELECT status, confirmation_details
            FROM action_confirmations
            WHERE confirmation_id = %s
            """,
            (confirmation_id,),
        )
        confirmation_state = cur.fetchone()

        cur.execute(
            """
            SELECT COUNT(*) AS payment_count
            FROM payments
            WHERE order_id = %s
            """,
            (ORDER_ID,),
        )
        payments_after = cur.fetchone()["payment_count"]

print("\nFINAL DATABASE STATE")
print("Order:", order_state)
print("Actions:", actions)
print("Action items:", action_items)
print("Confirmation:", confirmation_state)
print("Payments before/after:", payments_before, payments_after)

assert order_state["status"] == "exchange requested"
assert len(actions) == 1
assert len(action_items) == 1
assert action_items[0]["order_item_id"] == ORDER_ITEM_ID
assert action_items[0]["replacement_item_id"] == REPLACEMENT_ITEM_ID
assert confirmation_state["status"] == "consumed"
assert payments_after == payments_before

print("\nALL EXCHANGE TESTS PASSED.")

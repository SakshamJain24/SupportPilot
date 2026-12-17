
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database import get_db_connection, get_writer_connection
from src.tools.confirmation_tools import (
    create_action_confirmation,
    record_action_confirmation,
)
from src.tools.action_tools import return_items


# Find a delivered order with at least two items and an original payment.
with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT o.order_id, o.user_id
            FROM orders o
            JOIN order_items oi ON oi.order_id = o.order_id
            WHERE o.status = 'delivered'
              AND NOT EXISTS (
                  SELECT 1
                  FROM order_actions oa
                  WHERE oa.order_id = o.order_id
                    AND oa.action_type = 'return'
              )
              AND EXISTS (
                  SELECT 1
                  FROM payments p
                  WHERE p.order_id = o.order_id
                    AND p.transaction_type = 'payment'
              )
            GROUP BY o.order_id, o.user_id
            HAVING COUNT(oi.order_item_id) >= 2
            ORDER BY o.order_id
            LIMIT 1
            """
        )
        test_order = cur.fetchone()

if not test_order:
    raise RuntimeError("No eligible delivered test order found.")

ORDER_ID = test_order["order_id"]
USER_ID = test_order["user_id"]

with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT order_item_id
            FROM order_items
            WHERE order_id = %s
            ORDER BY order_item_id
            """,
            (ORDER_ID,),
        )
        item_ids = [row["order_item_id"] for row in cur.fetchall()]

        cur.execute(
            """
            SELECT payment_method_id
            FROM payments
            WHERE order_id = %s
              AND transaction_type = 'payment'
            """,
            (ORDER_ID,),
        )
        original_payment = cur.fetchone()

        cur.execute(
            """
            SELECT oi.order_item_id
            FROM order_items oi
            WHERE oi.order_id <> %s
            ORDER BY oi.order_item_id
            LIMIT 1
            """,
            (ORDER_ID,),
        )
        foreign_item = cur.fetchone()

        cur.execute(
            """
            SELECT payment_method_id
            FROM payment_methods
            WHERE source = 'gift_card'
              AND user_id <> %s
            LIMIT 1
            """,
            (USER_ID,),
        )
        foreign_gift_card = cur.fetchone()

if not foreign_item or not foreign_gift_card:
    raise RuntimeError("Could not find records for negative tests.")

ITEM_IDS = [item_ids[0]]
REFUND_METHOD = original_payment["payment_method_id"]

print("\nTEST ORDER")
print({
    "order_id": ORDER_ID,
    "user_id": USER_ID,
    "item_ids": ITEM_IDS,
    "refund_method": REFUND_METHOD,
})


def create_confirmed_return(item_list, payment_method):
    details = {
        "order_item_ids": sorted(item_list),
        "refund_payment_method_id": payment_method,
    }

    created = create_action_confirmation(
        order_id=ORDER_ID,
        user_id=USER_ID,
        action_type="return",
        confirmation_details=details,
    )

    assert created["success"] is True

    confirmation_id = created["confirmation_id"]

    confirmed = record_action_confirmation(
        confirmation_id=confirmation_id,
        order_id=ORDER_ID,
        user_id=USER_ID,
        action_type="return",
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
                  AND status = 'confirmed'
                """,
                (confirmation_id,),
            )


# TEST 1: Return without confirmation
pending_confirmation = create_action_confirmation(
    order_id=ORDER_ID,
    user_id=USER_ID,
    action_type="return",
    confirmation_details={
        "order_item_ids": ITEM_IDS,
        "refund_payment_method_id": REFUND_METHOD,
    },
)

unconfirmed = return_items(
    ORDER_ID,
    USER_ID,
    ITEM_IDS,
    REFUND_METHOD,
    pending_confirmation["confirmation_id"],
)

print("\nTEST 1 - Return without approval")
print(unconfirmed)
assert unconfirmed["success"] is False


# TEST 2: Change item list after approval
confirmation_id = create_confirmed_return(
    ITEM_IDS,
    REFUND_METHOD,
)

altered_items = sorted(ITEM_IDS + [item_ids[1]])

mismatched = return_items(
    ORDER_ID,
    USER_ID,
    altered_items,
    REFUND_METHOD,
    confirmation_id,
)

print("\nTEST 2 - Changed item list")
print(mismatched)
assert mismatched["success"] is False

expire_test_confirmation(confirmation_id)


# TEST 3: Try returning an item from another order
foreign_item_id = foreign_item["order_item_id"]

confirmation_id = create_confirmed_return(
    [foreign_item_id],
    REFUND_METHOD,
)

foreign_item_result = return_items(
    ORDER_ID,
    USER_ID,
    [foreign_item_id],
    REFUND_METHOD,
    confirmation_id,
)

print("\nTEST 3 - Item from another order")
print(foreign_item_result)
assert foreign_item_result["success"] is False

expire_test_confirmation(confirmation_id)


# TEST 4: Try using another customer's gift card
foreign_method = foreign_gift_card["payment_method_id"]

confirmation_id = create_confirmed_return(
    ITEM_IDS,
    foreign_method,
)

invalid_method = return_items(
    ORDER_ID,
    USER_ID,
    ITEM_IDS,
    foreign_method,
    confirmation_id,
)

print("\nTEST 4 - Another customer's gift card")
print(invalid_method)
assert invalid_method["success"] is False

expire_test_confirmation(confirmation_id)


# TEST 5: Valid return
confirmation_id = create_confirmed_return(
    ITEM_IDS,
    REFUND_METHOD,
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

success = return_items(
    ORDER_ID,
    USER_ID,
    ITEM_IDS,
    REFUND_METHOD,
    confirmation_id,
)

print("\nTEST 5 - Valid return")
print(success)
assert success["success"] is True


# TEST 6: Verify final database state
with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT status FROM orders WHERE order_id = %s",
            (ORDER_ID,),
        )
        order_state = cur.fetchone()

        cur.execute(
            """
            SELECT action_type, payment_method_id
            FROM order_actions
            WHERE order_id = %s
              AND action_type = 'return'
            """,
            (ORDER_ID,),
        )
        actions = cur.fetchall()

        cur.execute(
            """
            SELECT order_item_id, replacement_item_id
            FROM order_action_items
            WHERE action_id = (
                SELECT action_id
                FROM order_actions
                WHERE order_id = %s
                  AND action_type = 'return'
            )
            """,
            (ORDER_ID,),
        )
        action_items = cur.fetchall()

        cur.execute(
            """
            SELECT status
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

assert order_state["status"] == "return requested"
assert len(actions) == 1
assert len(action_items) == len(ITEM_IDS)
assert action_items[0]["order_item_id"] == ITEM_IDS[0]
assert action_items[0]["replacement_item_id"] is None
assert confirmation_state["status"] == "consumed"
assert payments_after == payments_before

print("\nALL RETURN TESTS PASSED.")

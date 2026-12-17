
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database import get_db_connection, get_writer_connection
from src.tools.confirmation_tools import (
    create_action_confirmation,
    record_action_confirmation,
)
from src.tools.action_tools import change_shipping_address


# Find a pending order that has not already had its address changed.
with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                o.order_id,
                o.user_id,
                o.address1,
                o.address2,
                o.city,
                o.state,
                o.country,
                o.zip
            FROM orders o
            WHERE o.status = 'pending'
              AND NOT EXISTS (
                  SELECT 1
                  FROM order_actions oa
                  WHERE oa.order_id = o.order_id
                    AND oa.action_type = 'address_change'
              )
            ORDER BY o.order_id
            LIMIT 1
            """
        )
        test_order = cur.fetchone()

        cur.execute(
            """
            SELECT user_id
            FROM users
            WHERE user_id <> %s
            LIMIT 1
            """,
            (test_order["user_id"],),
        )
        another_user = cur.fetchone()

        cur.execute(
            """
            SELECT order_id, user_id
            FROM orders
            WHERE status <> 'pending'
            LIMIT 1
            """
        )
        non_pending_order = cur.fetchone()


if not test_order or not another_user or not non_pending_order:
    raise RuntimeError("Could not find suitable test records.")


ORDER_ID = test_order["order_id"]
USER_ID = test_order["user_id"]

NEW_ADDRESS = {
    "address1": "123 SupportPilot Test Street",
    "address2": "Apartment 5",
    "city": "Pune",
    "state": "Maharashtra",
    "country": "India",
    "zip": "411001",
}

CHANGED_ADDRESS = {
    **NEW_ADDRESS,
    "address1": "999 Different Street",
}


def create_confirmed_address_change(address):
    created = create_action_confirmation(
        order_id=ORDER_ID,
        user_id=USER_ID,
        action_type="address_change",
        confirmation_details={"new_address": address},
    )

    assert created["success"] is True

    confirmation_id = created["confirmation_id"]

    confirmed = record_action_confirmation(
        confirmation_id=confirmation_id,
        order_id=ORDER_ID,
        user_id=USER_ID,
        action_type="address_change",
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


print("\nTEST ORDER")
print(ORDER_ID, USER_ID)


# TEST 1: Address change without approval
pending = create_action_confirmation(
    order_id=ORDER_ID,
    user_id=USER_ID,
    action_type="address_change",
    confirmation_details={"new_address": NEW_ADDRESS},
)

result = change_shipping_address(
    ORDER_ID,
    USER_ID,
    NEW_ADDRESS,
    pending["confirmation_id"],
)

print("\nTEST 1 - Without approval")
print(result)
assert result["success"] is False
expire_test_confirmation(pending["confirmation_id"])


# TEST 2: Change address after approval
confirmation_id = create_confirmed_address_change(NEW_ADDRESS)

result = change_shipping_address(
    ORDER_ID,
    USER_ID,
    CHANGED_ADDRESS,
    confirmation_id,
)

print("\nTEST 2 - Changed address after approval")
print(result)
assert result["success"] is False
assert "match" in result["message"].lower()
expire_test_confirmation(confirmation_id)


# TEST 3: Another customer attempts the change
confirmation_id = create_confirmed_address_change(NEW_ADDRESS)

result = change_shipping_address(
    ORDER_ID,
    another_user["user_id"],
    NEW_ADDRESS,
    confirmation_id,
)

print("\nTEST 3 - Wrong customer")
print(result)
assert result["success"] is False
assert "not found" in result["message"].lower()
expire_test_confirmation(confirmation_id)


# TEST 4: Non-pending order
result = change_shipping_address(
    non_pending_order["order_id"],
    non_pending_order["user_id"],
    NEW_ADDRESS,
    str(uuid.uuid4()),
)

print("\nTEST 4 - Non-pending order")
print(result)
assert result["success"] is False
assert "pending" in result["message"].lower()


# TEST 5: Valid address change
confirmation_id = create_confirmed_address_change(NEW_ADDRESS)

success = change_shipping_address(
    ORDER_ID,
    USER_ID,
    NEW_ADDRESS,
    confirmation_id,
)

print("\nTEST 5 - Valid address change")
print(success)
assert success["success"] is True


# TEST 6: Verify final database state
with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT status, address1, address2, city, state, country, zip
            FROM orders
            WHERE order_id = %s
            """,
            (ORDER_ID,),
        )
        order_state = cur.fetchone()

        cur.execute(
            """
            SELECT action_id, old_address, new_address
            FROM order_actions
            WHERE order_id = %s
              AND action_type = 'address_change'
            """,
            (ORDER_ID,),
        )
        actions = cur.fetchall()

        cur.execute(
            """
            SELECT status
            FROM action_confirmations
            WHERE confirmation_id = %s
            """,
            (confirmation_id,),
        )
        confirmation_state = cur.fetchone()


print("\nFINAL DATABASE STATE")
print("Order:", order_state)
print("Action:", actions)
print("Confirmation:", confirmation_state)

assert order_state["status"] == "pending"
assert order_state["address1"] == NEW_ADDRESS["address1"]
assert order_state["city"] == NEW_ADDRESS["city"]
assert order_state["state"] == NEW_ADDRESS["state"]
assert order_state["country"] == NEW_ADDRESS["country"]
assert order_state["zip"] == NEW_ADDRESS["zip"]

assert len(actions) == 1
assert actions[0]["old_address"]["address1"] == test_order["address1"]
assert actions[0]["new_address"] == NEW_ADDRESS
assert confirmation_state["status"] == "consumed"

print("\nALL ADDRESS CHANGE TESTS PASSED.")


import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database import get_db_connection
from src.tools.confirmation_tools import (
    create_cancellation_confirmation,
    record_customer_confirmation,
)
from src.tools.action_tools import cancel_order


# 1. Find a suitable test order:
# pending, exactly one original payment,
# no existing refund and no previous cancellation.

with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                o.order_id,
                o.user_id
            FROM orders o
            JOIN payments p
                ON p.order_id = o.order_id
               AND p.transaction_type = 'payment'
            WHERE o.status = 'pending'
              AND NOT EXISTS (
                  SELECT 1
                  FROM payments r
                  WHERE r.order_id = o.order_id
                    AND r.transaction_type = 'refund'
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM order_actions a
                  WHERE a.order_id = o.order_id
                    AND a.action_type = 'cancel'
              )
            GROUP BY o.order_id, o.user_id
            HAVING COUNT(p.payment_id) = 1
            LIMIT 1
            """
        )

        order = cur.fetchone()


assert order is not None, "No eligible test order found."

order_id = order["order_id"]
user_id = order["user_id"]

print("\nTEST ORDER")
print(order)


# 2. Create a confirmation request
created = create_cancellation_confirmation(
    order_id=order_id,
    user_id=user_id,
    reason="no longer needed",
)

print("\nTEST 1 - Create confirmation")
print(created)

assert created["success"] is True

confirmation_id = created["confirmation_id"]


# 3. Record explicit customer confirmation

confirmed = record_customer_confirmation(
    confirmation_id=confirmation_id,
    order_id=order_id,
    user_id=user_id,
)

print("\nTEST 2 - Customer confirmation")
print(confirmed)

assert confirmed["success"] is True


# 4. Try an invalid cancellation reason

invalid = cancel_order(
    order_id=order_id,
    authenticated_user_id=user_id,
    reason="changed my mind",
    confirmation_id=confirmation_id,
)

print("\nTEST 3 - Invalid reason")
print(invalid)

assert invalid["success"] is False


# 5. Perform actual cancellation

result = cancel_order(
    order_id=order_id,
    authenticated_user_id=user_id,
    reason="no longer needed",
    confirmation_id=confirmation_id,
)

print("\nTEST 4 - Successful cancellation")
print(result)

assert result["success"] is True


# 6. Attempt to reuse the confirmation

reuse = cancel_order(
    order_id=order_id,
    authenticated_user_id=user_id,
    reason="no longer needed",
    confirmation_id=confirmation_id,
)

print("\nTEST 5 - Reuse confirmation")
print(reuse)

assert reuse["success"] is False


# 7. Verify final database state

with get_db_connection() as conn:
    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT status
            FROM orders
            WHERE order_id = %s
            """,
            (order_id,),
        )
        final_order = cur.fetchone()

        cur.execute(
            """
            SELECT transaction_type, amount, payment_method_id
            FROM payments
            WHERE order_id = %s
            ORDER BY payment_id
            """,
            (order_id,),
        )
        payments = cur.fetchall()

        cur.execute(
            """
            SELECT action_type, reason, payment_method_id
            FROM order_actions
            WHERE order_id = %s
            """,
            (order_id,),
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
print("Order:", final_order)
print("Payments:", payments)
print("Actions:", actions)
print("Confirmation:", confirmation_state)

assert final_order["status"] == "cancelled"
assert len(payments) == 2
assert len(actions) == 1
assert confirmation_state["status"] == "consumed"

original_payment = next(
    p for p in payments if p["transaction_type"] == "payment"
)
refund = next(
    p for p in payments if p["transaction_type"] == "refund"
)

assert refund["amount"] == original_payment["amount"]
assert (
    refund["payment_method_id"]
    == original_payment["payment_method_id"]
)

print("\nALL CANCELLATION TESTS PASSED.")


import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database import get_db_connection
from src.tools.confirmation_tools import (
    create_cancellation_confirmation,
    record_customer_confirmation,
)
from src.tools.action_tools import cancel_order


REASON = "no longer needed"
WRONG_REASON = "ordered by mistake"


# Find a fresh pending order with an original payment.
with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT o.order_id, o.user_id
            FROM orders o
            WHERE o.status = 'pending'
              AND EXISTS (
                  SELECT 1
                  FROM payments p
                  WHERE p.order_id = o.order_id
                    AND p.transaction_type = 'payment'
              )
            ORDER BY o.order_id
            LIMIT 1
            """
        )
        test_order = cur.fetchone()

if not test_order:
    raise RuntimeError("No eligible pending test order found.")

ORDER_ID = test_order["order_id"]
USER_ID = test_order["user_id"]

print("\nTEST ORDER")
print({"order_id": ORDER_ID, "user_id": USER_ID})


# TEST 1: Create confirmation with approved reason
created = create_cancellation_confirmation(
    order_id=ORDER_ID,
    user_id=USER_ID,
    reason=REASON,
)

print("\nTEST 1 - Create confirmation")
print(created)
assert created["success"] is True

confirmation_id = created["confirmation_id"]


# TEST 2: Attempt cancellation before approval
unconfirmed = cancel_order(
    order_id=ORDER_ID,
    authenticated_user_id=USER_ID,
    reason=REASON,
    confirmation_id=confirmation_id,
)

print("\nTEST 2 - Cancellation without confirmation")
print(unconfirmed)
assert unconfirmed["success"] is False


# TEST 3: Record explicit customer approval
confirmed = record_customer_confirmation(
    confirmation_id=confirmation_id,
    order_id=ORDER_ID,
    user_id=USER_ID,
)

print("\nTEST 3 - Record customer confirmation")
print(confirmed)
assert confirmed["success"] is True


# TEST 4: Try changing the reason after approval
wrong_reason = cancel_order(
    order_id=ORDER_ID,
    authenticated_user_id=USER_ID,
    reason=WRONG_REASON,
    confirmation_id=confirmation_id,
)

print("\nTEST 4 - Changed reason after approval")
print(wrong_reason)

assert wrong_reason["success"] is False
assert "do not match" in wrong_reason["message"].lower()


# TEST 5: Execute cancellation with the approved reason
cancelled = cancel_order(
    order_id=ORDER_ID,
    authenticated_user_id=USER_ID,
    reason=REASON,
    confirmation_id=confirmation_id,
)

print("\nTEST 5 - Cancellation with approved reason")
print(cancelled)
assert cancelled["success"] is True


# TEST 6: Verify confirmation was consumed
with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT status, confirmation_details
            FROM action_confirmations
            WHERE confirmation_id = %s
            """,
            (confirmation_id,),
        )
        confirmation_state = cur.fetchone()

print("\nTEST 6 - Confirmation database state")
print(confirmation_state)

assert confirmation_state["status"] == "consumed"
assert confirmation_state["confirmation_details"] == {
    "reason": REASON
}


# TEST 7: Try reusing the consumed confirmation
reused = cancel_order(
    order_id=ORDER_ID,
    authenticated_user_id=USER_ID,
    reason=REASON,
    confirmation_id=confirmation_id,
)

print("\nTEST 7 - Reuse consumed confirmation")
print(reused)
assert reused["success"] is False


print("\nALL CONFIRMATION TESTS PASSED.")

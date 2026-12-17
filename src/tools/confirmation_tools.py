
from typing import Any

from psycopg.types.json import Jsonb

from src.database import get_writer_connection


SUPPORTED_ACTIONS = {
    "cancel": "pending",
    "return": "delivered",
    "exchange": "delivered",
    "address_change": "pending",
}

ALLOWED_CANCELLATION_REASONS = {
    "no longer needed",
    "ordered by mistake",
}


def create_action_confirmation(
    order_id: str,
    user_id: str,
    action_type: str,
    confirmation_details: dict[str, Any],
) -> dict:
    """Create a pending confirmation with exact action details."""

    if action_type not in SUPPORTED_ACTIONS:
        return {
            "success": False,
            "message": "Unsupported action type.",
        }

    if not isinstance(confirmation_details, dict):
        return {
            "success": False,
            "message": "Confirmation details must be an object.",
        }

    required_status = SUPPORTED_ACTIONS[action_type]

    with get_writer_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT status
                FROM orders
                WHERE order_id = %s
                  AND user_id = %s
                """,
                (order_id, user_id),
            )

            order = cur.fetchone()

            if not order:
                return {
                    "success": False,
                    "message": "Order not found for this customer.",
                }

            if order["status"] != required_status:
                return {
                    "success": False,
                    "message": (
                        f"This action requires an order "
                        f"with status '{required_status}'."
                    ),
                }

            cur.execute(
                """
                INSERT INTO action_confirmations (
                    order_id,
                    user_id,
                    action_type,
                    confirmation_details
                )
                VALUES (%s, %s, %s, %s)
                RETURNING confirmation_id, expires_at
                """,
                (
                    order_id,
                    user_id,
                    action_type,
                    Jsonb(confirmation_details),
                ),
            )

            confirmation = cur.fetchone()

            return {
                "success": True,
                "confirmation_id": str(
                    confirmation["confirmation_id"]
                ),
                "expires_at": confirmation["expires_at"].isoformat(),
                "message": "Awaiting customer confirmation.",
            }


def record_action_confirmation(
    confirmation_id: str,
    order_id: str,
    user_id: str,
    action_type: str,
) -> dict:
    """Record explicit customer approval."""

    if action_type not in SUPPORTED_ACTIONS:
        return {
            "success": False,
            "message": "Unsupported action type.",
        }

    with get_writer_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE action_confirmations
                SET status = 'confirmed',
                    confirmed_at = NOW()
                WHERE confirmation_id = %s
                  AND order_id = %s
                  AND user_id = %s
                  AND action_type = %s
                  AND status = 'pending'
                  AND expires_at > NOW()
                RETURNING confirmation_id
                """,
                (
                    confirmation_id,
                    order_id,
                    user_id,
                    action_type,
                ),
            )

            if not cur.fetchone():
                return {
                    "success": False,
                    "message": (
                        "Confirmation is invalid, expired, "
                        "or already used."
                    ),
                }

            return {
                "success": True,
                "message": "Customer confirmation recorded.",
            }


def validate_action_confirmation(
    cur,
    confirmation_id: str,
    order_id: str,
    user_id: str,
    action_type: str,
    confirmation_details: dict[str, Any],
) -> dict:
    """
    Validate confirmation inside the action transaction.
    Lock the confirmation row until that transaction finishes.
    """

    cur.execute(
        """
        SELECT confirmation_details
        FROM action_confirmations
        WHERE confirmation_id = %s
          AND order_id = %s
          AND user_id = %s
          AND action_type = %s
          AND status = 'confirmed'
          AND expires_at > NOW()
        FOR UPDATE
        """,
        (
            confirmation_id,
            order_id,
            user_id,
            action_type,
        ),
    )

    confirmation = cur.fetchone()

    if not confirmation:
        return {
            "success": False,
            "message": (
                "Confirmation is invalid, expired, "
                "or not approved."
            ),
        }

    if confirmation["confirmation_details"] != confirmation_details:
        return {
            "success": False,
            "message": (
                "Action details do not match what "
                "the customer approved."
            ),
        }

    return {"success": True}


def consume_action_confirmation(
    cur,
    confirmation_id: str,
) -> None:
    """Consume confirmation inside the action transaction."""

    cur.execute(
        """
        UPDATE action_confirmations
        SET status = 'consumed'
        WHERE confirmation_id = %s
          AND status = 'confirmed'
        RETURNING confirmation_id
        """,
        (confirmation_id,),
    )

    if not cur.fetchone():
        raise RuntimeError(
            "Could not consume action confirmation."
        )


def create_cancellation_confirmation(
    order_id: str,
    user_id: str,
    reason: str,
) -> dict:
    """Create a cancellation confirmation for an approved reason."""

    if reason not in ALLOWED_CANCELLATION_REASONS:
        return {
            "success": False,
            "message": "Invalid cancellation reason.",
        }

    return create_action_confirmation(
        order_id=order_id,
        user_id=user_id,
        action_type="cancel",
        confirmation_details={"reason": reason},
    )


def record_customer_confirmation(
    confirmation_id: str,
    order_id: str,
    user_id: str,
) -> dict:
    """Backward-compatible wrapper for cancellation confirmation."""

    return record_action_confirmation(
        confirmation_id=confirmation_id,
        order_id=order_id,
        user_id=user_id,
        action_type="cancel",
    )

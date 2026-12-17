
from src.database import get_writer_connection

from src.tools.confirmation_tools import (
    validate_action_confirmation,
    consume_action_confirmation,
)

from src.tools.confirmation_tools import (
    validate_action_confirmation,
    consume_action_confirmation,
)

def cancel_order(
    order_id: str,
    authenticated_user_id: str,
    reason: str,
    confirmation_id: str,
) -> dict:
    """
    Cancel an eligible order and issue a full refund.

    The supplied reason must exactly match the
    reason stored in the customer's confirmation.

    All database changes happen in one transaction.
    """

    allowed_reasons = {
        "no longer needed",
        "ordered by mistake",
    }

    if reason not in allowed_reasons:
        return {
            "success": False,
            "message": "Invalid cancellation reason.",
        }

    with get_writer_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:

                # 1. Lock the order and verify ownership
                cur.execute(
                    """
                    SELECT order_id, user_id, status
                    FROM orders
                    WHERE order_id = %s
                      AND user_id = %s
                    FOR UPDATE
                    """,
                    (order_id, authenticated_user_id),
                )

                order = cur.fetchone()

                if not order:
                    return {
                        "success": False,
                        "message": "Order not found for this customer.",
                    }

                # 2. Verify order status
                if order["status"] != "pending":
                    return {
                        "success": False,
                        "message": "Only pending orders can be cancelled.",
                    }

                # 3. Check for an existing cancellation
                cur.execute(
                    """
                    SELECT action_id
                    FROM order_actions
                    WHERE order_id = %s
                      AND action_type = 'cancel'
                    """,
                    (order_id,),
                )

                if cur.fetchone():
                    return {
                        "success": False,
                        "message": "This order has already been cancelled.",
                    }

                # 4. Verify the exact customer-approved details
                confirmation_check = validate_action_confirmation(
                    cur=cur,
                    confirmation_id=confirmation_id,
                    order_id=order_id,
                    user_id=authenticated_user_id,
                    action_type="cancel",
                    confirmation_details={"reason": reason},
                )

                if not confirmation_check["success"]:
                    return confirmation_check

                # 5. Retrieve and lock the original payment
                cur.execute(
                    """
                    SELECT payment_id, amount, payment_method_id
                    FROM payments
                    WHERE order_id = %s
                      AND transaction_type = 'payment'
                    FOR UPDATE
                    """,
                    (order_id,),
                )

                original_payments = cur.fetchall()

                if len(original_payments) != 1:
                    return {
                        "success": False,
                        "message": (
                            "Unable to process refund: "
                            "expected exactly one original payment."
                        ),
                    }

                original_payment = original_payments[0]

                # 6. Check for an existing refund
                cur.execute(
                    """
                    SELECT payment_id
                    FROM payments
                    WHERE order_id = %s
                      AND transaction_type = 'refund'
                    """,
                    (order_id,),
                )

                if cur.fetchone():
                    return {
                        "success": False,
                        "message": "A refund already exists for this order.",
                    }

                # 7. Update order status
                cur.execute(
                    """
                    UPDATE orders
                    SET status = 'cancelled'
                    WHERE order_id = %s
                    """,
                    (order_id,),
                )

                # 8. Record cancellation
                cur.execute(
                    """
                    INSERT INTO order_actions (
                        order_id,
                        action_type,
                        reason,
                        payment_method_id
                    )
                    VALUES (%s, 'cancel', %s, %s)
                    """,
                    (
                        order_id,
                        reason,
                        original_payment["payment_method_id"],
                    ),
                )

                # 9. Record full refund
                cur.execute(
                    """
                    INSERT INTO payments (
                        order_id,
                        transaction_type,
                        amount,
                        payment_method_id
                    )
                    VALUES (%s, 'refund', %s, %s)
                    """,
                    (
                        order_id,
                        original_payment["amount"],
                        original_payment["payment_method_id"],
                    ),
                )

                # 10. Consume confirmation in this transaction
                consume_action_confirmation(
                    cur=cur,
                    confirmation_id=confirmation_id,
                )

                return {
                    "success": True,
                    "message": "Order cancelled and full refund recorded.",
                    "order_id": order_id,
                    "refund_amount": str(original_payment["amount"]),
                    "payment_method_id": (
                        original_payment["payment_method_id"]
                    ),
                }


def return_items(
    order_id: str,
    authenticated_user_id: str,
    order_item_ids: list[int],
    refund_payment_method_id: str,
    confirmation_id: str,
) -> dict:
    """
    Request a return for selected items from a delivered order.

    No refund is issued here. This function records the
    return request and the customer's selected refund method.
    """

    # 1. Validate input
    if not isinstance(order_item_ids, list) or not order_item_ids:
        return {
            "success": False,
            "message": "At least one order item must be selected.",
        }

    if any(type(item_id) is not int or item_id <= 0
           for item_id in order_item_ids):
        return {
            "success": False,
            "message": "Invalid order item IDs.",
        }

    if len(order_item_ids) != len(set(order_item_ids)):
        return {
            "success": False,
            "message": "Duplicate order item IDs are not allowed.",
        }

    if not refund_payment_method_id:
        return {
            "success": False,
            "message": "A refund payment method is required.",
        }

    # Canonical ordering ensures consistent confirmation comparison.
    order_item_ids = sorted(order_item_ids)

    with get_writer_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:

                # 2. Lock the order and verify ownership
                cur.execute(
                    """
                    SELECT order_id, user_id, status
                    FROM orders
                    WHERE order_id = %s
                      AND user_id = %s
                    FOR UPDATE
                    """,
                    (order_id, authenticated_user_id),
                )

                order = cur.fetchone()

                if not order:
                    return {
                        "success": False,
                        "message": "Order not found for this customer.",
                    }

                # 3. Only delivered orders can be returned
                if order["status"] != "delivered":
                    return {
                        "success": False,
                        "message": "Only delivered orders can be returned.",
                    }

                # 4. Prevent an existing return request
                cur.execute(
                    """
                    SELECT action_id
                    FROM order_actions
                    WHERE order_id = %s
                      AND action_type = 'return'
                    """,
                    (order_id,),
                )

                if cur.fetchone():
                    return {
                        "success": False,
                        "message": "A return has already been requested.",
                    }

                # 5. Verify the exact customer-approved details
                confirmation_check = validate_action_confirmation(
                    cur=cur,
                    confirmation_id=confirmation_id,
                    order_id=order_id,
                    user_id=authenticated_user_id,
                    action_type="return",
                    confirmation_details={
                        "order_item_ids": order_item_ids,
                        "refund_payment_method_id": refund_payment_method_id,
                    },
                )

                if not confirmation_check["success"]:
                    return confirmation_check

                # 6. Verify all selected items belong to this order
                cur.execute(
                    """
                    SELECT order_item_id
                    FROM order_items
                    WHERE order_id = %s
                      AND order_item_id = ANY(%s)
                    """,
                    (order_id, order_item_ids),
                )

                found_item_ids = {
                    row["order_item_id"]
                    for row in cur.fetchall()
                }

                if found_item_ids != set(order_item_ids):
                    return {
                        "success": False,
                        "message": (
                            "One or more selected items do not "
                            "belong to this order."
                        ),
                    }

                # 7. Find the original payment method
                cur.execute(
                    """
                    SELECT p.payment_method_id, pm.user_id
                    FROM payments p
                    JOIN payment_methods pm
                      ON pm.payment_method_id = p.payment_method_id
                    WHERE p.order_id = %s
                      AND p.transaction_type = 'payment'
                    FOR UPDATE OF p
                    """,
                    (order_id,),
                )

                original_payments = cur.fetchall()

                if len(original_payments) != 1:
                    return {
                        "success": False,
                        "message": (
                            "Unable to verify the original "
                            "payment method."
                        ),
                    }

                original_payment = original_payments[0]

                if original_payment["user_id"] != authenticated_user_id:
                    return {
                        "success": False,
                        "message": "Original payment ownership could not be verified.",
                    }

                # 8. Validate the selected refund method
                if refund_payment_method_id != original_payment["payment_method_id"]:

                    cur.execute(
                        """
                        SELECT payment_method_id
                        FROM payment_methods
                        WHERE payment_method_id = %s
                          AND user_id = %s
                          AND source = 'gift_card'
                        """,
                        (
                            refund_payment_method_id,
                            authenticated_user_id,
                        ),
                    )

                    gift_card = cur.fetchone()

                    if not gift_card:
                        return {
                            "success": False,
                            "message": (
                                "Refund must use the original "
                                "payment method or your existing gift card."
                            ),
                        }

                # 9. Record the return action
                cur.execute(
                    """
                    INSERT INTO order_actions (
                        order_id,
                        action_type,
                        payment_method_id
                    )
                    VALUES (%s, 'return', %s)
                    RETURNING action_id
                    """,
                    (
                        order_id,
                        refund_payment_method_id,
                    ),
                )

                action_id = cur.fetchone()["action_id"]

                # 10. Record every selected item
                for order_item_id in order_item_ids:
                    cur.execute(
                        """
                        INSERT INTO order_action_items (
                            action_id,
                            order_id,
                            order_item_id,
                            replacement_item_id,
                            price_difference
                        )
                        VALUES (%s, %s, %s, NULL, 0)
                        """,
                        (
                            action_id,
                            order_id,
                            order_item_id,
                        ),
                    )

                # 11. Update order status
                cur.execute(
                    """
                    UPDATE orders
                    SET status = 'return requested'
                    WHERE order_id = %s
                    """,
                    (order_id,),
                )

                # 12. Consume confirmation in this transaction
                consume_action_confirmation(
                    cur=cur,
                    confirmation_id=confirmation_id,
                )

                return {
                    "success": True,
                    "message": "Return request recorded successfully.",
                    "order_id": order_id,
                    "returned_item_ids": order_item_ids,
                    "refund_payment_method_id": refund_payment_method_id,
                    "email_notice": (
                        "Email integration is not configured. "
                        "Return instructions have not been sent."
                    ),
                }


def exchange_items(
    order_id: str,
    authenticated_user_id: str,
    items: list[dict],
    payment_method_id: str,
    confirmation_id: str,
) -> dict:
    """
    Request an exchange of selected order items.

    Each original item must be exchanged for an available
    variant of the same product with a different option.

    Price differences are recorded, but no real payment
    or refund is processed.
    """

    # 1. Validate and normalise the input
    if not isinstance(items, list) or not items:
        return {
            "success": False,
            "message": "At least one item must be selected for exchange.",
        }

    if not isinstance(payment_method_id, str) or not payment_method_id.strip():
        return {
            "success": False,
            "message": "A payment method is required.",
        }

    canonical_items = []
    original_item_ids = set()

    for entry in items:
        if not isinstance(entry, dict):
            return {
                "success": False,
                "message": "Each exchange item must be an object.",
            }

        if set(entry.keys()) != {
            "order_item_id",
            "replacement_item_id",
        }:
            return {
                "success": False,
                "message": "Invalid exchange item details.",
            }

        order_item_id = entry["order_item_id"]
        replacement_item_id = entry["replacement_item_id"]

        if type(order_item_id) is not int or order_item_id <= 0:
            return {
                "success": False,
                "message": "Invalid original order item ID.",
            }

        if (
            not isinstance(replacement_item_id, str)
            or not replacement_item_id.strip()
        ):
            return {
                "success": False,
                "message": "Invalid replacement item ID.",
            }

        if order_item_id in original_item_ids:
            return {
                "success": False,
                "message": "Duplicate original order item IDs are not allowed.",
            }

        original_item_ids.add(order_item_id)

        canonical_items.append({
            "order_item_id": order_item_id,
            "replacement_item_id": replacement_item_id,
        })

    # Sort for consistent confirmation comparison.
    canonical_items.sort(key=lambda item: item["order_item_id"])

    confirmation_details = {
        "items": canonical_items,
        "payment_method_id": payment_method_id,
    }

    with get_writer_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:

                # 2. Lock the order and verify ownership
                cur.execute(
                    """
                    SELECT order_id, user_id, status
                    FROM orders
                    WHERE order_id = %s
                      AND user_id = %s
                    FOR UPDATE
                    """,
                    (order_id, authenticated_user_id),
                )

                order = cur.fetchone()

                if not order:
                    return {
                        "success": False,
                        "message": "Order not found for this customer.",
                    }

                # 3. Only delivered orders can be exchanged
                if order["status"] != "delivered":
                    return {
                        "success": False,
                        "message": "Only delivered orders can be exchanged.",
                    }

                # 4. Exchange can only be requested once per order
                cur.execute(
                    """
                    SELECT action_id
                    FROM order_actions
                    WHERE order_id = %s
                      AND action_type = 'exchange'
                    """,
                    (order_id,),
                )

                if cur.fetchone():
                    return {
                        "success": False,
                        "message": "An exchange has already been requested for this order.",
                    }

                # 5. Verify exact customer-approved details
                confirmation_check = validate_action_confirmation(
                    cur=cur,
                    confirmation_id=confirmation_id,
                    order_id=order_id,
                    user_id=authenticated_user_id,
                    action_type="exchange",
                    confirmation_details=confirmation_details,
                )

                if not confirmation_check["success"]:
                    return confirmation_check

                # 6. Retrieve all original order items
                requested_item_ids = [
                    item["order_item_id"]
                    for item in canonical_items
                ]

                cur.execute(
                    """
                    SELECT order_item_id, item_id, product_id, price
                    FROM order_items
                    WHERE order_id = %s
                      AND order_item_id = ANY(%s)
                    FOR UPDATE
                    """,
                    (order_id, requested_item_ids),
                )

                original_rows = cur.fetchall()

                original_items = {
                    row["order_item_id"]: row
                    for row in original_rows
                }

                if set(original_items.keys()) != set(requested_item_ids):
                    return {
                        "success": False,
                        "message": (
                            "One or more original items do not "
                            "belong to this order."
                        ),
                    }

                # 7. Retrieve all requested replacement variants
                replacement_ids = list({
                    item["replacement_item_id"]
                    for item in canonical_items
                })

                cur.execute(
                    """
                    SELECT item_id, product_id, price, available
                    FROM variants
                    WHERE item_id = ANY(%s)
                    """,
                    (replacement_ids,),
                )

                replacement_rows = cur.fetchall()

                replacement_variants = {
                    row["item_id"]: row
                    for row in replacement_rows
                }

                # 8. Validate every replacement and calculate differences
                exchange_results = []
                total_difference = 0

                for item in canonical_items:
                    original = original_items[item["order_item_id"]]
                    replacement = replacement_variants.get(
                        item["replacement_item_id"]
                    )

                    if not replacement:
                        return {
                            "success": False,
                            "message": (
                                "One or more replacement variants do not exist."
                            ),
                        }

                    if not replacement["available"]:
                        return {
                            "success": False,
                            "message": (
                                f"Replacement item "
                                f"{replacement['item_id']} is unavailable."
                            ),
                        }

                    if replacement["product_id"] != original["product_id"]:
                        return {
                            "success": False,
                            "message": (
                                "Replacement must belong to the same "
                                "product as the original item."
                            ),
                        }

                    if replacement["item_id"] == original["item_id"]:
                        return {
                            "success": False,
                            "message": (
                                "Replacement must have a different "
                                "product option from the original item."
                            ),
                        }

                    difference = replacement["price"] - original["price"]
                    total_difference += difference

                    exchange_results.append({
                        "order_item_id": original["order_item_id"],
                        "replacement_item_id": replacement["item_id"],
                        "price_difference": difference,
                    })

                # 9. Verify payment method belongs to this customer
                cur.execute(
                    """
                    SELECT payment_method_id, source
                    FROM payment_methods
                    WHERE payment_method_id = %s
                      AND user_id = %s
                    """,
                    (payment_method_id, authenticated_user_id),
                )

                payment_method = cur.fetchone()

                if not payment_method:
                    return {
                        "success": False,
                        "message": (
                            "Payment method does not belong to this customer."
                        ),
                    }

                # 10. Record the exchange action
                cur.execute(
                    """
                    INSERT INTO order_actions (
                        order_id,
                        action_type,
                        payment_method_id
                    )
                    VALUES (%s, 'exchange', %s)
                    RETURNING action_id
                    """,
                    (order_id, payment_method_id),
                )

                action_id = cur.fetchone()["action_id"]

                # 11. Record every original-to-replacement mapping
                for result in exchange_results:
                    cur.execute(
                        """
                        INSERT INTO order_action_items (
                            action_id,
                            order_id,
                            order_item_id,
                            replacement_item_id,
                            price_difference
                        )
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (
                            action_id,
                            order_id,
                            result["order_item_id"],
                            result["replacement_item_id"],
                            result["price_difference"],
                        ),
                    )

                # 12. Update order status
                cur.execute(
                    """
                    UPDATE orders
                    SET status = 'exchange requested'
                    WHERE order_id = %s
                    """,
                    (order_id,),
                )

                # 13. Consume confirmation in the same transaction
                consume_action_confirmation(
                    cur=cur,
                    confirmation_id=confirmation_id,
                )

                return {
                    "success": True,
                    "message": "Exchange request recorded successfully.",
                    "order_id": order_id,
                    "exchanged_items": [
                        {
                            "order_item_id": result["order_item_id"],
                            "replacement_item_id": result["replacement_item_id"],
                            "price_difference": str(result["price_difference"]),
                        }
                        for result in exchange_results
                    ],
                    "total_price_difference": str(total_difference),
                    "payment_method_id": payment_method_id,
                    "payment_notice": (
                        "Price difference calculated but not charged "
                        "or refunded. Payment processing is not configured."
                    ),
                    "email_notice": (
                        "Email integration is not configured. "
                        "Exchange instructions have not been sent."
                    ),
                }



def change_shipping_address(
    order_id: str,
    authenticated_user_id: str,
    new_address: dict,
    confirmation_id: str,
) -> dict:
    """
    Change the shipping address of a pending order.

    The exact new address must match the customer's
    approved confirmation. The old and new addresses
    are recorded for auditing.
    """

    from psycopg.types.json import Jsonb

    # 1. Validate and normalise the address
    if not isinstance(new_address, dict):
        return {
            "success": False,
            "message": "Address must be provided as an object.",
        }

    required_fields = {
        "address1", "city", "state", "country", "zip"
    }
    allowed_fields = required_fields | {"address2"}

    if not required_fields.issubset(new_address.keys()):
        return {
            "success": False,
            "message": "Required address fields are missing.",
        }

    if not set(new_address.keys()).issubset(allowed_fields):
        return {
            "success": False,
            "message": "Unexpected address fields provided.",
        }

    canonical_address = {}

    for field in required_fields:
        value = new_address[field]

        if not isinstance(value, str) or not value.strip():
            return {
                "success": False,
                "message": f"Invalid or empty address field: {field}.",
            }

        canonical_address[field] = value.strip()

    address2 = new_address.get("address2")

    if address2 is not None and not isinstance(address2, str):
        return {
            "success": False,
            "message": "Invalid address2 field.",
        }

    canonical_address["address2"] = (
        address2.strip() if address2 else None
    )

    # Keep the address field order consistent.
    canonical_address = {
        "address1": canonical_address["address1"],
        "address2": canonical_address["address2"],
        "city": canonical_address["city"],
        "state": canonical_address["state"],
        "country": canonical_address["country"],
        "zip": canonical_address["zip"],
    }

    confirmation_details = {
        "new_address": canonical_address
    }

    with get_writer_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:

                # 2. Lock the order and verify ownership
                cur.execute(
                    """
                    SELECT
                        order_id,
                        user_id,
                        status,
                        address1,
                        address2,
                        city,
                        state,
                        country,
                        zip
                    FROM orders
                    WHERE order_id = %s
                      AND user_id = %s
                    FOR UPDATE
                    """,
                    (order_id, authenticated_user_id),
                )

                order = cur.fetchone()

                if not order:
                    return {
                        "success": False,
                        "message": "Order not found for this customer.",
                    }

                # 3. Only pending orders can be modified
                if order["status"] != "pending":
                    return {
                        "success": False,
                        "message": "Only pending orders can be modified.",
                    }

                # 4. Modification is allowed only once per order
                cur.execute(
                    """
                    SELECT action_id
                    FROM order_actions
                    WHERE order_id = %s
                      AND action_type = 'address_change'
                    """,
                    (order_id,),
                )

                if cur.fetchone():
                    return {
                        "success": False,
                        "message": (
                            "The shipping address has already "
                            "been changed for this order."
                        ),
                    }

                # 5. Capture the current address
                old_address = {
                    "address1": order["address1"],
                    "address2": order["address2"],
                    "city": order["city"],
                    "state": order["state"],
                    "country": order["country"],
                    "zip": order["zip"],
                }

                if old_address == canonical_address:
                    return {
                        "success": False,
                        "message": (
                            "The new address is identical "
                            "to the current shipping address."
                        ),
                    }

                # 6. Verify the exact customer-approved address
                confirmation_check = validate_action_confirmation(
                    cur=cur,
                    confirmation_id=confirmation_id,
                    order_id=order_id,
                    user_id=authenticated_user_id,
                    action_type="address_change",
                    confirmation_details=confirmation_details,
                )

                if not confirmation_check["success"]:
                    return confirmation_check

                # 7. Update the shipping address
                cur.execute(
                    """
                    UPDATE orders
                    SET address1 = %s,
                        address2 = %s,
                        city = %s,
                        state = %s,
                        country = %s,
                        zip = %s
                    WHERE order_id = %s
                    """,
                    (
                        canonical_address["address1"],
                        canonical_address["address2"],
                        canonical_address["city"],
                        canonical_address["state"],
                        canonical_address["country"],
                        canonical_address["zip"],
                        order_id,
                    ),
                )

                # 8. Record old and new addresses for auditing
                cur.execute(
                    """
                    INSERT INTO order_actions (
                        order_id,
                        action_type,
                        old_address,
                        new_address
                    )
                    VALUES (%s, 'address_change', %s, %s)
                    RETURNING action_id
                    """,
                    (
                        order_id,
                        Jsonb(old_address),
                        Jsonb(canonical_address),
                    ),
                )

                action_id = cur.fetchone()["action_id"]

                # 9. Consume confirmation in the same transaction
                consume_action_confirmation(
                    cur=cur,
                    confirmation_id=confirmation_id,
                )

                return {
                    "success": True,
                    "message": "Shipping address updated successfully.",
                    "order_id": order_id,
                    "action_id": action_id,
                    "old_address": old_address,
                    "new_address": canonical_address,
                }

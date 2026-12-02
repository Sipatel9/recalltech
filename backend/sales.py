
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from db import get_connection


router = APIRouter()


class SaleItem(BaseModel):
    device_id: int
    sale_price: Decimal = Field(ge=0, decimal_places=2)


class SaleCreate(BaseModel):
    customer_name: str = Field(min_length=1)
    customer_type: Literal["shopkeeper", "individual"]
    shop_name: str | None = None
    billing_address: str | None = None
    sale_channel: Literal[
        "facebook", "shopkeeper", "direct", "other"
    ]
    items: list[SaleItem] = Field(min_length=1)


    
    record_type: Literal["test", "real"] = "test"




@router.post("/sales", status_code=201)
def record_sale(sale: SaleCreate):

    device_ids = [item.device_id for item in sale.items]

    if len(device_ids) != len(set(device_ids)):
        raise HTTPException(
            status_code=400,
            detail="The same device cannot appear twice."
        )

    total = sum(
        (item.sale_price for item in sale.items),
        Decimal("0.00")
    )

    with get_connection() as conn:
        with conn.cursor() as cur:

            # Lock devices while checking their availability.
            for device_id in sorted(device_ids):
                cur.execute(
                    """

                    SELECT status, record_type
                    FROM devices
                    WHERE device_id = %s
                    FOR UPDATE

                    """,
                    (device_id,)
                )

                device = cur.fetchone()

                if device is None:
                    raise HTTPException(
                        status_code=404,
                        detail=f"Device #{device_id} not found."
                    )

                if device[0] != "in_stock":
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Device #{device_id} is not in stock. "
                            "It cannot be sold again."
                        )
                    )

                
                if device[1] != sale.record_type:
                    raise HTTPException(
                        status_code=403,
                        detail=(
                            f"Device #{device_id} does not belong "
                            "to the selected business mode."
                        )
                    )



            
            # Save the buyer.
            cur.execute(
                """
                INSERT INTO customers (
                    customer_name,
                    customer_type,
                    shop_name,
                    billing_address
                )
                VALUES (%s, %s, %s, %s)
                RETURNING customer_id
                """,
                (
                    sale.customer_name.strip(),
                    sale.customer_type,
                    sale.shop_name,
                    sale.billing_address.strip()
                    if sale.billing_address else None
                )
            )

            customer_id = cur.fetchone()[0]



            # Create one sale for all selected devices.
            cur.execute(
                """
                INSERT INTO sales (
                    customer_id,
                    sale_channel,
                    sale_status,
                    total_amount,
                    sold_at,
                    record_type
                )
                VALUES (
                    %s, %s, 'completed', %s, NOW(), %s
                )
                RETURNING sale_id
                """,
                (
                    customer_id,
                    sale.sale_channel,
                    total,
                    sale.record_type
                )
            )

            sale_id = cur.fetchone()[0]

            for item in sale.items:

                # Record device and its selling price.
                cur.execute(
                    """
                    INSERT INTO sale_items (
                        sale_id,
                        device_id,
                        sale_price
                    )
                    VALUES (%s, %s, %s)
                    """,
                    (
                        sale_id,
                        item.device_id,
                        item.sale_price
                    )
                )

                # Remove device from available stock.
                cur.execute(
                    """
                    UPDATE devices
                    SET status = 'sold',
                        updated_at = NOW()
                    WHERE device_id = %s
                    """,
                    (item.device_id,)
                )

                # Record the device's history.
                cur.execute(
                    """
                    INSERT INTO device_events (
                        device_id,
                        event_type,
                        description,
                        old_status,
                        new_status,
                        sale_id
                    )
                    VALUES (
                        %s, 'sold', %s,
                        'in_stock', 'sold', %s
                    )
                    """,
                    (
                        item.device_id,
                        "Device sold",
                        sale_id
                    )
                )

        # Commit all changes together.
        conn.commit()


    return {
        "message": "Sale recorded successfully",
        "sale_id": sale_id,
        "customer_id": customer_id,
        "total_amount": str(total),
        "devices_sold": len(sale.items),
        "record_type": sale.record_type   }

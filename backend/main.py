
from fastapi import FastAPI
from psycopg.rows import dict_row
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, Field
from psycopg.errors import UniqueViolation, ForeignKeyViolation
from sales import router as sales_router
from fastapi import FastAPI, HTTPException
import psycopg
from db import get_connection
from assistant_api import router as assistant_router
from siri_api import router as siri_router
from catalog_api import router as catalog_router
from deal_check_api import router as deal_check_router
import re
from device_photos import router as device_photos_router
from financial_reports import router as financial_reports_router
from invoice_api import router as invoice_router
from auth_api import router as auth_router, limiter
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from invoice_history_api import router as invoice_history_router
from records_api import router as records_router
from advisor_api import router as advisor_router
from fastapi import Request
from fastapi.responses import JSONResponse
from auth_api import COOKIE_NAME
from auth_security import verify_session
from pathlib import Path
from dotenv import dotenv_values
import hmac
from session_store import is_session_active
from user_accounts import is_active_user




app = FastAPI(
    title="RecallTech API",
    description="Electronics Inventory and Device Tracking System",
    version="1.0.0"
)

app.state.limiter = limiter

app.add_exception_handler(
    RateLimitExceeded,
    _rate_limit_exceeded_handler
)

app.include_router(sales_router)
app.include_router(records_router)
app.include_router(advisor_router)
app.include_router(invoice_history_router)
app.include_router(assistant_router)
app.include_router(siri_router)
app.include_router(catalog_router)
app.include_router(deal_check_router)
app.include_router(device_photos_router)
app.include_router(financial_reports_router)
app.include_router(invoice_router)
app.include_router(auth_router)





@app.get("/")
def home():
    return {
        "message": "Welcome to RecallTech",
        "status": "running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "RecallTech Backend"
    }


@app.get("/db-health")
def database_health():
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_database()")
                database_name = cursor.fetchone()[0]

        return {
            "status": "connected",
            "database": database_name
        }

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Database connection unavailable"
        )

@app.get("/")
def home():
    return {
        "message": "Welcome to RecallTech",
        "status": "running"
    }

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "RecallTech Backend"
    }


@app.get("/devices")
def get_devices(
    record_type: Literal["real", "test"] = "test"
):
    try:
        with get_connection() as connection:
            with connection.cursor(row_factory=dict_row) as cursor:
                cursor.execute("""
                    SELECT
                        d.device_id,
                        d.category,
                        d.brand,
                        d.model,
                        d.colour,
                        d.storage_capacity,
                        d.device_condition,
                        d.status,
                        d.imei,
                        d.serial_number,
                        d.purchase_price,
                        d.asking_price,
                        d.created_at,
                        s.storage_name
                    FROM devices d
                    LEFT JOIN storage_locations s
                        ON d.storage_id = s.storage_id
                    WHERE d.record_type = %s
                    ORDER BY d.device_id
                """, (record_type,))

                devices = cursor.fetchall()

        return {
            "total_devices": len(devices),
            "devices": devices
        }

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve inventory"
        )


class DeviceCreate(BaseModel):

    category: str = Field(min_length=1, max_length=60)

    brand: str = Field(min_length=1, max_length=100)
    model: str = Field(min_length=1, max_length=150)
    colour: str | None = None
    storage_capacity: str | None = None
    imei: str | None = Field(default=None, max_length=15)
    serial_number: str | None = None
    device_condition: Literal[
        "new", "like_new", "good", "fair", "poor"
    ]
    purchase_price: Decimal | None = Field(default=None, ge=0)
    asking_price: Decimal | None = Field(default=None, ge=0)
    storage_id: int | None = None
    notes: str | None = None
    record_type: Literal["test", "real"] = "test"


@app.post("/devices", status_code=201)
def add_device(device: DeviceCreate):
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:

                # Check that the product category exists
                cursor.execute(
                    """
                    SELECT 1
                    FROM product_categories
                    WHERE category_key = %s
                      AND is_active = TRUE
                    """,
                    (device.category,)
                )

                if cursor.fetchone() is None:
                    raise HTTPException(
                        status_code=400,
                        detail="Invalid or inactive product category"
                    )

                cursor.execute(
                    """

               INSERT INTO devices (
               category, brand, model, colour,
                storage_capacity, imei, serial_number,
                device_condition, purchase_price,
                 asking_price, storage_id, notes,
                  record_type
                 )
                  VALUES (
                        %s, %s, %s, %s,
                         %s, %s, %s,
                         %s, %s, %s,
                          %s, %s,
                         %s
                            )
                   RETURNING device_id
                   """,
                    (
                        device.category,
                        device.brand,
                        device.model,
                        device.colour,
                        device.storage_capacity,
                        device.imei,
                        device.serial_number,
                        device.device_condition,
                        device.purchase_price,
                        device.asking_price,
                            device.storage_id,
                            device.notes,
                            device.record_type
                    )
                )

                device_id = cursor.fetchone()[0]

                # Automatically record device registration
                cursor.execute(
                    """
                    INSERT INTO device_events (
                        device_id,
                        event_type,
                        description,
                        new_status
                    )
                    VALUES (%s, %s, %s, %s)
                    """,
                    (
                        device_id,
                        "registered",
                        "Device added to inventory",
                        "in_stock"
                    )
                )


        return {
            "message": "Device added successfully",
            "device_id": device_id
        }

    except UniqueViolation:
        raise HTTPException(
            status_code=409,
            detail="IMEI or serial number already exists"
        )

    except ForeignKeyViolation:
        raise HTTPException(
            status_code=400,
            detail="Invalid storage location"
        )

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Database operation failed"
        )

@app.get("/devices/search")
def search_devices(q: str, record_type: Literal["test", "real"] = "test"):
    if not q.strip():
        raise HTTPException(status_code=400, detail="Please enter a search term")
    try:
        with get_connection() as connection:
            with connection.cursor(row_factory=dict_row) as cursor:
                cursor.execute("""
                    SELECT d.device_id, d.category, d.brand, d.model,
                           d.colour, d.storage_capacity, d.status,
                           d.imei, d.serial_number,
                           s.storage_name
                    FROM devices d
                    LEFT JOIN storage_locations s ON d.storage_id = s.storage_id
                    WHERE d.record_type = %s
                      AND (d.brand ILIKE %s OR d.model ILIKE %s
                           OR d.colour ILIKE %s OR s.storage_name ILIKE %s
                           OR CONCAT_WS(' ', d.brand, d.model) ILIKE %s
                           OR REPLACE(COALESCE(d.imei, ''), ' ', '') ILIKE %s
                           OR REPLACE(UPPER(COALESCE(d.serial_number, '')), ' ', '') ILIKE %s)
                    ORDER BY d.device_id
                    LIMIT 50
                """, (record_type, *([f"%{q.strip()}%"] * 5),
                      f"%{q.replace(' ', '')}%", f"%{q.replace(' ', '').upper()}%"))
                results = cursor.fetchall()
        return {"search_query": q, "total_results": len(results), "devices": results}
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Unable to search inventory")


@app.get("/devices/{device_id}")
def get_device_details(device_id: int, record_type: Literal["test", "real"] = "test"):
    try:
        with get_connection() as connection:
            with connection.cursor(row_factory=dict_row) as cursor:
                cursor.execute("""
                    SELECT d.device_id, d.category, d.brand, d.model,
                           d.colour, d.storage_capacity, d.device_condition,
                           d.purchase_price, d.asking_price, d.status,
                           d.imei, d.serial_number, d.notes, d.storage_id,
                           d.created_at, s.storage_name
                    FROM devices d
                    LEFT JOIN storage_locations s ON d.storage_id = s.storage_id
                    WHERE d.device_id = %s AND d.record_type = %s
                """, (device_id, record_type))
                device = cursor.fetchone()
                if device is None:
                    raise HTTPException(status_code=404, detail="Device not found")
                cursor.execute("""
                    SELECT sa.sale_id, sa.sale_channel, sa.sale_status,
                           sa.sold_at, si.sale_price, c.customer_name, c.shop_name,
                           sa.notes AS sale_notes
                    FROM sale_items si
                    JOIN sales sa ON si.sale_id = sa.sale_id
                    LEFT JOIN customers c ON sa.customer_id = c.customer_id
                    WHERE si.device_id = %s AND sa.record_type = %s
                    ORDER BY sa.created_at DESC
                """, (device_id, record_type))
                sales_history = cursor.fetchall()
        return {"device": device, "sales_history": sales_history}
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Unable to retrieve device details")


class DeviceMoveRequest(BaseModel):
    storage_id: int = Field(gt=0)

class DeviceMoveRequest(BaseModel):
    storage_id: int = Field(gt=0)
    record_type: Literal["test", "real"] = "test"


@app.patch("/devices/{device_id}/move")
def move_device(device_id: int, request: DeviceMoveRequest):
    with get_connection() as conn:
        with conn.cursor() as cur:

            # Find and lock the device during the move
            cur.execute(
                """

SELECT d.storage_id, d.status,
       d.record_type, sl.storage_name

                FROM devices d
                LEFT JOIN storage_locations sl
                    ON d.storage_id = sl.storage_id
                WHERE d.device_id = %s
                FOR UPDATE OF d
                """,
                (device_id,)
            )


            device = cur.fetchone()

            if not device:
                raise HTTPException(
                    status_code=404,
                    detail="Device not found"
                )


            old_storage_id, status, record_type, old_location = device

            if record_type != request.record_type:
                raise HTTPException(
                    status_code=403,
                    detail="Device does not belong to the selected business mode."
                )

            if status != "in_stock":
                raise HTTPException(
                    status_code=400,
                    detail="Only in-stock devices can be moved"
                )


            # Check the destination exists and is active
            cur.execute(
                """
                SELECT storage_name
                FROM storage_locations
                WHERE storage_id = %s
                  AND is_active = TRUE
                """,
                (request.storage_id,)
            )

            destination = cur.fetchone()

            if not destination:
                raise HTTPException(
                    status_code=404,
                    detail="Active storage location not found"
                )

            new_location = destination[0]

            if old_storage_id == request.storage_id:
                return {
                    "message": "Device is already at this location",
                    "device_id": device_id,
                    "location": new_location
                }

            # Update the device's current location
            cur.execute(
                """
                UPDATE devices
                SET storage_id = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE device_id = %s
                """,
                (request.storage_id, device_id)
            )

            # Preserve its movement history
            cur.execute(
                """
                INSERT INTO device_events
                (
                    device_id,
                    event_type,
                    description,
                    old_status,
                    new_status
                )
                VALUES (%s, 'moved', %s, %s, %s)
                """,
                (
                    device_id,
                    f"Moved from {old_location or 'Unassigned'} "
                    f"to {new_location}",
                    status,
                    status
                )
            )

    return {
        "message": "Device location updated successfully",
        "device_id": device_id,
        "previous_location": old_location,
        "new_location": new_location
    }

@app.get("/storage-locations")
def get_storage_locations():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT storage_id, storage_name
                FROM storage_locations
                WHERE is_active = TRUE
                ORDER BY storage_name
            """)

            locations = [
                {
                    "storage_id": row[0],
                    "storage_name": row[1]
                }
                for row in cur.fetchall()
            ]

    return {"locations": locations}

@app.get("/devices/{device_id}/movements")
def get_device_movements(device_id: int, record_type: Literal["test", "real"] = "test"):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT e.event_id, e.description, e.event_time
                FROM device_events e
                JOIN devices d ON d.device_id = e.device_id
                WHERE e.device_id = %s AND d.record_type = %s
                  AND e.event_type = 'moved'
                ORDER BY e.event_time DESC
            """, (device_id, record_type))
            movements = [
                {"event_id": row[0], "description": row[1],
                 "event_time": row[2].isoformat()}
                for row in cur.fetchall()
            ]
    return {"device_id": device_id, "movements": movements}


@app.get("/product-categories")
def get_product_categories():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT category_id, category_key, category_name
                FROM product_categories
                WHERE is_active = TRUE
                ORDER BY category_name
            """)

            categories = [
                {
                    "category_id": row[0],
                    "category_key": row[1],
                    "category_name": row[2]
                }
                for row in cur.fetchall()
            ]

    return {"categories": categories}

class CategoryCreate(BaseModel):
    category_name: str = Field(min_length=2, max_length=100)


@app.post("/product-categories", status_code=201)
def create_product_category(category: CategoryCreate):
    name = " ".join(category.category_name.split())

    if len(name) < 2:
        raise HTTPException(
            status_code=400,
            detail="Category name is too short"
        )

    # Create a database-friendly key
    key = re.sub(
        r"[^a-z0-9]+", "_", name.lower()
    ).strip("_")

    if not key or len(key) > 60:
        raise HTTPException(
            status_code=400,
            detail="Use a category name with English letters or numbers, up to 60 characters in its key"
        )

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO product_categories
                        (category_key, category_name)
                    VALUES (%s, %s)
                    ON CONFLICT DO NOTHING
                    RETURNING category_id
                    """,
                    (key, name)
                )

                result = cur.fetchone()

                if result is None:
                    raise HTTPException(
                        status_code=409,
                        detail="Category already exists"
                    )

                category_id = result[0]

        return {
            "message": "Category created successfully",
            "category_id": category_id,
            "category_key": key,
            "category_name": name
        }

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Unable to save product category"
        )

@app.middleware("http")
async def protect_recalltech_api(request: Request, call_next):

    path = request.url.path.rstrip("/") or "/"

    # Public routes required for login and health checks.
    public_paths = {
        "/",
        "/health",
        "/auth/login",
        "/auth/signup",
        "/auth/2fa",
        "/auth/me",
        "/auth/logout",
        "/docs",
        "/redoc",
        "/openapi.json",
    }

    if path in public_paths:
        return await call_next(request)

    # Siri / Apple Shortcuts cannot use the browser login cookie.
    # /siri/voice checks its own secret key (RECALLTECH_SIRI_KEY) instead.
    if path == "/siri/voice":
        return await call_next(request)

    # Any approved, active account may use RecallTech (owner or staff).
    settings = dotenv_values(
        Path(__file__).with_name(".env")
    )
    secret = settings.get("RECALLTECH_AUTH_SECRET")

    if not secret:
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Authentication is not configured."
            }
        )

    # Verify the signed login session (only issued after two-step login).
    token = request.cookies.get(COOKIE_NAME)

    authenticated_user = (
        verify_session(token, secret)
        if token else None
    )

    if not authenticated_user:
        return JSONResponse(
            status_code=401,
            content={
                "detail": "Please sign in to RecallTech."
            },
            headers={"Cache-Control": "no-store"}
        )

    # Check the session against PostgreSQL, and that the account is still
    # active (a disabled account is locked out straight away).
    if not is_session_active(token, authenticated_user) or not is_active_user(authenticated_user):
        return JSONResponse(
            status_code=401,
            content={
                "detail": "Session expired or revoked. Please sign in."
            },
            headers={"Cache-Control": "no-store"}
        )

    return await call_next(request)


@app.middleware("http")
async def check_request_origin(request: Request, call_next):
    protected_methods = {"POST", "PUT", "PATCH", "DELETE"}

    if request.method in protected_methods and not (
        # Shortcuts sends no Origin header; the route needs the Siri key.
        request.url.path.rstrip("/") == "/siri/voice"
        and request.headers.get("origin") is None
    ):

        settings = dotenv_values(
            Path(__file__).with_name(".env")
        )

        environment = (
            settings.get("RECALLTECH_ENV") or "production"
        ).strip().lower()

        configured_origins = (
            settings.get("RECALLTECH_ALLOWED_ORIGINS") or ""
        )

        allowed_origins = {
            origin.strip().rstrip("/")
            for origin in configured_origins.split(",")
            if origin.strip()
        }

        if environment == "development":
            allowed_origins.update({
                "http://localhost:5173",
                "http://127.0.0.1:5173",
                "http://localhost:8000",
                "http://127.0.0.1:8000",
            })


        origin = request.headers.get("origin")


        if origin not in allowed_origins:
            return JSONResponse(
                status_code=403,
                content={
                    "detail": "Request origin is not allowed."
                }
            )

    return await call_next(request)

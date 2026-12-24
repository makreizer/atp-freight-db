from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Cargo,
    Driver,
    Route,
    Tariff,
    TransportRequest,
    Trip,
    User,
    Vehicle,
    Waybill,
)
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.logistics import (
    TripCreate,
    TripOut,
    TripUpdate,
    WaybillCreate,
    WaybillOut,
    WaybillUpdate,
)
from app.security import require_roles

router = APIRouter(prefix="/api", tags=["Логистика: рейсы и путевые листы"])

READ_ROLES = ("admin", "dispatcher", "mechanic")
WRITE_ROLES = ("admin", "dispatcher")


def commit_or_conflict(db: Session, conflict_detail: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=conflict_detail,
        ) from exc


def get_order_expr(column, sort_order: Literal["asc", "desc"]):
    return asc(column) if sort_order == "asc" else desc(column)


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def calculate_trip_cost(db: Session, request_id: int, route: Route, tariff: Tariff) -> Decimal:
    total_weight = db.scalar(
        select(func.coalesce(func.sum(Cargo.weight_kg), 0)).where(Cargo.request_id == request_id)
    )
    weight_dec = Decimal(str(total_weight or 0))
    cost = route.total_distance_km * tariff.price_per_km + weight_dec * tariff.price_per_kg
    return cost.quantize(Decimal("0.01"))


def sync_vehicle_mileage(db: Session, trip_id: int, odometer_start: int, odometer_end: Optional[int]) -> None:
    trip = db.get(Trip, trip_id)
    if not trip:
        return
    vehicle = db.get(Vehicle, trip.vehicle_id)
    if not vehicle:
        return
    latest_odometer = odometer_end if odometer_end is not None else odometer_start
    if latest_odometer > vehicle.mileage:
        vehicle.mileage = latest_odometer


# ============================================================================
# 1. Рейсы (trips)
# ============================================================================


@router.get("/trips", response_model=PaginatedResponse[TripOut])
def list_trips(
    request_id: Optional[int] = Query(default=None, gt=0),
    vehicle_id: Optional[int] = Query(default=None, gt=0),
    driver_id: Optional[int] = Query(default=None, gt=0),
    route_id: Optional[int] = Query(default=None, gt=0),
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    sort_by: Literal["id", "departure_time", "arrival_time", "total_cost"] = "departure_time",
    sort_order: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[TripOut]:
    stmt = select(Trip)
    if request_id is not None:
        stmt = stmt.where(Trip.request_id == request_id)
    if vehicle_id is not None:
        stmt = stmt.where(Trip.vehicle_id == vehicle_id)
    if driver_id is not None:
        stmt = stmt.where(Trip.driver_id == driver_id)
    if route_id is not None:
        stmt = stmt.where(Trip.route_id == route_id)
    if date_from is not None:
        stmt = stmt.where(func.date(Trip.departure_time) >= date_from)
    if date_to is not None:
        stmt = stmt.where(func.date(Trip.departure_time) <= date_to)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "id": Trip.id,
        "departure_time": Trip.departure_time,
        "arrival_time": Trip.arrival_time,
        "total_cost": Trip.total_cost,
    }
    rows = db.scalars(
        stmt.order_by(get_order_expr(sort_map[sort_by], sort_order))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [TripOut.model_validate(row) for row in rows]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/trips/{trip_id}", response_model=TripOut)
def get_trip(
    trip_id: int,
    _: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
) -> Trip:
    trip = db.get(Trip, trip_id)
    if not trip:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Рейс не найден")
    return trip


@router.post("/trips", response_model=TripOut, status_code=status.HTTP_201_CREATED)
def create_trip(
    data: TripCreate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> Trip:
    req = db.get(TransportRequest, data.request_id)
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Заявка не найдена")
    if req.status == "cancelled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Нельзя назначить рейс на отменённую заявку",
        )
    if not db.get(Vehicle, data.vehicle_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Автомобиль не найден")
    if not db.get(Driver, data.driver_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Водитель не найден")

    route = db.get(Route, data.route_id)
    if not route:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Маршрут не найден")
    tariff = db.get(Tariff, data.tariff_id)
    if not tariff:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Тариф не найден")

    computed_cost = (
        data.total_cost
        if data.total_cost is not None
        else calculate_trip_cost(db, data.request_id, route, tariff)
    )
    trip = Trip(
        request_id=data.request_id,
        vehicle_id=data.vehicle_id,
        driver_id=data.driver_id,
        route_id=data.route_id,
        tariff_id=data.tariff_id,
        departure_time=ensure_utc(data.departure_time),
        arrival_time=ensure_utc(data.arrival_time) if data.arrival_time else None,
        total_cost=computed_cost,
    )
    db.add(trip)

    if req.status in ("new", "confirmed"):
        req.status = "in_progress"

    commit_or_conflict(db, "Ошибка создания рейса")
    db.refresh(trip)
    return trip


@router.patch("/trips/{trip_id}", response_model=TripOut)
def update_trip(
    trip_id: int,
    data: TripUpdate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> Trip:
    trip = db.get(Trip, trip_id)
    if not trip:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Рейс не найден")

    updates = data.model_dump(exclude_unset=True)
    if "vehicle_id" in updates and updates["vehicle_id"] is not None:
        if not db.get(Vehicle, updates["vehicle_id"]):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Автомобиль не найден")
    if "driver_id" in updates and updates["driver_id"] is not None:
        if not db.get(Driver, updates["driver_id"]):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Водитель не найден")
    if "route_id" in updates and updates["route_id"] is not None:
        if not db.get(Route, updates["route_id"]):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Маршрут не найден")
    if "tariff_id" in updates and updates["tariff_id"] is not None:
        if not db.get(Tariff, updates["tariff_id"]):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Тариф не найден")

    new_departure = (
        ensure_utc(updates["departure_time"])
        if updates.get("departure_time") is not None
        else ensure_utc(trip.departure_time)
    )
    if "arrival_time" in updates:
        new_arrival = ensure_utc(updates["arrival_time"]) if updates["arrival_time"] else None
    else:
        new_arrival = ensure_utc(trip.arrival_time) if trip.arrival_time else None

    if new_arrival is not None and new_arrival < new_departure:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Время прибытия не может быть раньше времени отправления",
        )

    for field, value in updates.items():
        if field == "departure_time" and value is not None:
            setattr(trip, field, new_departure)
        elif field == "arrival_time":
            setattr(trip, field, new_arrival)
        elif value is not None:
            setattr(trip, field, value)

    commit_or_conflict(db, "Ошибка обновления данных рейса")
    db.refresh(trip)
    return trip


@router.delete("/trips/{trip_id}", response_model=MessageResponse)
def delete_trip(
    trip_id: int,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    trip = db.get(Trip, trip_id)
    if not trip:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Рейс не найден")

    db.delete(trip)
    commit_or_conflict(db, "Нельзя удалить рейс из-за связанных записей")
    return MessageResponse(detail="Рейс удалён")


# ============================================================================
# 2. Путевые листы (waybills)
# ============================================================================


@router.get("/waybills", response_model=PaginatedResponse[WaybillOut])
def list_waybills(
    trip_id: Optional[int] = Query(default=None, gt=0),
    q: Optional[str] = Query(default=None, description="Поиск по номеру путевого листа"),
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    sort_by: Literal["id", "issue_date", "waybill_number"] = "issue_date",
    sort_order: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[WaybillOut]:
    stmt = select(Waybill)
    if trip_id is not None:
        stmt = stmt.where(Waybill.trip_id == trip_id)
    if q:
        stmt = stmt.where(Waybill.waybill_number.ilike(f"%{q.strip()}%"))
    if date_from is not None:
        stmt = stmt.where(Waybill.issue_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(Waybill.issue_date <= date_to)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "id": Waybill.id,
        "issue_date": Waybill.issue_date,
        "waybill_number": Waybill.waybill_number,
    }
    rows = db.scalars(
        stmt.order_by(get_order_expr(sort_map[sort_by], sort_order))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [WaybillOut.model_validate(row) for row in rows]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/waybills/{waybill_id}", response_model=WaybillOut)
def get_waybill(
    waybill_id: int,
    _: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
) -> Waybill:
    waybill = db.get(Waybill, waybill_id)
    if not waybill:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Путевой лист не найден",
        )
    return waybill


@router.post("/waybills", response_model=WaybillOut, status_code=status.HTTP_201_CREATED)
def create_waybill(
    data: WaybillCreate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> Waybill:
    if not db.get(Trip, data.trip_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Рейс не найден")

    waybill = Waybill(
        trip_id=data.trip_id,
        waybill_number=data.waybill_number.strip(),
        issue_date=data.issue_date or date.today(),
        odometer_start=data.odometer_start,
        odometer_end=data.odometer_end,
        fuel_start_liters=data.fuel_start_liters,
        fuel_end_liters=data.fuel_end_liters,
    )
    db.add(waybill)
    sync_vehicle_mileage(db, data.trip_id, data.odometer_start, data.odometer_end)

    commit_or_conflict(
        db,
        "Путевой лист с таким номером или для этого рейса уже существует",
    )
    db.refresh(waybill)
    return waybill


@router.patch("/waybills/{waybill_id}", response_model=WaybillOut)
def update_waybill(
    waybill_id: int,
    data: WaybillUpdate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> Waybill:
    waybill = db.get(Waybill, waybill_id)
    if not waybill:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Путевой лист не найден",
        )

    updates = data.model_dump(exclude_unset=True)
    new_start = updates.get("odometer_start", waybill.odometer_start)
    new_end = updates["odometer_end"] if "odometer_end" in updates else waybill.odometer_end
    if new_start is not None and new_end is not None and new_end < new_start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Конечный пробег не может быть меньше начального",
        )

    for field, value in updates.items():
        if field == "waybill_number" and isinstance(value, str):
            setattr(waybill, field, value.strip())
        else:
            setattr(waybill, field, value)

    sync_vehicle_mileage(db, waybill.trip_id, waybill.odometer_start, waybill.odometer_end)
    commit_or_conflict(db, "Путевой лист с таким номером уже существует")
    db.refresh(waybill)
    return waybill


@router.delete("/waybills/{waybill_id}", response_model=MessageResponse)
def delete_waybill(
    waybill_id: int,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    waybill = db.get(Waybill, waybill_id)
    if not waybill:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Путевой лист не найден",
        )

    db.delete(waybill)
    db.commit()
    return MessageResponse(detail="Путевой лист удалён")

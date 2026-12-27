from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.cache import cache_invalidate_prefix
from app.database import get_db
from app.models import (
    Cargo,
    Driver,
    DriverCategory,
    Fueling,
    Maintenance,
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

LIGHT_WEIGHT_LIMIT = Decimal("4500.00")
TANK_CAPACITY_BY_MODEL: dict[str, float] = {
    "ГАЗон Next": 105.0,
    "МАЗ-5440": 550.0,
    "КАМАЗ-54901": 650.0,
    "MAN TGX": 680.0,
    "Volvo FH": 720.0,
    "Scania R450": 700.0,
}


class DispatchVehicleOption(BaseModel):
    id: int
    plate_number: str
    model_name: str
    capacity_kg: int
    mileage: int
    base_fuel_consumption: Decimal
    last_fuel_liters: Decimal
    maintenance_status: str
    available: bool
    unavailable_reason: Optional[str] = None


class DispatchDriverOption(BaseModel):
    id: int
    full_name: str
    experience_years: int
    categories: list[str]
    available: bool
    unavailable_reason: Optional[str] = None


class DispatchRouteOption(BaseModel):
    id: int
    name: str
    total_distance_km: Decimal


class DispatchTariffOption(BaseModel):
    id: int
    name: str
    price_per_km: Decimal
    price_per_kg: Decimal


class DispatchOptionsOut(BaseModel):
    request_id: int
    client_name: str
    request_status: str
    total_weight_kg: Decimal
    required_category: str
    next_waybill_number: str
    recommended_tariff_id: Optional[int] = None
    vehicles: list[DispatchVehicleOption]
    drivers: list[DispatchDriverOption]
    routes: list[DispatchRouteOption]
    tariffs: list[DispatchTariffOption]


class DispatchCreateIn(BaseModel):
    request_id: int = Field(gt=0)
    vehicle_id: int = Field(gt=0)
    driver_id: int = Field(gt=0)
    route_id: int = Field(gt=0)
    tariff_id: int = Field(gt=0)
    departure_time: Optional[datetime] = None
    fuel_start_liters: Optional[Decimal] = Field(default=None, ge=0)


class DispatchResultOut(BaseModel):
    trip: TripOut
    waybill: WaybillOut
    request_status: str


class TripClosePreviewOut(BaseModel):
    trip_id: int
    request_id: int
    vehicle_id: int
    plate_number: str
    model_name: str
    route_name: str
    route_distance_km: Decimal
    waybill_number: Optional[str] = None
    odometer_start: int
    suggested_odometer_end: int
    fuel_start_liters: Decimal
    refueled_liters: Decimal
    base_fuel_consumption: Decimal
    estimated_burned_liters: Decimal
    suggested_fuel_end_liters: Decimal


class TripCompleteIn(BaseModel):
    odometer_end: int = Field(ge=0)
    fuel_end_liters: Decimal = Field(ge=0)
    arrival_time: Optional[datetime] = None


class TripCompleteOut(BaseModel):
    trip: TripOut
    waybill: WaybillOut
    vehicle_mileage: int
    request_status: str
    distance_km: int
    burned_liters: Decimal
    actual_consumption_per_100km: Optional[Decimal] = None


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


def generate_waybill_number(db: Session, issue_dt: date) -> str:
    prefix = f"ПЛ-{issue_dt.year}-"
    existing = db.scalars(
        select(Waybill.waybill_number).where(Waybill.waybill_number.like(f"{prefix}%"))
    ).all()
    max_seq = 0
    for number in existing:
        tail = number[len(prefix) :]
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    return f"{prefix}{max_seq + 1:05d}"


def get_last_vehicle_fuel(db: Session, vehicle: Vehicle) -> Decimal:
    last_fuel = db.scalar(
        select(Waybill.fuel_end_liters)
        .join(Trip, Trip.id == Waybill.trip_id)
        .where(Trip.vehicle_id == vehicle.id, Waybill.fuel_end_liters.is_not(None))
        .order_by(Trip.departure_time.desc(), Trip.id.desc())
        .limit(1)
    )
    if last_fuel is not None:
        return Decimal(str(last_fuel)).quantize(Decimal("0.01"))
    model_name = vehicle.model.model_name if vehicle.model else ""
    tank = TANK_CAPACITY_BY_MODEL.get(model_name, 500.0)
    return Decimal(str(round(tank * 0.75, 2)))


def compute_maintenance_status(vehicle: Vehicle, last_maint: Optional[Maintenance]) -> str:
    if not last_maint or not vehicle.model:
        return "no_records"
    km_since = max(0, vehicle.mileage - last_maint.mileage_at_service)
    days_since = max(0, (date.today() - last_maint.service_date).days)
    worst = max(
        km_since / max(1, vehicle.model.service_interval_km),
        days_since / max(1, vehicle.model.service_interval_days),
    )
    if worst >= 1.0:
        return "overdue"
    if worst >= 0.85:
        return "soon"
    return "ok"


# ============================================================================
# 0. Автоматизация диспетчеризации (отправка заявки в рейс и закрытие рейса)
# ============================================================================


@router.get("/trips/dispatch-options/{request_id}", response_model=DispatchOptionsOut)
def get_dispatch_options(
    request_id: int,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> DispatchOptionsOut:
    req = db.scalar(
        select(TransportRequest)
        .options(joinedload(TransportRequest.client), selectinload(TransportRequest.cargos))
        .where(TransportRequest.id == request_id)
    )
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Заявка не найдена")

    total_weight = sum((c.weight_kg for c in req.cargos), Decimal("0.00"))
    required_category = "CE" if total_weight > LIGHT_WEIGHT_LIMIT else "C"

    busy_vehicle_ids = set(
        db.scalars(select(Trip.vehicle_id).where(Trip.arrival_time.is_(None))).all()
    )
    busy_driver_ids = set(
        db.scalars(select(Trip.driver_id).where(Trip.arrival_time.is_(None))).all()
    )

    vehicles = db.scalars(
        select(Vehicle).options(joinedload(Vehicle.model)).order_by(Vehicle.plate_number)
    ).all()

    last_maint_rows = db.scalars(
        select(Maintenance).order_by(Maintenance.vehicle_id, Maintenance.service_date.desc(), Maintenance.id.desc())
    ).all()
    last_maint_by_vid: dict[int, Maintenance] = {}
    for m in last_maint_rows:
        if m.vehicle_id not in last_maint_by_vid:
            last_maint_by_vid[m.vehicle_id] = m

    vehicle_options: list[DispatchVehicleOption] = []
    for v in vehicles:
        cap = v.model.capacity_kg if v.model else 0
        m_status = compute_maintenance_status(v, last_maint_by_vid.get(v.id))
        reason = None
        if v.id in busy_vehicle_ids:
            reason = "Сейчас в рейсе"
        elif total_weight > cap:
            reason = f"Мала грузоподъёмность ({cap} кг < {total_weight} кг)"
        vehicle_options.append(
            DispatchVehicleOption(
                id=v.id,
                plate_number=v.plate_number,
                model_name=v.model.model_name if v.model else f"Модель #{v.model_id}",
                capacity_kg=cap,
                mileage=v.mileage,
                base_fuel_consumption=v.model.base_fuel_consumption if v.model else Decimal("30.00"),
                last_fuel_liters=get_last_vehicle_fuel(db, v),
                maintenance_status=m_status,
                available=reason is None,
                unavailable_reason=reason,
            )
        )
    vehicle_options.sort(key=lambda item: (not item.available, item.maintenance_status == "overdue", item.capacity_kg, item.plate_number))

    drivers = db.scalars(
        select(Driver)
        .options(selectinload(Driver.category_links).joinedload(DriverCategory.category))
        .order_by(Driver.full_name)
    ).all()
    driver_options: list[DispatchDriverOption] = []
    for d in drivers:
        codes = sorted({link.category.category_name for link in d.category_links})
        has_license = ("CE" in codes) if required_category == "CE" else ("C" in codes or "CE" in codes)
        reason = None
        if d.id in busy_driver_ids:
            reason = "Сейчас в рейсе"
        elif not has_license:
            reason = f"Нет категории {required_category}"
        driver_options.append(
            DispatchDriverOption(
                id=d.id,
                full_name=d.full_name,
                experience_years=d.experience_years,
                categories=codes,
                available=reason is None,
                unavailable_reason=reason,
            )
        )
    driver_options.sort(key=lambda item: (not item.available, -item.experience_years, item.full_name))

    routes = db.scalars(select(Route).order_by(Route.name)).all()
    tariffs = db.scalars(select(Tariff).order_by(Tariff.id)).all()

    recommended_tariff_id = tariffs[0].id if tariffs else None
    tariff_by_name = {t.name.lower(): t.id for t in tariffs}
    if total_weight >= Decimal("14500"):
        recommended_tariff_id = (
            tariff_by_name.get("крупнотоннажный")
            or tariff_by_name.get("тяжеловес")
            or recommended_tariff_id
        )
    elif "стандарт" in tariff_by_name:
        recommended_tariff_id = tariff_by_name["стандарт"]

    return DispatchOptionsOut(
        request_id=req.id,
        client_name=req.client.name if req.client else f"Клиент #{req.client_id}",
        request_status=req.status,
        total_weight_kg=total_weight,
        required_category=required_category,
        next_waybill_number=generate_waybill_number(db, date.today()),
        recommended_tariff_id=recommended_tariff_id,
        vehicles=vehicle_options,
        drivers=driver_options,
        routes=[
            DispatchRouteOption(id=r.id, name=r.name, total_distance_km=r.total_distance_km)
            for r in routes
        ],
        tariffs=[
            DispatchTariffOption(
                id=t.id,
                name=t.name,
                price_per_km=t.price_per_km,
                price_per_kg=t.price_per_kg,
            )
            for t in tariffs
        ],
    )


@router.post("/trips/dispatch", response_model=DispatchResultOut, status_code=status.HTTP_201_CREATED)
def dispatch_request(
    data: DispatchCreateIn,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> DispatchResultOut:
    req = db.scalar(
        select(TransportRequest)
        .options(selectinload(TransportRequest.cargos))
        .where(TransportRequest.id == data.request_id)
    )
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Заявка не найдена")
    if req.status in ("cancelled", "completed"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Нельзя отправить в рейс завершённую или отменённую заявку",
        )

    vehicle = db.scalar(
        select(Vehicle).options(joinedload(Vehicle.model)).where(Vehicle.id == data.vehicle_id)
    )
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Автомобиль не найден")

    driver = db.scalar(
        select(Driver)
        .options(selectinload(Driver.category_links).joinedload(DriverCategory.category))
        .where(Driver.id == data.driver_id)
    )
    if not driver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Водитель не найден")

    route = db.get(Route, data.route_id)
    if not route:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Маршрут не найден")
    tariff = db.get(Tariff, data.tariff_id)
    if not tariff:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Тариф не найден")

    active_veh_trip = db.scalar(
        select(Trip.id).where(Trip.vehicle_id == vehicle.id, Trip.arrival_time.is_(None)).limit(1)
    )
    if active_veh_trip:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Автомобиль {vehicle.plate_number} уже занят в активном рейсе #{active_veh_trip}",
        )

    active_drv_trip = db.scalar(
        select(Trip.id).where(Trip.driver_id == driver.id, Trip.arrival_time.is_(None)).limit(1)
    )
    if active_drv_trip:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Водитель {driver.full_name} уже занят в активном рейсе #{active_drv_trip}",
        )

    total_weight = sum((c.weight_kg for c in req.cargos), Decimal("0.00"))
    if vehicle.model and total_weight > vehicle.model.capacity_kg:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Вес груза ({total_weight} кг) превышает грузоподъёмность ТС ({vehicle.model.capacity_kg} кг)",
        )

    driver_codes = {link.category.category_name for link in driver.category_links}
    needs_ce = (vehicle.model and vehicle.model.capacity_kg > 10000) or total_weight > LIGHT_WEIGHT_LIMIT
    if needs_ce and "CE" not in driver_codes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Для данного автомобиля и груза требуется водитель с категорией CE",
        )
    if not needs_ce and not ({"C", "CE"} & driver_codes):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="У выбранного водителя отсутствует категория C или CE",
        )

    dep_dt = ensure_utc(data.departure_time) if data.departure_time else datetime.now(timezone.utc)
    total_cost = calculate_trip_cost(db, req.id, route, tariff)

    trip = Trip(
        request_id=req.id,
        vehicle_id=vehicle.id,
        driver_id=driver.id,
        route_id=route.id,
        tariff_id=tariff.id,
        departure_time=dep_dt,
        arrival_time=None,
        total_cost=total_cost,
    )
    db.add(trip)
    db.flush()

    fuel_start = (
        data.fuel_start_liters.quantize(Decimal("0.01"))
        if data.fuel_start_liters is not None
        else get_last_vehicle_fuel(db, vehicle)
    )
    waybill = Waybill(
        trip_id=trip.id,
        waybill_number=generate_waybill_number(db, dep_dt.date()),
        issue_date=dep_dt.date(),
        odometer_start=vehicle.mileage,
        odometer_end=None,
        fuel_start_liters=fuel_start,
        fuel_end_liters=None,
    )
    db.add(waybill)
    req.status = "in_progress"

    commit_or_conflict(db, "Ошибка автоматического выпуска рейса")
    cache_invalidate_prefix("reports")
    db.refresh(trip)
    db.refresh(waybill)
    return DispatchResultOut(
        trip=TripOut.model_validate(trip),
        waybill=WaybillOut.model_validate(waybill),
        request_status=req.status,
    )


@router.get("/trips/{trip_id}/close-preview", response_model=TripClosePreviewOut)
def get_trip_close_preview(
    trip_id: int,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> TripClosePreviewOut:
    trip = db.get(Trip, trip_id)
    if not trip:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Рейс не найден")
    if trip.arrival_time is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Рейс уже завершён")

    vehicle = db.scalar(
        select(Vehicle).options(joinedload(Vehicle.model)).where(Vehicle.id == trip.vehicle_id)
    )
    route = db.get(Route, trip.route_id)
    waybill = db.scalar(select(Waybill).where(Waybill.trip_id == trip.id))

    refueled = db.scalar(
        select(func.coalesce(func.sum(Fueling.volume_liters), 0)).where(Fueling.trip_id == trip.id)
    )
    refueled_dec = Decimal(str(refueled or 0)).quantize(Decimal("0.01"))

    odo_start = waybill.odometer_start if waybill else (vehicle.mileage if vehicle else 0)
    dist_km = int(round(float(route.total_distance_km))) if route else 0
    suggested_odo_end = odo_start + dist_km

    base_norm = vehicle.model.base_fuel_consumption if (vehicle and vehicle.model) else Decimal("30.00")
    fuel_start = (
        Decimal(str(waybill.fuel_start_liters)).quantize(Decimal("0.01"))
        if waybill
        else get_last_vehicle_fuel(db, vehicle)
    )
    est_burned = (Decimal(dist_km) * base_norm / Decimal("100")).quantize(Decimal("0.01"))
    suggested_fuel_end = max(Decimal("0.00"), (fuel_start + refueled_dec - est_burned).quantize(Decimal("0.01")))

    return TripClosePreviewOut(
        trip_id=trip.id,
        request_id=trip.request_id,
        vehicle_id=trip.vehicle_id,
        plate_number=vehicle.plate_number if vehicle else f"ТС #{trip.vehicle_id}",
        model_name=vehicle.model.model_name if (vehicle and vehicle.model) else "",
        route_name=route.name if route else f"Маршрут #{trip.route_id}",
        route_distance_km=route.total_distance_km if route else Decimal("0.00"),
        waybill_number=waybill.waybill_number if waybill else None,
        odometer_start=odo_start,
        suggested_odometer_end=suggested_odo_end,
        fuel_start_liters=fuel_start,
        refueled_liters=refueled_dec,
        base_fuel_consumption=base_norm,
        estimated_burned_liters=est_burned,
        suggested_fuel_end_liters=suggested_fuel_end,
    )


@router.post("/trips/{trip_id}/complete", response_model=TripCompleteOut)
def complete_trip(
    trip_id: int,
    data: TripCompleteIn,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> TripCompleteOut:
    trip = db.get(Trip, trip_id)
    if not trip:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Рейс не найден")
    if trip.arrival_time is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Рейс уже завершён")

    arr_dt = ensure_utc(data.arrival_time) if data.arrival_time else datetime.now(timezone.utc)
    if arr_dt < ensure_utc(trip.departure_time):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Время прибытия не может быть раньше времени отправления",
        )

    vehicle = db.get(Vehicle, trip.vehicle_id)
    waybill = db.scalar(select(Waybill).where(Waybill.trip_id == trip.id))
    odo_start = waybill.odometer_start if waybill else (vehicle.mileage if vehicle else 0)

    if data.odometer_end < odo_start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Конечный пробег ({data.odometer_end} км) меньше начального ({odo_start} км)",
        )

    max_fuel_odo = db.scalar(select(func.max(Fueling.odometer_km)).where(Fueling.trip_id == trip.id))
    if max_fuel_odo is not None and data.odometer_end < max_fuel_odo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Конечный пробег ({data.odometer_end} км) меньше одометра заправки в этом рейсе ({max_fuel_odo} км)",
        )

    trip.arrival_time = arr_dt
    if waybill:
        waybill.odometer_end = data.odometer_end
        waybill.fuel_end_liters = data.fuel_end_liters.quantize(Decimal("0.01"))
    else:
        waybill = Waybill(
            trip_id=trip.id,
            waybill_number=generate_waybill_number(db, trip.departure_time.date()),
            issue_date=trip.departure_time.date(),
            odometer_start=odo_start,
            odometer_end=data.odometer_end,
            fuel_start_liters=data.fuel_end_liters.quantize(Decimal("0.01")),
            fuel_end_liters=data.fuel_end_liters.quantize(Decimal("0.01")),
        )
        db.add(waybill)

    if vehicle and data.odometer_end > vehicle.mileage:
        vehicle.mileage = data.odometer_end

    req = db.get(TransportRequest, trip.request_id)
    remaining_open = db.scalar(
        select(func.count(Trip.id)).where(
            Trip.request_id == trip.request_id,
            Trip.id != trip.id,
            Trip.arrival_time.is_(None),
        )
    ) or 0
    if req and remaining_open == 0 and req.status != "cancelled":
        req.status = "completed"

    refueled = db.scalar(
        select(func.coalesce(func.sum(Fueling.volume_liters), 0)).where(Fueling.trip_id == trip.id)
    )
    refueled_dec = Decimal(str(refueled or 0))
    distance_km = data.odometer_end - waybill.odometer_start
    burned = (Decimal(str(waybill.fuel_start_liters)) + refueled_dec - Decimal(str(waybill.fuel_end_liters))).quantize(Decimal("0.01"))
    actual_rate = (
        (burned * Decimal("100") / Decimal(distance_km)).quantize(Decimal("0.01"))
        if distance_km > 0 and burned >= 0
        else None
    )

    commit_or_conflict(db, "Ошибка завершения рейса")
    cache_invalidate_prefix("reports")
    db.refresh(trip)
    db.refresh(waybill)

    return TripCompleteOut(
        trip=TripOut.model_validate(trip),
        waybill=WaybillOut.model_validate(waybill),
        vehicle_mileage=vehicle.mileage if vehicle else data.odometer_end,
        request_status=req.status if req else "completed",
        distance_km=distance_km,
        burned_liters=burned,
        actual_consumption_per_100km=actual_rate,
    )


# ============================================================================
# 1. Рейсы (trips)
# ============================================================================


@router.get("/trips", response_model=PaginatedResponse[TripOut])
def list_trips(
    request_id: Optional[int] = Query(default=None, gt=0),
    vehicle_id: Optional[int] = Query(default=None, gt=0),
    driver_id: Optional[int] = Query(default=None, gt=0),
    route_id: Optional[int] = Query(default=None, gt=0),
    only_active: bool = Query(default=False, description="Только незавершённые рейсы"),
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
    if only_active:
        stmt = stmt.where(Trip.arrival_time.is_(None))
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
    cache_invalidate_prefix("reports")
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
    cache_invalidate_prefix("reports")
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
    cache_invalidate_prefix("reports")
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
    cache_invalidate_prefix("reports")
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
    cache_invalidate_prefix("reports")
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
    cache_invalidate_prefix("reports")
    return MessageResponse(detail="Путевой лист удалён")

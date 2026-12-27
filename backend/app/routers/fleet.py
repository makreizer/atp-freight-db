from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.cache import cache_invalidate_prefix
from app.database import get_db
from app.models import Fueling, Maintenance, Trip, User, Vehicle, VehicleModel
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.fleet import (
    FuelingCreate,
    FuelingOut,
    FuelingUpdate,
    MaintenanceCreate,
    MaintenanceOut,
    MaintenanceUpdate,
    VehicleCreate,
    VehicleModelCreate,
    VehicleModelOut,
    VehicleModelUpdate,
    VehicleOut,
    VehicleUpdate,
)
from app.security import require_roles

router = APIRouter(prefix="/api/fleet", tags=["Автопарк, ТО и заправки"])

READ_ROLES = ("admin", "dispatcher", "mechanic")
WRITE_ROLES = ("admin", "mechanic")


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


# ============================================================================
# 1. Модели транспортных средств (vehicle_models)
# ============================================================================


@router.get("/vehicle-models", response_model=PaginatedResponse[VehicleModelOut])
def list_vehicle_models(
    q: Optional[str] = Query(default=None, description="Поиск по названию модели"),
    sort_by: Literal["id", "model_name", "capacity_kg", "base_fuel_consumption"] = "id",
    sort_order: Literal["asc", "desc"] = "asc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[VehicleModelOut]:
    stmt = select(VehicleModel)
    if q:
        stmt = stmt.where(VehicleModel.model_name.ilike(f"%{q.strip()}%"))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "id": VehicleModel.id,
        "model_name": VehicleModel.model_name,
        "capacity_kg": VehicleModel.capacity_kg,
        "base_fuel_consumption": VehicleModel.base_fuel_consumption,
    }
    rows = db.scalars(
        stmt.order_by(get_order_expr(sort_map[sort_by], sort_order))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [VehicleModelOut.model_validate(row) for row in rows]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/vehicle-models/{model_id}", response_model=VehicleModelOut)
def get_vehicle_model(
    model_id: int,
    _: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
) -> VehicleModel:
    model = db.get(VehicleModel, model_id)
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Модель ТС не найдена")
    return model


@router.post(
    "/vehicle-models",
    response_model=VehicleModelOut,
    status_code=status.HTTP_201_CREATED,
)
def create_vehicle_model(
    data: VehicleModelCreate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> VehicleModel:
    model = VehicleModel(**data.model_dump())
    db.add(model)
    commit_or_conflict(db, "Модель ТС с таким названием уже существует")
    cache_invalidate_prefix("reports")
    db.refresh(model)
    return model


@router.patch("/vehicle-models/{model_id}", response_model=VehicleModelOut)
def update_vehicle_model(
    model_id: int,
    data: VehicleModelUpdate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> VehicleModel:
    model = db.get(VehicleModel, model_id)
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Модель ТС не найдена")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(model, field, value)

    commit_or_conflict(db, "Модель ТС с таким названием уже существует")
    cache_invalidate_prefix("reports")
    db.refresh(model)
    return model


@router.delete("/vehicle-models/{model_id}", response_model=MessageResponse)
def delete_vehicle_model(
    model_id: int,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    model = db.get(VehicleModel, model_id)
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Модель ТС не найдена")

    db.delete(model)
    commit_or_conflict(db, "Нельзя удалить модель ТС, пока к ней привязаны автомобили")
    cache_invalidate_prefix("reports")
    return MessageResponse(detail="Модель ТС удалена")


# ============================================================================
# 2. Транспортные средства (vehicles)
# ============================================================================


@router.get("/vehicles", response_model=PaginatedResponse[VehicleOut])
def list_vehicles(
    q: Optional[str] = Query(default=None, description="Поиск по госномеру"),
    model_id: Optional[int] = Query(default=None, gt=0),
    min_mileage: Optional[int] = Query(default=None, ge=0),
    max_mileage: Optional[int] = Query(default=None, ge=0),
    sort_by: Literal["id", "plate_number", "mileage"] = "id",
    sort_order: Literal["asc", "desc"] = "asc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[VehicleOut]:
    stmt = select(Vehicle)
    if q:
        stmt = stmt.where(Vehicle.plate_number.ilike(f"%{q.strip()}%"))
    if model_id is not None:
        stmt = stmt.where(Vehicle.model_id == model_id)
    if min_mileage is not None:
        stmt = stmt.where(Vehicle.mileage >= min_mileage)
    if max_mileage is not None:
        stmt = stmt.where(Vehicle.mileage <= max_mileage)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "id": Vehicle.id,
        "plate_number": Vehicle.plate_number,
        "mileage": Vehicle.mileage,
    }
    rows = db.scalars(
        stmt.options(joinedload(Vehicle.model))
        .order_by(get_order_expr(sort_map[sort_by], sort_order))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [VehicleOut.model_validate(row) for row in rows]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/vehicles/{vehicle_id}", response_model=VehicleOut)
def get_vehicle(
    vehicle_id: int,
    _: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
) -> Vehicle:
    vehicle = db.scalar(
        select(Vehicle)
        .options(joinedload(Vehicle.model))
        .where(Vehicle.id == vehicle_id)
    )
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Автомобиль не найден")
    return vehicle


@router.post("/vehicles", response_model=VehicleOut, status_code=status.HTTP_201_CREATED)
def create_vehicle(
    data: VehicleCreate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> Vehicle:
    if not db.get(VehicleModel, data.model_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Модель ТС не найдена")

    vehicle = Vehicle(**data.model_dump())
    db.add(vehicle)
    commit_or_conflict(db, "Автомобиль с таким госномером уже существует")
    cache_invalidate_prefix("reports")
    return get_vehicle(vehicle.id, _, db)


@router.patch("/vehicles/{vehicle_id}", response_model=VehicleOut)
def update_vehicle(
    vehicle_id: int,
    data: VehicleUpdate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> Vehicle:
    vehicle = db.get(Vehicle, vehicle_id)
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Автомобиль не найден")

    updates = data.model_dump(exclude_unset=True)
    if "model_id" in updates and not db.get(VehicleModel, updates["model_id"]):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Модель ТС не найдена")

    for field, value in updates.items():
        setattr(vehicle, field, value)

    commit_or_conflict(db, "Автомобиль с таким госномером уже существует")
    cache_invalidate_prefix("reports")
    return get_vehicle(vehicle.id, _, db)


@router.delete("/vehicles/{vehicle_id}", response_model=MessageResponse)
def delete_vehicle(
    vehicle_id: int,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    vehicle = db.get(Vehicle, vehicle_id)
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Автомобиль не найден")

    db.delete(vehicle)
    commit_or_conflict(db, "Нельзя удалить автомобиль, участвующий в рейсах")
    cache_invalidate_prefix("reports")
    return MessageResponse(detail="Автомобиль удалён")


# ============================================================================
# 3. Техническое обслуживание и ремонты (maintenance)
# ============================================================================


@router.get("/maintenance", response_model=PaginatedResponse[MaintenanceOut])
def list_maintenance(
    vehicle_id: Optional[int] = Query(default=None, gt=0),
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    q: Optional[str] = Query(default=None, description="Поиск по описанию работ"),
    sort_by: Literal["id", "service_date", "mileage_at_service", "cost"] = "service_date",
    sort_order: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[MaintenanceOut]:
    stmt = select(Maintenance)
    if vehicle_id is not None:
        stmt = stmt.where(Maintenance.vehicle_id == vehicle_id)
    if date_from is not None:
        stmt = stmt.where(Maintenance.service_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(Maintenance.service_date <= date_to)
    if q:
        stmt = stmt.where(Maintenance.description.ilike(f"%{q.strip()}%"))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "id": Maintenance.id,
        "service_date": Maintenance.service_date,
        "mileage_at_service": Maintenance.mileage_at_service,
        "cost": Maintenance.cost,
    }
    rows = db.scalars(
        stmt.order_by(get_order_expr(sort_map[sort_by], sort_order))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [MaintenanceOut.model_validate(row) for row in rows]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.post(
    "/maintenance",
    response_model=MaintenanceOut,
    status_code=status.HTTP_201_CREATED,
)
def create_maintenance(
    data: MaintenanceCreate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> Maintenance:
    vehicle = db.get(Vehicle, data.vehicle_id)
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Автомобиль не найден")

    record = Maintenance(**data.model_dump())
    db.add(record)
    if data.mileage_at_service > vehicle.mileage:
        vehicle.mileage = data.mileage_at_service

    commit_or_conflict(db, "Ошибка сохранения записи о техническом обслуживании")
    cache_invalidate_prefix("reports")
    db.refresh(record)
    return record


@router.patch("/maintenance/{record_id}", response_model=MaintenanceOut)
def update_maintenance(
    record_id: int,
    data: MaintenanceUpdate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> Maintenance:
    record = db.get(Maintenance, record_id)
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Запись ТО не найдена")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(record, field, value)

    vehicle = db.get(Vehicle, record.vehicle_id)
    if vehicle and record.mileage_at_service > vehicle.mileage:
        vehicle.mileage = record.mileage_at_service

    commit_or_conflict(db, "Ошибка обновления записи о техническом обслуживании")
    cache_invalidate_prefix("reports")
    db.refresh(record)
    return record


@router.delete("/maintenance/{record_id}", response_model=MessageResponse)
def delete_maintenance(
    record_id: int,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    record = db.get(Maintenance, record_id)
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Запись ТО не найдена")

    db.delete(record)
    db.commit()
    cache_invalidate_prefix("reports")
    return MessageResponse(detail="Запись о ТО удалена")


# ============================================================================
# 4. Заправки (fuelings)
# ============================================================================


@router.get("/fuelings", response_model=PaginatedResponse[FuelingOut])
def list_fuelings(
    vehicle_id: Optional[int] = Query(default=None, gt=0),
    trip_id: Optional[int] = Query(default=None, gt=0),
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    sort_by: Literal["id", "fueling_date", "volume_liters", "total_sum"] = "fueling_date",
    sort_order: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[FuelingOut]:
    stmt = select(Fueling)
    if vehicle_id is not None:
        stmt = stmt.where(Fueling.vehicle_id == vehicle_id)
    if trip_id is not None:
        stmt = stmt.where(Fueling.trip_id == trip_id)
    if date_from is not None:
        stmt = stmt.where(func.date(Fueling.fueling_date) >= date_from)
    if date_to is not None:
        stmt = stmt.where(func.date(Fueling.fueling_date) <= date_to)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "id": Fueling.id,
        "fueling_date": Fueling.fueling_date,
        "volume_liters": Fueling.volume_liters,
        "total_sum": Fueling.total_sum,
    }
    rows = db.scalars(
        stmt.order_by(get_order_expr(sort_map[sort_by], sort_order))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [FuelingOut.model_validate(row) for row in rows]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.post("/fuelings", response_model=FuelingOut, status_code=status.HTTP_201_CREATED)
def create_fueling(
    data: FuelingCreate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> Fueling:
    vehicle = db.get(Vehicle, data.vehicle_id)
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Автомобиль не найден")
    if data.trip_id is not None:
        trip = db.get(Trip, data.trip_id)
        if not trip:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Рейс не найден")
        if trip.vehicle_id != data.vehicle_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Выбранный рейс закреплён за другим автомобилем",
            )

    record = Fueling(**data.model_dump())
    db.add(record)
    if data.odometer_km > vehicle.mileage:
        vehicle.mileage = data.odometer_km

    commit_or_conflict(db, "Ошибка сохранения записи о заправке")
    cache_invalidate_prefix("reports")
    db.refresh(record)
    return record


@router.patch("/fuelings/{fueling_id}", response_model=FuelingOut)
def update_fueling(
    fueling_id: int,
    data: FuelingUpdate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> Fueling:
    record = db.get(Fueling, fueling_id)
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Запись о заправке не найдена")

    updates = data.model_dump(exclude_unset=True)
    if updates.get("trip_id") is not None:
        trip = db.get(Trip, updates["trip_id"])
        if not trip:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Рейс не найден")
        if trip.vehicle_id != record.vehicle_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Выбранный рейс закреплён за другим автомобилем",
            )

    for field, value in updates.items():
        setattr(record, field, value)

    vehicle = db.get(Vehicle, record.vehicle_id)
    if vehicle and record.odometer_km > vehicle.mileage:
        vehicle.mileage = record.odometer_km

    commit_or_conflict(db, "Ошибка обновления записи о заправке")
    cache_invalidate_prefix("reports")
    db.refresh(record)
    return record


@router.delete("/fuelings/{fueling_id}", response_model=MessageResponse)
def delete_fueling(
    fueling_id: int,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    record = db.get(Fueling, fueling_id)
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Запись о заправке не найдена")

    db.delete(record)
    db.commit()
    cache_invalidate_prefix("reports")
    return MessageResponse(detail="Запись о заправке удалена")

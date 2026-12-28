from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.cache import cache_invalidate_prefix
from app.database import get_db
from app.models import Cargo, Client, TransportRequest, User
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.logistics import (
    CargoCreate,
    CargoOut,
    CargoUpdate,
    RequestStatus,
    TransportRequestCreate,
    TransportRequestOut,
    TransportRequestUpdate,
)
from app.security import require_roles

router = APIRouter(prefix="/api", tags=["Логистика: заявки и грузы"])

DISPATCH_ROLES = ("admin", "dispatcher")


def commit_or_conflict(db: Session, conflict_detail: str) -> None:
    try:
        db.commit()
        cache_invalidate_prefix("reports")
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=conflict_detail,
        ) from exc


def get_order_expr(column, sort_order: Literal["asc", "desc"]):
    return asc(column) if sort_order == "asc" else desc(column)


def load_request_or_404(db: Session, request_id: int) -> TransportRequest:
    request = db.scalar(
        select(TransportRequest)
        .options(
            joinedload(TransportRequest.client),
            selectinload(TransportRequest.cargos),
        )
        .where(TransportRequest.id == request_id)
    )
    if not request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Заявка на перевозку не найдена",
        )
    return request


# ============================================================================
# 1. Заявки на перевозку (transport_requests)
# ============================================================================


@router.get("/requests", response_model=PaginatedResponse[TransportRequestOut])
def list_requests(
    client_id: Optional[int] = Query(default=None, gt=0),
    status_filter: Optional[RequestStatus] = Query(default=None, alias="status"),
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    sort_by: Literal["id", "request_date", "status"] = "request_date",
    sort_order: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[TransportRequestOut]:
    stmt = select(TransportRequest)
    if client_id is not None:
        stmt = stmt.where(TransportRequest.client_id == client_id)
    if status_filter is not None:
        stmt = stmt.where(TransportRequest.status == status_filter)
    if date_from is not None:
        stmt = stmt.where(TransportRequest.request_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(TransportRequest.request_date <= date_to)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "id": TransportRequest.id,
        "request_date": TransportRequest.request_date,
        "status": TransportRequest.status,
    }
    rows = db.scalars(
        stmt.options(
            joinedload(TransportRequest.client),
            selectinload(TransportRequest.cargos),
        )
        .order_by(get_order_expr(sort_map[sort_by], sort_order))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [TransportRequestOut.model_validate(row) for row in rows]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/requests/{request_id}", response_model=TransportRequestOut)
def get_request(
    request_id: int,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> TransportRequest:
    return load_request_or_404(db, request_id)


@router.post(
    "/requests",
    response_model=TransportRequestOut,
    status_code=status.HTTP_201_CREATED,
)
def create_request(
    data: TransportRequestCreate,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> TransportRequest:
    if not db.get(Client, data.client_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Клиент не найден",
        )

    request = TransportRequest(
        client_id=data.client_id,
        request_date=data.request_date or date.today(),
        status=data.status,
    )
    db.add(request)
    db.flush()

    for cargo_in in data.cargos:
        db.add(
            Cargo(
                request_id=request.id,
                description=cargo_in.description.strip(),
                weight_kg=cargo_in.weight_kg,
                volume_m3=cargo_in.volume_m3,
            )
        )

    commit_or_conflict(db, "Ошибка создания заявки на перевозку")
    return load_request_or_404(db, request.id)


@router.patch("/requests/{request_id}", response_model=TransportRequestOut)
def update_request(
    request_id: int,
    data: TransportRequestUpdate,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> TransportRequest:
    request = db.get(TransportRequest, request_id)
    if not request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Заявка на перевозку не найдена",
        )

    for field, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(request, field, value)

    commit_or_conflict(db, "Ошибка обновления заявки на перевозку")
    return load_request_or_404(db, request.id)


@router.delete("/requests/{request_id}", response_model=MessageResponse)
def delete_request(
    request_id: int,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    request = db.get(TransportRequest, request_id)
    if not request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Заявка на перевозку не найдена",
        )

    db.delete(request)
    commit_or_conflict(db, "Нельзя удалить заявку, по которой уже назначены рейсы")
    return MessageResponse(detail="Заявка удалена")


# ============================================================================
# 2. Грузы (cargos)
# ============================================================================


@router.get("/cargos", response_model=PaginatedResponse[CargoOut])
def list_cargos(
    request_id: Optional[int] = Query(default=None, gt=0),
    q: Optional[str] = Query(default=None, description="Поиск по описанию груза"),
    sort_by: Literal["id", "weight_kg", "volume_m3"] = "id",
    sort_order: Literal["asc", "desc"] = "asc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[CargoOut]:
    stmt = select(Cargo)
    if request_id is not None:
        stmt = stmt.where(Cargo.request_id == request_id)
    if q:
        stmt = stmt.where(Cargo.description.ilike(f"%{q.strip()}%"))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "id": Cargo.id,
        "weight_kg": Cargo.weight_kg,
        "volume_m3": Cargo.volume_m3,
    }
    rows = db.scalars(
        stmt.order_by(get_order_expr(sort_map[sort_by], sort_order))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [CargoOut.model_validate(row) for row in rows]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.post("/cargos", response_model=CargoOut, status_code=status.HTTP_201_CREATED)
def create_cargo(
    data: CargoCreate,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> Cargo:
    if not db.get(TransportRequest, data.request_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Заявка на перевозку не найдена",
        )

    cargo = Cargo(
        request_id=data.request_id,
        description=data.description.strip(),
        weight_kg=data.weight_kg,
        volume_m3=data.volume_m3,
    )
    db.add(cargo)
    commit_or_conflict(db, "Ошибка добавления груза")
    db.refresh(cargo)
    return cargo


@router.patch("/cargos/{cargo_id}", response_model=CargoOut)
def update_cargo(
    cargo_id: int,
    data: CargoUpdate,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> Cargo:
    cargo = db.get(Cargo, cargo_id)
    if not cargo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Груз не найден")

    for field, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(cargo, field, value.strip() if isinstance(value, str) else value)

    commit_or_conflict(db, "Ошибка обновления данных груза")
    db.refresh(cargo)
    return cargo


@router.delete("/cargos/{cargo_id}", response_model=MessageResponse)
def delete_cargo(
    cargo_id: int,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    cargo = db.get(Cargo, cargo_id)
    if not cargo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Груз не найден")

    db.delete(cargo)
    db.commit()
    cache_invalidate_prefix("reports")
    return MessageResponse(detail="Груз удалён")

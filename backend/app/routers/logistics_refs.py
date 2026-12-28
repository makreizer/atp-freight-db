from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.cache import cache_invalidate_prefix
from app.database import get_db
from app.models import Client, Route, RoutePoint, Tariff, User
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.logistics import (
    ClientCreate,
    ClientOut,
    ClientUpdate,
    RouteCreate,
    RouteOut,
    RoutePointIn,
    RoutePointOut,
    RouteUpdate,
    TariffCreate,
    TariffOut,
    TariffUpdate,
)
from app.security import require_roles

router = APIRouter(prefix="/api", tags=["Логистика: клиенты, тарифы и маршруты"])

DISPATCH_ROLES = ("admin", "dispatcher")
ROUTE_READ_ROLES = ("admin", "dispatcher", "mechanic")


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


def validate_route_points(points: list[RoutePointIn]) -> None:
    orders = [point.order_number for point in points]
    if len(orders) != len(set(orders)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Порядковые номера пунктов маршрута не должны повторяться",
        )


def serialize_route(route: Route) -> RouteOut:
    sorted_points = sorted(route.points, key=lambda item: item.order_number)
    return RouteOut(
        id=route.id,
        name=route.name,
        total_distance_km=route.total_distance_km,
        points=[RoutePointOut.model_validate(item) for item in sorted_points],
    )


def load_route_or_404(db: Session, route_id: int) -> Route:
    route = db.scalar(
        select(Route)
        .options(selectinload(Route.points))
        .where(Route.id == route_id)
    )
    if not route:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Маршрут не найден")
    return route


# ============================================================================
# 1. Клиенты (clients)
# ============================================================================


@router.get("/clients", response_model=PaginatedResponse[ClientOut])
def list_clients(
    q: Optional[str] = Query(
        default=None, description="Поиск по названию, контактному лицу или телефону"
    ),
    sort_by: Literal["id", "name", "contact_person"] = "id",
    sort_order: Literal["asc", "desc"] = "asc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ClientOut]:
    stmt = select(Client)
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Client.name.ilike(pattern),
                Client.contact_person.ilike(pattern),
                Client.phone.ilike(pattern),
            )
        )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "id": Client.id,
        "name": Client.name,
        "contact_person": Client.contact_person,
    }
    rows = db.scalars(
        stmt.order_by(get_order_expr(sort_map[sort_by], sort_order))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [ClientOut.model_validate(row) for row in rows]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/clients/{client_id}", response_model=ClientOut)
def get_client(
    client_id: int,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> Client:
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Клиент не найден")
    return client


@router.post("/clients", response_model=ClientOut, status_code=status.HTTP_201_CREATED)
def create_client(
    data: ClientCreate,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> Client:
    client = Client(
        name=data.name.strip(),
        contact_person=data.contact_person.strip(),
        phone=data.phone.strip(),
    )
    db.add(client)
    commit_or_conflict(db, "Клиент с таким номером телефона уже существует")
    db.refresh(client)
    return client


@router.patch("/clients/{client_id}", response_model=ClientOut)
def update_client(
    client_id: int,
    data: ClientUpdate,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> Client:
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Клиент не найден")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(client, field, value.strip() if isinstance(value, str) else value)

    commit_or_conflict(db, "Клиент с таким номером телефона уже существует")
    db.refresh(client)
    return client


@router.delete("/clients/{client_id}", response_model=MessageResponse)
def delete_client(
    client_id: int,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Клиент не найден")

    db.delete(client)
    commit_or_conflict(db, "Нельзя удалить клиента, по которому есть заявки на перевозку")
    return MessageResponse(detail="Клиент удалён")


# ============================================================================
# 2. Тарифы (tariffs)
# ============================================================================


@router.get("/tariffs", response_model=PaginatedResponse[TariffOut])
def list_tariffs(
    q: Optional[str] = Query(default=None, description="Поиск по названию тарифа"),
    sort_by: Literal["id", "name", "price_per_km", "price_per_kg"] = "id",
    sort_order: Literal["asc", "desc"] = "asc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[TariffOut]:
    stmt = select(Tariff)
    if q:
        stmt = stmt.where(Tariff.name.ilike(f"%{q.strip()}%"))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "id": Tariff.id,
        "name": Tariff.name,
        "price_per_km": Tariff.price_per_km,
        "price_per_kg": Tariff.price_per_kg,
    }
    rows = db.scalars(
        stmt.order_by(get_order_expr(sort_map[sort_by], sort_order))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [TariffOut.model_validate(row) for row in rows]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/tariffs/{tariff_id}", response_model=TariffOut)
def get_tariff(
    tariff_id: int,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> Tariff:
    tariff = db.get(Tariff, tariff_id)
    if not tariff:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Тариф не найден")
    return tariff


@router.post("/tariffs", response_model=TariffOut, status_code=status.HTTP_201_CREATED)
def create_tariff(
    data: TariffCreate,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> Tariff:
    tariff = Tariff(
        name=data.name.strip(),
        price_per_km=data.price_per_km,
        price_per_kg=data.price_per_kg,
    )
    db.add(tariff)
    commit_or_conflict(db, "Тариф с таким названием уже существует")
    db.refresh(tariff)
    return tariff


@router.patch("/tariffs/{tariff_id}", response_model=TariffOut)
def update_tariff(
    tariff_id: int,
    data: TariffUpdate,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> Tariff:
    tariff = db.get(Tariff, tariff_id)
    if not tariff:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Тариф не найден")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(tariff, field, value.strip() if isinstance(value, str) else value)

    commit_or_conflict(db, "Тариф с таким названием уже существует")
    db.refresh(tariff)
    return tariff


@router.delete("/tariffs/{tariff_id}", response_model=MessageResponse)
def delete_tariff(
    tariff_id: int,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    tariff = db.get(Tariff, tariff_id)
    if not tariff:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Тариф не найден")

    db.delete(tariff)
    commit_or_conflict(db, "Нельзя удалить тариф, который используется в рейсах")
    return MessageResponse(detail="Тариф удалён")


# ============================================================================
# 3. Маршруты и пункты маршрута (routes, route_points)
# ============================================================================


@router.get("/routes", response_model=PaginatedResponse[RouteOut])
def list_routes(
    q: Optional[str] = Query(default=None, description="Поиск по названию маршрута"),
    min_distance: Optional[Decimal] = Query(default=None, ge=0),
    max_distance: Optional[Decimal] = Query(default=None, ge=0),
    sort_by: Literal["id", "name", "total_distance_km"] = "id",
    sort_order: Literal["asc", "desc"] = "asc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(*ROUTE_READ_ROLES)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[RouteOut]:
    stmt = select(Route)
    if q:
        stmt = stmt.where(Route.name.ilike(f"%{q.strip()}%"))
    if min_distance is not None:
        stmt = stmt.where(Route.total_distance_km >= min_distance)
    if max_distance is not None:
        stmt = stmt.where(Route.total_distance_km <= max_distance)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "id": Route.id,
        "name": Route.name,
        "total_distance_km": Route.total_distance_km,
    }
    rows = db.scalars(
        stmt.options(selectinload(Route.points))
        .order_by(get_order_expr(sort_map[sort_by], sort_order))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [serialize_route(row) for row in rows]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/routes/{route_id}", response_model=RouteOut)
def get_route(
    route_id: int,
    _: User = Depends(require_roles(*ROUTE_READ_ROLES)),
    db: Session = Depends(get_db),
) -> RouteOut:
    return serialize_route(load_route_or_404(db, route_id))


@router.post("/routes", response_model=RouteOut, status_code=status.HTTP_201_CREATED)
def create_route(
    data: RouteCreate,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> RouteOut:
    validate_route_points(data.points)

    route = Route(name=data.name.strip(), total_distance_km=data.total_distance_km)
    db.add(route)
    db.flush()

    for point in data.points:
        db.add(
            RoutePoint(
                route_id=route.id,
                order_number=point.order_number,
                point_name=point.point_name.strip(),
            )
        )

    commit_or_conflict(db, "Маршрут с таким названием уже существует")
    return serialize_route(load_route_or_404(db, route.id))


@router.patch("/routes/{route_id}", response_model=RouteOut)
def update_route(
    route_id: int,
    data: RouteUpdate,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> RouteOut:
    route = load_route_or_404(db, route_id)
    updates = data.model_dump(exclude_unset=True)

    if "name" in updates and updates["name"] is not None:
        route.name = updates["name"].strip()
    if "total_distance_km" in updates and updates["total_distance_km"] is not None:
        route.total_distance_km = updates["total_distance_km"]
    if "points" in updates and data.points is not None:
        validate_route_points(data.points)
        route.points.clear()
        db.flush()
        for point in data.points:
            db.add(
                RoutePoint(
                    route_id=route.id,
                    order_number=point.order_number,
                    point_name=point.point_name.strip(),
                )
            )

    commit_or_conflict(db, "Маршрут с таким названием уже существует")
    return serialize_route(load_route_or_404(db, route.id))


@router.delete("/routes/{route_id}", response_model=MessageResponse)
def delete_route(
    route_id: int,
    _: User = Depends(require_roles(*DISPATCH_ROLES)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    route = db.get(Route, route_id)
    if not route:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Маршрут не найден")

    db.delete(route)
    commit_or_conflict(db, "Нельзя удалить маршрут, который используется в рейсах")
    return MessageResponse(detail="Маршрут удалён")

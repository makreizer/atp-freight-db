from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.cache import cache_invalidate_prefix
from app.database import get_db
from app.models import Driver, DriverCategory, LicenseCategory, User
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.fleet import (
    DriverCategoryAssign,
    DriverCategoryOut,
    DriverCreate,
    DriverOut,
    DriverUpdate,
    LicenseCategoryCreate,
    LicenseCategoryOut,
)
from app.security import require_roles

router = APIRouter(prefix="/api", tags=["Водители и категории ВУ"])

READ_ROLES = ("admin", "dispatcher", "mechanic")
WRITE_ROLES = ("admin",)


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


def serialize_driver(driver: Driver) -> DriverOut:
    categories = [
        DriverCategoryOut(
            category_id=link.category_id,
            category_name=link.category.category_name,
            issue_date=link.issue_date,
        )
        for link in sorted(driver.category_links, key=lambda item: item.category.category_name)
    ]
    return DriverOut(
        id=driver.id,
        full_name=driver.full_name,
        experience_years=driver.experience_years,
        categories=categories,
    )


def load_driver_or_404(db: Session, driver_id: int) -> Driver:
    driver = db.scalar(
        select(Driver)
        .options(selectinload(Driver.category_links).joinedload(DriverCategory.category))
        .where(Driver.id == driver_id)
    )
    if not driver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Водитель не найден")
    return driver


# ============================================================================
# 1. Категории водительского удостоверения (license_categories)
# ============================================================================


@router.get("/license-categories", response_model=list[LicenseCategoryOut])
def list_license_categories(
    _: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
) -> list[LicenseCategory]:
    return list(db.scalars(select(LicenseCategory).order_by(LicenseCategory.category_name)).all())


@router.post(
    "/license-categories",
    response_model=LicenseCategoryOut,
    status_code=status.HTTP_201_CREATED,
)
def create_license_category(
    data: LicenseCategoryCreate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> LicenseCategory:
    category = LicenseCategory(category_name=data.category_name.strip().upper())
    db.add(category)
    commit_or_conflict(db, "Категория ВУ с таким названием уже существует")
    db.refresh(category)
    return category


@router.delete("/license-categories/{category_id}", response_model=MessageResponse)
def delete_license_category(
    category_id: int,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    category = db.get(LicenseCategory, category_id)
    if not category:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Категория ВУ не найдена")

    db.delete(category)
    commit_or_conflict(db, "Нельзя удалить категорию ВУ, пока она назначена водителям")
    return MessageResponse(detail="Категория ВУ удалена")


# ============================================================================
# 2. Водители и назначение категорий (drivers, driver_categories)
# ============================================================================


@router.get("/drivers", response_model=PaginatedResponse[DriverOut])
def list_drivers(
    q: Optional[str] = Query(default=None, description="Поиск по ФИО водителя"),
    category_id: Optional[int] = Query(default=None, gt=0),
    min_experience: Optional[int] = Query(default=None, ge=0, le=70),
    max_experience: Optional[int] = Query(default=None, ge=0, le=70),
    sort_by: Literal["id", "full_name", "experience_years"] = "id",
    sort_order: Literal["asc", "desc"] = "asc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[DriverOut]:
    stmt = select(Driver)
    if q:
        stmt = stmt.where(Driver.full_name.ilike(f"%{q.strip()}%"))
    if category_id is not None:
        stmt = stmt.where(Driver.category_links.any(DriverCategory.category_id == category_id))
    if min_experience is not None:
        stmt = stmt.where(Driver.experience_years >= min_experience)
    if max_experience is not None:
        stmt = stmt.where(Driver.experience_years <= max_experience)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_map = {
        "id": Driver.id,
        "full_name": Driver.full_name,
        "experience_years": Driver.experience_years,
    }
    rows = db.scalars(
        stmt.options(selectinload(Driver.category_links).joinedload(DriverCategory.category))
        .order_by(get_order_expr(sort_map[sort_by], sort_order))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [serialize_driver(row) for row in rows]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/drivers/{driver_id}", response_model=DriverOut)
def get_driver(
    driver_id: int,
    _: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
) -> DriverOut:
    return serialize_driver(load_driver_or_404(db, driver_id))


@router.post("/drivers", response_model=DriverOut, status_code=status.HTTP_201_CREATED)
def create_driver(
    data: DriverCreate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> DriverOut:
    category_ids = [item.category_id for item in data.categories]
    if len(category_ids) != len(set(category_ids)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="В списке категорий ВУ есть дубликаты",
        )
    if category_ids:
        existing_ids = set(
            db.scalars(select(LicenseCategory.id).where(LicenseCategory.id.in_(category_ids))).all()
        )
        if len(existing_ids) != len(category_ids):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Одна или несколько указанных категорий ВУ не найдены",
            )

    driver = Driver(full_name=data.full_name.strip(), experience_years=data.experience_years)
    db.add(driver)
    db.flush()

    for item in data.categories:
        db.add(
            DriverCategory(
                driver_id=driver.id,
                category_id=item.category_id,
                issue_date=item.issue_date,
            )
        )

    commit_or_conflict(db, "Ошибка создания карточки водителя")
    return serialize_driver(load_driver_or_404(db, driver.id))


@router.patch("/drivers/{driver_id}", response_model=DriverOut)
def update_driver(
    driver_id: int,
    data: DriverUpdate,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> DriverOut:
    driver = db.get(Driver, driver_id)
    if not driver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Водитель не найден")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(driver, field, value.strip() if isinstance(value, str) else value)

    commit_or_conflict(db, "Ошибка обновления данных водителя")
    return serialize_driver(load_driver_or_404(db, driver.id))


@router.delete("/drivers/{driver_id}", response_model=MessageResponse)
def delete_driver(
    driver_id: int,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    driver = db.get(Driver, driver_id)
    if not driver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Водитель не найден")

    db.delete(driver)
    commit_or_conflict(db, "Нельзя удалить водителя, закреплённого за рейсами")
    return MessageResponse(detail="Водитель удалён")


@router.post(
    "/drivers/{driver_id}/categories",
    response_model=DriverOut,
    status_code=status.HTTP_201_CREATED,
)
def assign_driver_category(
    driver_id: int,
    data: DriverCategoryAssign,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> DriverOut:
    if not db.get(Driver, driver_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Водитель не найден")
    if not db.get(LicenseCategory, data.category_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Категория ВУ не найдена")

    link = DriverCategory(
        driver_id=driver_id,
        category_id=data.category_id,
        issue_date=data.issue_date,
    )
    db.add(link)
    commit_or_conflict(db, "Эта категория ВУ уже назначена водителю")
    return serialize_driver(load_driver_or_404(db, driver_id))


@router.delete(
    "/drivers/{driver_id}/categories/{category_id}",
    response_model=DriverOut,
)
def remove_driver_category(
    driver_id: int,
    category_id: int,
    _: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> DriverOut:
    link = db.get(DriverCategory, (driver_id, category_id))
    if not link:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Назначение категории ВУ не найдено",
        )

    db.delete(link)
    db.commit()
    cache_invalidate_prefix("reports")
    return serialize_driver(load_driver_or_404(db, driver_id))

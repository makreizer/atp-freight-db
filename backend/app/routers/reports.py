from datetime import date
from typing import Any, Callable, Literal, Optional, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.cache import (
    DEFAULT_CACHE_TTL,
    build_cache_key,
    cache_get,
    cache_invalidate_prefix,
    cache_set,
)
from app.database import get_db
from app.models import User
from app.schemas.common import MessageResponse
from app.schemas.reports import (
    ClientRevenueReport,
    DriverPerformanceReport,
    FleetUtilizationReport,
    FuelAnalysisReport,
    MaintenanceControlReport,
    MaintenanceStatus,
)
from app.security import require_roles
from app.services.export import (
    build_csv_bytes,
    build_pdf_bytes,
    client_revenue_table,
    driver_performance_table,
    fleet_utilization_table,
    format_period_subtitle,
    fuel_analysis_table,
    maintenance_control_table,
)
from app.services.reports import (
    get_client_revenue_report,
    get_driver_performance_report,
    get_fleet_utilization_report,
    get_fuel_analysis_report,
    get_maintenance_control_report,
)

router = APIRouter(prefix="/api/reports", tags=["Аналитика и отчёты"])

SHARED_REPORT_ROLES = ("admin", "dispatcher", "mechanic")
COMMERCIAL_REPORT_ROLES = ("admin", "dispatcher")
TECHNICAL_REPORT_ROLES = ("admin", "mechanic")
ADMIN_ROLES = ("admin",)

REPORT_ALLOWED_ROLES: dict[str, tuple[str, ...]] = {
    "client-revenue": COMMERCIAL_REPORT_ROLES,
    "driver-performance": COMMERCIAL_REPORT_ROLES,
    "fuel-analysis": TECHNICAL_REPORT_ROLES,
    "fleet-utilization": SHARED_REPORT_ROLES,
    "maintenance-control": SHARED_REPORT_ROLES,
}

ReportT = TypeVar("ReportT", bound=BaseModel)
ReportSlug = Literal[
    "client-revenue",
    "fleet-utilization",
    "fuel-analysis",
    "maintenance-control",
    "driver-performance",
]


def validate_date_range(date_from: Optional[date], date_to: Optional[date]) -> None:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Дата начала периода не может быть позже даты окончания",
        )


def get_cached_or_compute(
    report_name: str,
    params: dict[str, Any],
    schema_cls: type[ReportT],
    compute_fn: Callable[[], ReportT],
    refresh: bool = False,
    ttl: int = DEFAULT_CACHE_TTL,
) -> ReportT:
    cache_key = build_cache_key(f"reports:{report_name}", params)
    if not refresh:
        cached_payload = cache_get(cache_key)
        if cached_payload is not None:
            cached_payload["cached"] = True
            return schema_cls.model_validate(cached_payload)

    report = compute_fn()
    cache_set(cache_key, report.model_dump(mode="json"), ttl=ttl)
    return report


@router.get("/client-revenue", response_model=ClientRevenueReport)
def client_revenue_report(
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = Query(default=50, ge=1, le=500),
    refresh: bool = Query(default=False, description="Игнорировать кэш Redis"),
    _: User = Depends(require_roles(*COMMERCIAL_REPORT_ROLES)),
    db: Session = Depends(get_db),
) -> ClientRevenueReport:
    validate_date_range(date_from, date_to)
    return get_cached_or_compute(
        report_name="client_revenue",
        params={"date_from": date_from, "date_to": date_to, "limit": limit},
        schema_cls=ClientRevenueReport,
        compute_fn=lambda: get_client_revenue_report(db, date_from, date_to, limit),
        refresh=refresh,
    )


@router.get("/fleet-utilization", response_model=FleetUtilizationReport)
def fleet_utilization_report(
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    refresh: bool = Query(default=False, description="Игнорировать кэш Redis"),
    _: User = Depends(require_roles(*SHARED_REPORT_ROLES)),
    db: Session = Depends(get_db),
) -> FleetUtilizationReport:
    validate_date_range(date_from, date_to)
    return get_cached_or_compute(
        report_name="fleet_utilization",
        params={"date_from": date_from, "date_to": date_to},
        schema_cls=FleetUtilizationReport,
        compute_fn=lambda: get_fleet_utilization_report(db, date_from, date_to),
        refresh=refresh,
    )


@router.get("/fuel-analysis", response_model=FuelAnalysisReport)
def fuel_analysis_report(
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    refresh: bool = Query(default=False, description="Игнорировать кэш Redis"),
    _: User = Depends(require_roles(*TECHNICAL_REPORT_ROLES)),
    db: Session = Depends(get_db),
) -> FuelAnalysisReport:
    validate_date_range(date_from, date_to)
    return get_cached_or_compute(
        report_name="fuel_analysis",
        params={"date_from": date_from, "date_to": date_to},
        schema_cls=FuelAnalysisReport,
        compute_fn=lambda: get_fuel_analysis_report(db, date_from, date_to),
        refresh=refresh,
    )


@router.get("/maintenance-control", response_model=MaintenanceControlReport)
def maintenance_control_report(
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    status_filter: Optional[MaintenanceStatus] = Query(default=None, alias="status"),
    refresh: bool = Query(default=False, description="Игнорировать кэш Redis"),
    _: User = Depends(require_roles(*SHARED_REPORT_ROLES)),
    db: Session = Depends(get_db),
) -> MaintenanceControlReport:
    validate_date_range(date_from, date_to)
    return get_cached_or_compute(
        report_name="maintenance_control",
        params={
            "date_from": date_from,
            "date_to": date_to,
            "status": status_filter,
        },
        schema_cls=MaintenanceControlReport,
        compute_fn=lambda: get_maintenance_control_report(
            db, date_from, date_to, status_filter
        ),
        refresh=refresh,
    )


@router.get("/driver-performance", response_model=DriverPerformanceReport)
def driver_performance_report(
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = Query(default=50, ge=1, le=500),
    refresh: bool = Query(default=False, description="Игнорировать кэш Redis"),
    _: User = Depends(require_roles(*COMMERCIAL_REPORT_ROLES)),
    db: Session = Depends(get_db),
) -> DriverPerformanceReport:
    validate_date_range(date_from, date_to)
    return get_cached_or_compute(
        report_name="driver_performance",
        params={"date_from": date_from, "date_to": date_to, "limit": limit},
        schema_cls=DriverPerformanceReport,
        compute_fn=lambda: get_driver_performance_report(db, date_from, date_to, limit),
        refresh=refresh,
    )


@router.get("/{report_type}/export")
def export_report(
    report_type: ReportSlug,
    export_format: Literal["csv", "pdf"] = Query(default="csv", alias="format"),
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = Query(default=50, ge=1, le=500),
    status_filter: Optional[MaintenanceStatus] = Query(default=None, alias="status"),
    refresh: bool = Query(default=False, description="Игнорировать кэш Redis"),
    current_user: User = Depends(require_roles(*SHARED_REPORT_ROLES)),
    db: Session = Depends(get_db),
) -> Response:
    validate_date_range(date_from, date_to)
    allowed_roles = REPORT_ALLOWED_ROLES.get(report_type, ADMIN_ROLES)
    if current_user.role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Недостаточно прав для выгрузки выбранного отчёта",
        )

    if report_type == "client-revenue":
        report = get_cached_or_compute(
            "client_revenue",
            {"date_from": date_from, "date_to": date_to, "limit": limit},
            ClientRevenueReport,
            lambda: get_client_revenue_report(db, date_from, date_to, limit),
            refresh=refresh,
        )
        title, headers, rows, weights = client_revenue_table(report)
    elif report_type == "fleet-utilization":
        report = get_cached_or_compute(
            "fleet_utilization",
            {"date_from": date_from, "date_to": date_to},
            FleetUtilizationReport,
            lambda: get_fleet_utilization_report(db, date_from, date_to),
            refresh=refresh,
        )
        title, headers, rows, weights = fleet_utilization_table(report)
    elif report_type == "fuel-analysis":
        report = get_cached_or_compute(
            "fuel_analysis",
            {"date_from": date_from, "date_to": date_to},
            FuelAnalysisReport,
            lambda: get_fuel_analysis_report(db, date_from, date_to),
            refresh=refresh,
        )
        title, headers, rows, weights = fuel_analysis_table(report)
    elif report_type == "maintenance-control":
        report = get_cached_or_compute(
            "maintenance_control",
            {"date_from": date_from, "date_to": date_to, "status": status_filter},
            MaintenanceControlReport,
            lambda: get_maintenance_control_report(db, date_from, date_to, status_filter),
            refresh=refresh,
        )
        title, headers, rows, weights = maintenance_control_table(report)
    else:
        report = get_cached_or_compute(
            "driver_performance",
            {"date_from": date_from, "date_to": date_to, "limit": limit},
            DriverPerformanceReport,
            lambda: get_driver_performance_report(db, date_from, date_to, limit),
            refresh=refresh,
        )
        title, headers, rows, weights = driver_performance_table(report)

    stamp = report.generated_at.strftime("%Y%m%d_%H%M")
    filename = f"{report_type}_{stamp}.{export_format}"

    if export_format == "csv":
        content = build_csv_bytes(headers, rows)
        media_type = "text/csv; charset=utf-8"
    else:
        subtitle = format_period_subtitle(report)
        content = build_pdf_bytes(title, subtitle, headers, rows, col_weights=weights)
        media_type = "application/pdf"

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.delete("/cache", response_model=MessageResponse)
def clear_reports_cache(
    _: User = Depends(require_roles(*ADMIN_ROLES)),
) -> MessageResponse:
    deleted = cache_invalidate_prefix("reports")
    return MessageResponse(detail=f"Кэш отчётов очищен (удалено ключей: {deleted})")

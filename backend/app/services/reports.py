from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.reports import (
    ClientRevenueReport,
    ClientRevenueRow,
    DriverPerformanceReport,
    DriverPerformanceRow,
    FleetUtilizationReport,
    FleetUtilizationRow,
    FuelAnalysisReport,
    FuelAnalysisRow,
    MaintenanceControlReport,
    MaintenanceControlRow,
    MaintenanceStatus,
)

TWO_PLACES = Decimal("0.01")
STATUS_PRIORITY: dict[MaintenanceStatus, int] = {
    "overdue": 0,
    "soon": 1,
    "no_records": 2,
    "ok": 3,
}


def to_decimal(value: object) -> Decimal:
    return Decimal(str(value or 0)).quantize(TWO_PLACES)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def get_client_revenue_report(
    db: Session,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = 50,
) -> ClientRevenueReport:
    sql = text(
        """
        WITH req_agg AS (
            SELECT
                tr.client_id,
                COUNT(tr.id) AS requests_count
            FROM transport_requests tr
            WHERE (CAST(:date_from AS DATE) IS NULL OR tr.request_date >= CAST(:date_from AS DATE))
              AND (CAST(:date_to AS DATE) IS NULL OR tr.request_date <= CAST(:date_to AS DATE))
            GROUP BY tr.client_id
        ),
        cargo_agg AS (
            SELECT
                tr.client_id,
                COALESCE(SUM(cg.weight_kg), 0) AS total_weight_kg
            FROM cargos cg
            JOIN transport_requests tr ON tr.id = cg.request_id
            WHERE (CAST(:date_from AS DATE) IS NULL OR tr.request_date >= CAST(:date_from AS DATE))
              AND (CAST(:date_to AS DATE) IS NULL OR tr.request_date <= CAST(:date_to AS DATE))
            GROUP BY tr.client_id
        ),
        trip_agg AS (
            SELECT
                tr.client_id,
                COUNT(t.id) AS trips_count,
                COALESCE(SUM(t.total_cost), 0) AS total_revenue
            FROM trips t
            JOIN transport_requests tr ON tr.id = t.request_id
            WHERE (CAST(:date_from AS DATE) IS NULL OR t.departure_time::date >= CAST(:date_from AS DATE))
              AND (CAST(:date_to AS DATE) IS NULL OR t.departure_time::date <= CAST(:date_to AS DATE))
            GROUP BY tr.client_id
        )
        SELECT
            c.id AS client_id,
            c.name AS client_name,
            COALESCE(r.requests_count, 0) AS requests_count,
            COALESCE(t.trips_count, 0) AS trips_count,
            COALESCE(cg.total_weight_kg, 0) AS total_weight_kg,
            COALESCE(t.total_revenue, 0) AS total_revenue
        FROM clients c
        LEFT JOIN req_agg r ON r.client_id = c.id
        LEFT JOIN cargo_agg cg ON cg.client_id = c.id
        LEFT JOIN trip_agg t ON t.client_id = c.id
        ORDER BY total_revenue DESC, trips_count DESC, c.id ASC
        LIMIT :limit
        """
    )
    rows = db.execute(
        sql,
        {"date_from": date_from, "date_to": date_to, "limit": limit},
    ).mappings()

    items = [
        ClientRevenueRow(
            client_id=row["client_id"],
            client_name=row["client_name"],
            requests_count=int(row["requests_count"]),
            trips_count=int(row["trips_count"]),
            total_weight_kg=to_decimal(row["total_weight_kg"]),
            total_revenue=to_decimal(row["total_revenue"]),
        )
        for row in rows
    ]
    return ClientRevenueReport(
        generated_at=utc_now(),
        cached=False,
        date_from=date_from,
        date_to=date_to,
        items=items,
    )


def get_fleet_utilization_report(
    db: Session,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
) -> FleetUtilizationReport:
    sql = text(
        """
        WITH trip_wb AS (
            SELECT
                t.vehicle_id,
                COUNT(t.id) AS trips_count,
                COALESCE(
                    SUM(
                        CASE
                            WHEN w.odometer_end IS NOT NULL
                            THEN GREATEST(w.odometer_end - w.odometer_start, 0)
                            ELSE 0
                        END
                    ),
                    0
                ) AS waybill_distance_km,
                COALESCE(SUM(t.total_cost), 0) AS total_revenue
            FROM trips t
            LEFT JOIN waybills w ON w.trip_id = t.id
            WHERE (CAST(:date_from AS DATE) IS NULL OR t.departure_time::date >= CAST(:date_from AS DATE))
              AND (CAST(:date_to AS DATE) IS NULL OR t.departure_time::date <= CAST(:date_to AS DATE))
            GROUP BY t.vehicle_id
        )
        SELECT
            v.id AS vehicle_id,
            v.plate_number,
            vm.model_name,
            COALESCE(tw.trips_count, 0) AS trips_count,
            COALESCE(tw.waybill_distance_km, 0) AS waybill_distance_km,
            COALESCE(tw.total_revenue, 0) AS total_revenue,
            v.mileage AS current_mileage
        FROM vehicles v
        JOIN vehicle_models vm ON vm.id = v.model_id
        LEFT JOIN trip_wb tw ON tw.vehicle_id = v.id
        ORDER BY total_revenue DESC, waybill_distance_km DESC, v.id ASC
        """
    )
    rows = db.execute(sql, {"date_from": date_from, "date_to": date_to}).mappings()

    items = [
        FleetUtilizationRow(
            vehicle_id=row["vehicle_id"],
            plate_number=row["plate_number"],
            model_name=row["model_name"],
            trips_count=int(row["trips_count"]),
            waybill_distance_km=int(row["waybill_distance_km"]),
            total_revenue=to_decimal(row["total_revenue"]),
            current_mileage=int(row["current_mileage"]),
        )
        for row in rows
    ]
    return FleetUtilizationReport(
        generated_at=utc_now(),
        cached=False,
        date_from=date_from,
        date_to=date_to,
        items=items,
    )


def get_fuel_analysis_report(
    db: Session,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
) -> FuelAnalysisReport:
    sql = text(
        """
        WITH fuel_agg AS (
            SELECT
                f.vehicle_id,
                COALESCE(SUM(f.volume_liters), 0) AS total_liters,
                COALESCE(SUM(f.total_sum), 0) AS total_fuel_cost
            FROM fuelings f
            WHERE (CAST(:date_from AS DATE) IS NULL OR f.fueling_date::date >= CAST(:date_from AS DATE))
              AND (CAST(:date_to AS DATE) IS NULL OR f.fueling_date::date <= CAST(:date_to AS DATE))
            GROUP BY f.vehicle_id
        ),
        dist_agg AS (
            SELECT
                t.vehicle_id,
                COALESCE(
                    SUM(
                        CASE
                            WHEN w.odometer_end IS NOT NULL
                            THEN GREATEST(w.odometer_end - w.odometer_start, 0)
                            ELSE 0
                        END
                    ),
                    0
                ) AS distance_km
            FROM trips t
            JOIN waybills w ON w.trip_id = t.id
            WHERE (CAST(:date_from AS DATE) IS NULL OR t.departure_time::date >= CAST(:date_from AS DATE))
              AND (CAST(:date_to AS DATE) IS NULL OR t.departure_time::date <= CAST(:date_to AS DATE))
            GROUP BY t.vehicle_id
        )
        SELECT
            v.id AS vehicle_id,
            v.plate_number,
            vm.model_name,
            vm.base_fuel_consumption,
            COALESCE(fa.total_liters, 0) AS total_liters,
            COALESCE(fa.total_fuel_cost, 0) AS total_fuel_cost,
            COALESCE(da.distance_km, 0) AS distance_km
        FROM vehicles v
        JOIN vehicle_models vm ON vm.id = v.model_id
        LEFT JOIN fuel_agg fa ON fa.vehicle_id = v.id
        LEFT JOIN dist_agg da ON da.vehicle_id = v.id
        ORDER BY total_fuel_cost DESC, v.id ASC
        """
    )
    rows = db.execute(sql, {"date_from": date_from, "date_to": date_to}).mappings()

    items: list[FuelAnalysisRow] = []
    for row in rows:
        base_norm = to_decimal(row["base_fuel_consumption"])
        total_liters = to_decimal(row["total_liters"])
        total_cost = to_decimal(row["total_fuel_cost"])
        distance_km = int(row["distance_km"])

        actual: Optional[Decimal] = None
        deviation: Optional[Decimal] = None
        if distance_km > 0 and total_liters > 0:
            actual = (total_liters * Decimal("100") / Decimal(distance_km)).quantize(TWO_PLACES)
            deviation = (actual - base_norm).quantize(TWO_PLACES)

        items.append(
            FuelAnalysisRow(
                vehicle_id=row["vehicle_id"],
                plate_number=row["plate_number"],
                model_name=row["model_name"],
                base_fuel_consumption=base_norm,
                total_liters=total_liters,
                total_fuel_cost=total_cost,
                distance_km=distance_km,
                actual_consumption_per_100km=actual,
                deviation_per_100km=deviation,
            )
        )

    return FuelAnalysisReport(
        generated_at=utc_now(),
        cached=False,
        date_from=date_from,
        date_to=date_to,
        items=items,
    )


def classify_maintenance_status(
    km_since: Optional[int],
    days_since: Optional[int],
    interval_km: int,
    interval_days: int,
) -> MaintenanceStatus:
    if km_since is None or days_since is None:
        return "no_records"
    if km_since >= interval_km or days_since >= interval_days:
        return "overdue"
    if km_since >= int(interval_km * 0.85) or days_since >= int(interval_days * 0.85):
        return "soon"
    return "ok"


def get_maintenance_control_report(
    db: Session,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    status_filter: Optional[MaintenanceStatus] = None,
) -> MaintenanceControlReport:
    sql = text(
        """
        WITH last_service AS (
            SELECT DISTINCT ON (m.vehicle_id)
                m.vehicle_id,
                m.service_date AS last_service_date,
                m.mileage_at_service AS last_service_mileage
            FROM maintenance m
            ORDER BY m.vehicle_id, m.service_date DESC, m.id DESC
        ),
        period_costs AS (
            SELECT
                m.vehicle_id,
                COUNT(m.id) AS records_count,
                COALESCE(SUM(m.cost), 0) AS total_maintenance_cost
            FROM maintenance m
            WHERE (CAST(:date_from AS DATE) IS NULL OR m.service_date >= CAST(:date_from AS DATE))
              AND (CAST(:date_to AS DATE) IS NULL OR m.service_date <= CAST(:date_to AS DATE))
            GROUP BY m.vehicle_id
        )
        SELECT
            v.id AS vehicle_id,
            v.plate_number,
            vm.model_name,
            v.mileage AS current_mileage,
            ls.last_service_date,
            ls.last_service_mileage,
            vm.service_interval_km,
            vm.service_interval_days,
            COALESCE(pc.records_count, 0) AS records_count,
            COALESCE(pc.total_maintenance_cost, 0) AS total_maintenance_cost
        FROM vehicles v
        JOIN vehicle_models vm ON vm.id = v.model_id
        LEFT JOIN last_service ls ON ls.vehicle_id = v.id
        LEFT JOIN period_costs pc ON pc.vehicle_id = v.id
        ORDER BY v.id ASC
        """
    )
    rows = db.execute(sql, {"date_from": date_from, "date_to": date_to}).mappings()
    today = date.today()

    items: list[MaintenanceControlRow] = []
    for row in rows:
        last_date: Optional[date] = row["last_service_date"]
        last_mileage: Optional[int] = row["last_service_mileage"]
        current_mileage = int(row["current_mileage"])
        interval_km = int(row["service_interval_km"])
        interval_days = int(row["service_interval_days"])

        km_since: Optional[int] = None
        days_since: Optional[int] = None
        if last_date is not None and last_mileage is not None:
            km_since = max(current_mileage - int(last_mileage), 0)
            days_since = max((today - last_date).days, 0)

        maint_status = classify_maintenance_status(
            km_since, days_since, interval_km, interval_days
        )
        if status_filter is not None and maint_status != status_filter:
            continue

        items.append(
            MaintenanceControlRow(
                vehicle_id=row["vehicle_id"],
                plate_number=row["plate_number"],
                model_name=row["model_name"],
                current_mileage=current_mileage,
                last_service_date=last_date,
                last_service_mileage=int(last_mileage) if last_mileage is not None else None,
                km_since_service=km_since,
                days_since_service=days_since,
                service_interval_km=interval_km,
                service_interval_days=interval_days,
                maintenance_status=maint_status,
                records_count=int(row["records_count"]),
                total_maintenance_cost=to_decimal(row["total_maintenance_cost"]),
            )
        )

    items.sort(
        key=lambda item: (
            STATUS_PRIORITY[item.maintenance_status],
            -(item.km_since_service or 0),
            item.vehicle_id,
        )
    )
    return MaintenanceControlReport(
        generated_at=utc_now(),
        cached=False,
        date_from=date_from,
        date_to=date_to,
        items=items,
    )


def get_driver_performance_report(
    db: Session,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = 50,
) -> DriverPerformanceReport:
    sql = text(
        """
        WITH trip_agg AS (
            SELECT
                t.driver_id,
                COUNT(t.id) AS trips_count,
                COALESCE(SUM(r.total_distance_km), 0) AS total_distance_km,
                COALESCE(SUM(t.total_cost), 0) AS total_revenue,
                COALESCE(AVG(t.total_cost), 0) AS avg_trip_cost
            FROM trips t
            JOIN routes r ON r.id = t.route_id
            WHERE (CAST(:date_from AS DATE) IS NULL OR t.departure_time::date >= CAST(:date_from AS DATE))
              AND (CAST(:date_to AS DATE) IS NULL OR t.departure_time::date <= CAST(:date_to AS DATE))
            GROUP BY t.driver_id
        )
        SELECT
            d.id AS driver_id,
            d.full_name,
            d.experience_years,
            COALESCE(ta.trips_count, 0) AS trips_count,
            COALESCE(ta.total_distance_km, 0) AS total_distance_km,
            COALESCE(ta.total_revenue, 0) AS total_revenue,
            COALESCE(ta.avg_trip_cost, 0) AS avg_trip_cost
        FROM drivers d
        LEFT JOIN trip_agg ta ON ta.driver_id = d.id
        ORDER BY total_revenue DESC, trips_count DESC, d.id ASC
        LIMIT :limit
        """
    )
    rows = db.execute(
        sql,
        {"date_from": date_from, "date_to": date_to, "limit": limit},
    ).mappings()

    items = [
        DriverPerformanceRow(
            driver_id=row["driver_id"],
            full_name=row["full_name"],
            experience_years=int(row["experience_years"]),
            trips_count=int(row["trips_count"]),
            total_distance_km=to_decimal(row["total_distance_km"]),
            total_revenue=to_decimal(row["total_revenue"]),
            avg_trip_cost=to_decimal(row["avg_trip_cost"]),
        )
        for row in rows
    ]
    return DriverPerformanceReport(
        generated_at=utc_now(),
        cached=False,
        date_from=date_from,
        date_to=date_to,
        items=items,
    )

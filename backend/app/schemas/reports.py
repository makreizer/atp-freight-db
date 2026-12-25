from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel

MaintenanceStatus = Literal["ok", "soon", "overdue", "no_records"]


class ReportMeta(BaseModel):
    generated_at: datetime
    cached: bool = False
    date_from: Optional[date] = None
    date_to: Optional[date] = None


# 1. Выручка и объём перевозок по клиентам
class ClientRevenueRow(BaseModel):
    client_id: int
    client_name: str
    requests_count: int
    trips_count: int
    total_weight_kg: Decimal
    total_revenue: Decimal


class ClientRevenueReport(ReportMeta):
    items: list[ClientRevenueRow]


# 2. Загрузка автопарка и пробег по путевым листам
class FleetUtilizationRow(BaseModel):
    vehicle_id: int
    plate_number: str
    model_name: str
    trips_count: int
    waybill_distance_km: int
    total_revenue: Decimal
    current_mileage: int


class FleetUtilizationReport(ReportMeta):
    items: list[FleetUtilizationRow]


# 3. Расход топлива и отклонения от базовой нормы модели
class FuelAnalysisRow(BaseModel):
    vehicle_id: int
    plate_number: str
    model_name: str
    base_fuel_consumption: Decimal
    total_liters: Decimal
    total_fuel_cost: Decimal
    distance_km: int
    actual_consumption_per_100km: Optional[Decimal]
    deviation_per_100km: Optional[Decimal]


class FuelAnalysisReport(ReportMeta):
    items: list[FuelAnalysisRow]


# 4. Контроль сроков и затрат на техническое обслуживание
class MaintenanceControlRow(BaseModel):
    vehicle_id: int
    plate_number: str
    model_name: str
    current_mileage: int
    last_service_date: Optional[date]
    last_service_mileage: Optional[int]
    km_since_service: Optional[int]
    days_since_service: Optional[int]
    service_interval_km: int
    service_interval_days: int
    maintenance_status: MaintenanceStatus
    records_count: int
    total_maintenance_cost: Decimal


class MaintenanceControlReport(ReportMeta):
    items: list[MaintenanceControlRow]


# 5. Эффективность работы водителей
class DriverPerformanceRow(BaseModel):
    driver_id: int
    full_name: str
    experience_years: int
    trips_count: int
    total_distance_km: Decimal
    total_revenue: Decimal
    avg_trip_cost: Decimal


class DriverPerformanceReport(ReportMeta):
    items: list[DriverPerformanceRow]

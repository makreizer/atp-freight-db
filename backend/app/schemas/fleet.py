from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


# --- Модели транспортных средств ---


class VehicleModelCreate(BaseModel):
    model_name: str = Field(min_length=2, max_length=150)
    capacity_kg: int = Field(gt=0)
    base_fuel_consumption: Decimal = Field(gt=0, max_digits=5, decimal_places=2)
    service_interval_km: int = Field(default=15000, gt=0)
    service_interval_days: int = Field(default=180, gt=0)


class VehicleModelUpdate(BaseModel):
    model_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    capacity_kg: Optional[int] = Field(default=None, gt=0)
    base_fuel_consumption: Optional[Decimal] = Field(
        default=None, gt=0, max_digits=5, decimal_places=2
    )
    service_interval_km: Optional[int] = Field(default=None, gt=0)
    service_interval_days: Optional[int] = Field(default=None, gt=0)


class VehicleModelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    model_name: str
    capacity_kg: int
    base_fuel_consumption: Decimal
    service_interval_km: int
    service_interval_days: int


# --- Транспортные средства ---


class VehicleCreate(BaseModel):
    model_id: int = Field(gt=0)
    plate_number: str = Field(min_length=4, max_length=20)
    mileage: int = Field(default=0, ge=0)


class VehicleUpdate(BaseModel):
    model_id: Optional[int] = Field(default=None, gt=0)
    plate_number: Optional[str] = Field(default=None, min_length=4, max_length=20)
    mileage: Optional[int] = Field(default=None, ge=0)


class VehicleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    model_id: int
    plate_number: str
    mileage: int
    model: Optional[VehicleModelOut] = None


# --- Категории ВУ и водители ---


class LicenseCategoryCreate(BaseModel):
    category_name: str = Field(min_length=1, max_length=10)


class LicenseCategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_name: str


class DriverCategoryAssign(BaseModel):
    category_id: int = Field(gt=0)
    issue_date: date

    @field_validator("issue_date")
    @classmethod
    def check_issue_date(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("Дата выдачи категории не может быть в будущем")
        return value


class DriverCategoryOut(BaseModel):
    category_id: int
    category_name: str
    issue_date: date


class DriverCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    experience_years: int = Field(default=0, ge=0, le=70)
    categories: list[DriverCategoryAssign] = Field(default_factory=list)


class DriverUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    experience_years: Optional[int] = Field(default=None, ge=0, le=70)


class DriverOut(BaseModel):
    id: int
    full_name: str
    experience_years: int
    categories: list[DriverCategoryOut] = Field(default_factory=list)


# --- Техническое обслуживание ---


class MaintenanceCreate(BaseModel):
    vehicle_id: int = Field(gt=0)
    service_date: date
    mileage_at_service: int = Field(ge=0)
    description: str = Field(min_length=2)
    cost: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class MaintenanceUpdate(BaseModel):
    service_date: Optional[date] = None
    mileage_at_service: Optional[int] = Field(default=None, ge=0)
    description: Optional[str] = Field(default=None, min_length=2)
    cost: Optional[Decimal] = Field(default=None, ge=0, max_digits=12, decimal_places=2)


class MaintenanceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    vehicle_id: int
    service_date: date
    mileage_at_service: int
    description: str
    cost: Decimal


# --- Заправки ---


class FuelingCreate(BaseModel):
    vehicle_id: int = Field(gt=0)
    trip_id: Optional[int] = Field(default=None, gt=0)
    fueling_date: datetime
    odometer_km: int = Field(ge=0)
    volume_liters: Decimal = Field(gt=0, max_digits=7, decimal_places=2)
    total_sum: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class FuelingUpdate(BaseModel):
    trip_id: Optional[int] = Field(default=None, gt=0)
    fueling_date: Optional[datetime] = None
    odometer_km: Optional[int] = Field(default=None, ge=0)
    volume_liters: Optional[Decimal] = Field(
        default=None, gt=0, max_digits=7, decimal_places=2
    )
    total_sum: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=12, decimal_places=2
    )


class FuelingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    vehicle_id: int
    trip_id: Optional[int]
    fueling_date: datetime
    odometer_km: int
    volume_liters: Decimal
    total_sum: Decimal

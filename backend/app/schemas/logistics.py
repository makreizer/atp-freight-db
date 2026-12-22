from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

RequestStatus = Literal["new", "confirmed", "in_progress", "completed", "cancelled"]


# --- Клиенты ---


class ClientCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    contact_person: str = Field(min_length=2, max_length=150)
    phone: str = Field(min_length=5, max_length=30)


class ClientUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    contact_person: Optional[str] = Field(default=None, min_length=2, max_length=150)
    phone: Optional[str] = Field(default=None, min_length=5, max_length=30)


class ClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    contact_person: str
    phone: str


# --- Тарифы ---


class TariffCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    price_per_km: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    price_per_kg: Decimal = Field(ge=0, max_digits=10, decimal_places=2)


class TariffUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    price_per_km: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=10, decimal_places=2
    )
    price_per_kg: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=10, decimal_places=2
    )


class TariffOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    price_per_km: Decimal
    price_per_kg: Decimal


# --- Маршруты и пункты маршрута ---


class RoutePointIn(BaseModel):
    order_number: int = Field(gt=0, le=32767)
    point_name: str = Field(min_length=2, max_length=200)


class RoutePointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_number: int
    point_name: str


class RouteCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    total_distance_km: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    points: list[RoutePointIn] = Field(default_factory=list)


class RouteUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    total_distance_km: Optional[Decimal] = Field(
        default=None, gt=0, max_digits=10, decimal_places=2
    )
    points: Optional[list[RoutePointIn]] = None


class RouteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    total_distance_km: Decimal
    points: list[RoutePointOut] = Field(default_factory=list)


# --- Заявки на перевозку и грузы ---


class CargoIn(BaseModel):
    description: str = Field(min_length=2)
    weight_kg: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    volume_m3: Decimal = Field(gt=0, max_digits=10, decimal_places=2)


class CargoCreate(CargoIn):
    request_id: int = Field(gt=0)


class CargoUpdate(BaseModel):
    description: Optional[str] = Field(default=None, min_length=2)
    weight_kg: Optional[Decimal] = Field(
        default=None, gt=0, max_digits=10, decimal_places=2
    )
    volume_m3: Optional[Decimal] = Field(
        default=None, gt=0, max_digits=10, decimal_places=2
    )


class CargoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    request_id: int
    description: str
    weight_kg: Decimal
    volume_m3: Decimal


class TransportRequestCreate(BaseModel):
    client_id: int = Field(gt=0)
    request_date: Optional[date] = None
    status: RequestStatus = "new"
    cargos: list[CargoIn] = Field(default_factory=list)


class TransportRequestUpdate(BaseModel):
    request_date: Optional[date] = None
    status: Optional[RequestStatus] = None


class TransportRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_id: int
    request_date: date
    status: RequestStatus
    client: Optional[ClientOut] = None
    cargos: list[CargoOut] = Field(default_factory=list)


# --- Рейсы и путевые листы ---


class TripCreate(BaseModel):
    request_id: int = Field(gt=0)
    vehicle_id: int = Field(gt=0)
    driver_id: int = Field(gt=0)
    route_id: int = Field(gt=0)
    tariff_id: int = Field(gt=0)
    departure_time: datetime
    arrival_time: Optional[datetime] = None
    total_cost: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=12, decimal_places=2
    )

    @model_validator(mode="after")
    def validate_times(self) -> "TripCreate":
        if self.arrival_time is not None:
            if (self.departure_time.tzinfo is None) != (self.arrival_time.tzinfo is None):
                raise ValueError(
                    "Время отправления и прибытия должны быть в одном формате часового пояса"
                )
            if self.arrival_time < self.departure_time:
                raise ValueError("Время прибытия не может быть раньше времени отправления")
        return self


class TripUpdate(BaseModel):
    vehicle_id: Optional[int] = Field(default=None, gt=0)
    driver_id: Optional[int] = Field(default=None, gt=0)
    route_id: Optional[int] = Field(default=None, gt=0)
    tariff_id: Optional[int] = Field(default=None, gt=0)
    departure_time: Optional[datetime] = None
    arrival_time: Optional[datetime] = None
    total_cost: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=12, decimal_places=2
    )


class TripOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    request_id: int
    vehicle_id: int
    driver_id: int
    route_id: int
    tariff_id: int
    departure_time: datetime
    arrival_time: Optional[datetime]
    total_cost: Decimal


class WaybillCreate(BaseModel):
    trip_id: int = Field(gt=0)
    waybill_number: str = Field(min_length=2, max_length=50)
    issue_date: Optional[date] = None
    odometer_start: int = Field(ge=0)
    odometer_end: Optional[int] = Field(default=None, ge=0)
    fuel_start_liters: Decimal = Field(ge=0, max_digits=7, decimal_places=2)
    fuel_end_liters: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=7, decimal_places=2
    )

    @model_validator(mode="after")
    def validate_odometer(self) -> "WaybillCreate":
        if self.odometer_end is not None and self.odometer_end < self.odometer_start:
            raise ValueError("Конечный пробег не может быть меньше начального")
        return self


class WaybillUpdate(BaseModel):
    waybill_number: Optional[str] = Field(default=None, min_length=2, max_length=50)
    issue_date: Optional[date] = None
    odometer_start: Optional[int] = Field(default=None, ge=0)
    odometer_end: Optional[int] = Field(default=None, ge=0)
    fuel_start_liters: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=7, decimal_places=2
    )
    fuel_end_liters: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=7, decimal_places=2
    )


class WaybillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trip_id: int
    waybill_number: str
    issue_date: date
    odometer_start: int
    odometer_end: Optional[int]
    fuel_start_liters: Decimal
    fuel_end_liters: Optional[Decimal]

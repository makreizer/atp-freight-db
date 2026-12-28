from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Client(Base):
    __tablename__ = "clients"
    __table_args__ = (
        CheckConstraint(
            "tier IN ('standard', 'regular', 'vip')",
            name="chk_client_tier",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_person: Mapped[str] = mapped_column(String(150), nullable=False)
    phone: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    tier: Mapped[str] = mapped_column(
        String(20), default="standard", server_default=text("'standard'"), nullable=False
    )

    requests: Mapped[list[TransportRequest]] = relationship(back_populates="client")


class TransportRequest(Base):
    __tablename__ = "transport_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('new', 'confirmed', 'in_progress', 'completed', 'cancelled')",
            name="chk_request_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    client_id: Mapped[int] = mapped_column(
        ForeignKey("clients.id", ondelete="RESTRICT"), nullable=False
    )
    request_date: Mapped[date] = mapped_column(
        Date, server_default=func.current_date(), nullable=False
    )
    status: Mapped[str] = mapped_column(String(30), default="new", nullable=False)

    client: Mapped[Client] = relationship(back_populates="requests")
    cargos: Mapped[list[Cargo]] = relationship(
        back_populates="request", cascade="all, delete-orphan"
    )
    trips: Mapped[list[Trip]] = relationship(back_populates="request")


class Cargo(Base):
    __tablename__ = "cargos"
    __table_args__ = (
        CheckConstraint("weight_kg > 0", name="chk_cargo_weight"),
        CheckConstraint("volume_m3 > 0", name="chk_cargo_volume"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("transport_requests.id", ondelete="CASCADE"), nullable=False
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    weight_kg: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    volume_m3: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    request: Mapped[TransportRequest] = relationship(back_populates="cargos")


class Tariff(Base):
    __tablename__ = "tariffs"
    __table_args__ = (
        CheckConstraint("price_per_km >= 0", name="chk_tariff_km"),
        CheckConstraint("price_per_kg >= 0", name="chk_tariff_kg"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    price_per_km: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    price_per_kg: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    trips: Mapped[list[Trip]] = relationship(back_populates="tariff")


class Route(Base):
    __tablename__ = "routes"
    __table_args__ = (
        CheckConstraint("total_distance_km > 0", name="chk_route_distance"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    total_distance_km: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    points: Mapped[list[RoutePoint]] = relationship(
        back_populates="route", cascade="all, delete-orphan"
    )
    trips: Mapped[list[Trip]] = relationship(back_populates="route")


class RoutePoint(Base):
    __tablename__ = "route_points"
    __table_args__ = (
        CheckConstraint("order_number > 0", name="chk_rp_order"),
        UniqueConstraint("route_id", "order_number", name="uq_route_point_order"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    route_id: Mapped[int] = mapped_column(
        ForeignKey("routes.id", ondelete="CASCADE"), nullable=False
    )
    order_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    point_name: Mapped[str] = mapped_column(String(200), nullable=False)

    route: Mapped[Route] = relationship(back_populates="points")


class Trip(Base):
    __tablename__ = "trips"
    __table_args__ = (
        CheckConstraint("total_cost >= 0", name="chk_trip_cost"),
        CheckConstraint(
            "arrival_time IS NULL OR arrival_time >= departure_time",
            name="chk_trip_times",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("transport_requests.id", ondelete="RESTRICT"), nullable=False
    )
    vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("vehicles.id", ondelete="RESTRICT"), nullable=False
    )
    driver_id: Mapped[int] = mapped_column(
        ForeignKey("drivers.id", ondelete="RESTRICT"), nullable=False
    )
    route_id: Mapped[int] = mapped_column(
        ForeignKey("routes.id", ondelete="RESTRICT"), nullable=False
    )
    tariff_id: Mapped[int] = mapped_column(
        ForeignKey("tariffs.id", ondelete="RESTRICT"), nullable=False
    )
    departure_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    arrival_time: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    total_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    request: Mapped[TransportRequest] = relationship(back_populates="trips")
    vehicle: Mapped["Vehicle"] = relationship(back_populates="trips")
    driver: Mapped["Driver"] = relationship(back_populates="trips")
    route: Mapped[Route] = relationship(back_populates="trips")
    tariff: Mapped[Tariff] = relationship(back_populates="trips")
    waybill: Mapped[Optional[Waybill]] = relationship(
        back_populates="trip", uselist=False, cascade="all, delete-orphan"
    )
    fuelings: Mapped[list["Fueling"]] = relationship(back_populates="trip")


class Waybill(Base):
    __tablename__ = "waybills"
    __table_args__ = (
        CheckConstraint("odometer_start >= 0", name="chk_wb_odo_start"),
        CheckConstraint("fuel_start_liters >= 0", name="chk_wb_fuel_start"),
        CheckConstraint(
            "odometer_end IS NULL OR odometer_end >= odometer_start",
            name="chk_waybill_odometer",
        ),
        CheckConstraint(
            "fuel_end_liters IS NULL OR fuel_end_liters >= 0",
            name="chk_waybill_fuel_end",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    trip_id: Mapped[int] = mapped_column(
        ForeignKey("trips.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    waybill_number: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    issue_date: Mapped[date] = mapped_column(
        Date, server_default=func.current_date(), nullable=False
    )
    odometer_start: Mapped[int] = mapped_column(Integer, nullable=False)
    odometer_end: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fuel_start_liters: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    fuel_end_liters: Mapped[Optional[Decimal]] = mapped_column(Numeric(7, 2), nullable=True)

    trip: Mapped[Trip] = relationship(back_populates="waybill")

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
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class VehicleModel(Base):
    __tablename__ = "vehicle_models"
    __table_args__ = (
        CheckConstraint("capacity_kg > 0", name="chk_vm_capacity"),
        CheckConstraint("base_fuel_consumption > 0", name="chk_vm_fuel"),
        CheckConstraint("service_interval_km > 0", name="chk_vm_interval_km"),
        CheckConstraint("service_interval_days > 0", name="chk_vm_interval_days"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    model_name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    capacity_kg: Mapped[int] = mapped_column(Integer, nullable=False)
    base_fuel_consumption: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    service_interval_km: Mapped[int] = mapped_column(Integer, default=15000, nullable=False)
    service_interval_days: Mapped[int] = mapped_column(Integer, default=180, nullable=False)

    vehicles: Mapped[list[Vehicle]] = relationship(back_populates="model")


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (CheckConstraint("mileage >= 0", name="chk_vehicle_mileage"),)

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    model_id: Mapped[int] = mapped_column(
        ForeignKey("vehicle_models.id", ondelete="RESTRICT"), nullable=False
    )
    plate_number: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    mileage: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    model: Mapped[VehicleModel] = relationship(back_populates="vehicles")
    trips: Mapped[list["Trip"]] = relationship(back_populates="vehicle")
    maintenance_records: Mapped[list[Maintenance]] = relationship(
        back_populates="vehicle", cascade="all, delete-orphan"
    )
    fuelings: Mapped[list[Fueling]] = relationship(
        back_populates="vehicle", cascade="all, delete-orphan"
    )


class Driver(Base):
    __tablename__ = "drivers"
    __table_args__ = (
        CheckConstraint(
            "experience_years >= 0 AND experience_years <= 70",
            name="chk_driver_exp",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    experience_years: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)

    category_links: Mapped[list[DriverCategory]] = relationship(
        back_populates="driver", cascade="all, delete-orphan"
    )
    trips: Mapped[list["Trip"]] = relationship(back_populates="driver")


class LicenseCategory(Base):
    __tablename__ = "license_categories"

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    category_name: Mapped[str] = mapped_column(String(10), unique=True, nullable=False)

    driver_links: Mapped[list[DriverCategory]] = relationship(back_populates="category")


class DriverCategory(Base):
    __tablename__ = "driver_categories"
    __table_args__ = (
        CheckConstraint("issue_date <= CURRENT_DATE", name="chk_dc_issue_date"),
    )

    driver_id: Mapped[int] = mapped_column(
        ForeignKey("drivers.id", ondelete="CASCADE"), primary_key=True
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("license_categories.id", ondelete="RESTRICT"), primary_key=True
    )
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)

    driver: Mapped[Driver] = relationship(back_populates="category_links")
    category: Mapped[LicenseCategory] = relationship(back_populates="driver_links")


class Maintenance(Base):
    __tablename__ = "maintenance"
    __table_args__ = (
        CheckConstraint("mileage_at_service >= 0", name="chk_maint_mileage"),
        CheckConstraint("cost >= 0", name="chk_maint_cost"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False
    )
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    mileage_at_service: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    vehicle: Mapped[Vehicle] = relationship(back_populates="maintenance_records")


class Fueling(Base):
    __tablename__ = "fuelings"
    __table_args__ = (
        CheckConstraint("odometer_km >= 0", name="chk_fuel_odometer"),
        CheckConstraint("volume_liters > 0", name="chk_fuel_volume"),
        CheckConstraint("total_sum >= 0", name="chk_fuel_sum"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=True), primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False
    )
    trip_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("trips.id", ondelete="SET NULL"), nullable=True
    )
    fueling_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    odometer_km: Mapped[int] = mapped_column(Integer, nullable=False)
    volume_liters: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    total_sum: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    vehicle: Mapped[Vehicle] = relationship(back_populates="fuelings")
    trip: Mapped[Optional["Trip"]] = relationship(back_populates="fuelings")

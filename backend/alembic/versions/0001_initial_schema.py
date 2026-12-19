"""initial schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-20 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "clients",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("contact_person", sa.String(length=150), nullable=False),
        sa.Column("phone", sa.String(length=30), nullable=False, unique=True),
    )

    op.create_table(
        "transport_requests",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column(
            "client_id",
            sa.Integer(),
            sa.ForeignKey("clients.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "request_date",
            sa.Date(),
            server_default=sa.text("CURRENT_DATE"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default=sa.text("'new'"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('new', 'confirmed', 'in_progress', 'completed', 'cancelled')",
            name="chk_request_status",
        ),
    )

    op.create_table(
        "cargos",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column(
            "request_id",
            sa.Integer(),
            sa.ForeignKey("transport_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("weight_kg", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("volume_m3", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.CheckConstraint("weight_kg > 0", name="chk_cargo_weight"),
        sa.CheckConstraint("volume_m3 > 0", name="chk_cargo_volume"),
    )

    op.create_table(
        "tariffs",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False, unique=True),
        sa.Column("price_per_km", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("price_per_kg", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.CheckConstraint("price_per_km >= 0", name="chk_tariff_km"),
        sa.CheckConstraint("price_per_kg >= 0", name="chk_tariff_kg"),
    )

    op.create_table(
        "routes",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False, unique=True),
        sa.Column("total_distance_km", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.CheckConstraint("total_distance_km > 0", name="chk_route_distance"),
    )

    op.create_table(
        "route_points",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column(
            "route_id",
            sa.Integer(),
            sa.ForeignKey("routes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("order_number", sa.SmallInteger(), nullable=False),
        sa.Column("point_name", sa.String(length=200), nullable=False),
        sa.CheckConstraint("order_number > 0", name="chk_rp_order"),
        sa.UniqueConstraint("route_id", "order_number", name="uq_route_point_order"),
    )

    op.create_table(
        "vehicle_models",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("model_name", sa.String(length=150), nullable=False, unique=True),
        sa.Column("capacity_kg", sa.Integer(), nullable=False),
        sa.Column("base_fuel_consumption", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column(
            "service_interval_km",
            sa.Integer(),
            server_default=sa.text("15000"),
            nullable=False,
        ),
        sa.Column(
            "service_interval_days",
            sa.Integer(),
            server_default=sa.text("180"),
            nullable=False,
        ),
        sa.CheckConstraint("capacity_kg > 0", name="chk_vm_capacity"),
        sa.CheckConstraint("base_fuel_consumption > 0", name="chk_vm_fuel"),
        sa.CheckConstraint("service_interval_km > 0", name="chk_vm_interval_km"),
        sa.CheckConstraint("service_interval_days > 0", name="chk_vm_interval_days"),
    )

    op.create_table(
        "vehicles",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column(
            "model_id",
            sa.Integer(),
            sa.ForeignKey("vehicle_models.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("plate_number", sa.String(length=20), nullable=False, unique=True),
        sa.Column("mileage", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.CheckConstraint("mileage >= 0", name="chk_vehicle_mileage"),
    )

    op.create_table(
        "drivers",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column(
            "experience_years",
            sa.SmallInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "experience_years >= 0 AND experience_years <= 70",
            name="chk_driver_exp",
        ),
    )

    op.create_table(
        "license_categories",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("category_name", sa.String(length=10), nullable=False, unique=True),
    )

    op.create_table(
        "driver_categories",
        sa.Column(
            "driver_id",
            sa.Integer(),
            sa.ForeignKey("drivers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "category_id",
            sa.Integer(),
            sa.ForeignKey("license_categories.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.CheckConstraint("issue_date <= CURRENT_DATE", name="chk_dc_issue_date"),
    )

    op.create_table(
        "trips",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column(
            "request_id",
            sa.Integer(),
            sa.ForeignKey("transport_requests.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "vehicle_id",
            sa.Integer(),
            sa.ForeignKey("vehicles.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "driver_id",
            sa.Integer(),
            sa.ForeignKey("drivers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "route_id",
            sa.Integer(),
            sa.ForeignKey("routes.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "tariff_id",
            sa.Integer(),
            sa.ForeignKey("tariffs.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("departure_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("arrival_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("total_cost", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.CheckConstraint("total_cost >= 0", name="chk_trip_cost"),
        sa.CheckConstraint(
            "arrival_time IS NULL OR arrival_time >= departure_time",
            name="chk_trip_times",
        ),
    )

    op.create_table(
        "waybills",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column(
            "trip_id",
            sa.Integer(),
            sa.ForeignKey("trips.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("waybill_number", sa.String(length=50), nullable=False, unique=True),
        sa.Column(
            "issue_date",
            sa.Date(),
            server_default=sa.text("CURRENT_DATE"),
            nullable=False,
        ),
        sa.Column("odometer_start", sa.Integer(), nullable=False),
        sa.Column("odometer_end", sa.Integer(), nullable=True),
        sa.Column("fuel_start_liters", sa.Numeric(precision=7, scale=2), nullable=False),
        sa.Column("fuel_end_liters", sa.Numeric(precision=7, scale=2), nullable=True),
        sa.CheckConstraint("odometer_start >= 0", name="chk_wb_odo_start"),
        sa.CheckConstraint("fuel_start_liters >= 0", name="chk_wb_fuel_start"),
        sa.CheckConstraint(
            "odometer_end IS NULL OR odometer_end >= odometer_start",
            name="chk_waybill_odometer",
        ),
        sa.CheckConstraint(
            "fuel_end_liters IS NULL OR fuel_end_liters >= 0",
            name="chk_waybill_fuel_end",
        ),
    )

    op.create_table(
        "maintenance",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column(
            "vehicle_id",
            sa.Integer(),
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("service_date", sa.Date(), nullable=False),
        sa.Column("mileage_at_service", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("cost", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.CheckConstraint("mileage_at_service >= 0", name="chk_maint_mileage"),
        sa.CheckConstraint("cost >= 0", name="chk_maint_cost"),
    )

    op.create_table(
        "fuelings",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column(
            "vehicle_id",
            sa.Integer(),
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "trip_id",
            sa.Integer(),
            sa.ForeignKey("trips.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("fueling_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("odometer_km", sa.Integer(), nullable=False),
        sa.Column("volume_liters", sa.Numeric(precision=7, scale=2), nullable=False),
        sa.Column("total_sum", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.CheckConstraint("odometer_km >= 0", name="chk_fuel_odometer"),
        sa.CheckConstraint("volume_liters > 0", name="chk_fuel_volume"),
        sa.CheckConstraint("total_sum >= 0", name="chk_fuel_sum"),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True),
        sa.Column("username", sa.String(length=64), nullable=False, unique=True),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "token_version",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('admin', 'dispatcher', 'mechanic')",
            name="chk_user_role",
        ),
        sa.CheckConstraint("token_version >= 1", name="chk_user_token_version"),
    )

    op.create_index("idx_transport_requests_client_id", "transport_requests", ["client_id"])
    op.create_index(
        "idx_transport_requests_status_date",
        "transport_requests",
        ["status", "request_date"],
    )
    op.create_index("idx_cargos_request_id", "cargos", ["request_id"])
    op.create_index("idx_route_points_route_id", "route_points", ["route_id"])
    op.create_index("idx_vehicles_model_id", "vehicles", ["model_id"])
    op.create_index("idx_driver_categories_category_id", "driver_categories", ["category_id"])
    op.create_index("idx_trips_request_id", "trips", ["request_id"])
    op.create_index("idx_trips_vehicle_id", "trips", ["vehicle_id"])
    op.create_index("idx_trips_driver_id", "trips", ["driver_id"])
    op.create_index("idx_trips_route_id", "trips", ["route_id"])
    op.create_index("idx_trips_tariff_id", "trips", ["tariff_id"])
    op.create_index("idx_trips_departure_time", "trips", ["departure_time"])
    op.execute(
        "CREATE INDEX idx_maintenance_vehicle_date ON maintenance (vehicle_id, service_date DESC)"
    )
    op.execute(
        "CREATE INDEX idx_fuelings_vehicle_date ON fuelings (vehicle_id, fueling_date DESC)"
    )
    op.create_index("idx_fuelings_trip_id", "fuelings", ["trip_id"])


def downgrade() -> None:
    op.drop_table("users")
    op.drop_table("fuelings")
    op.drop_table("maintenance")
    op.drop_table("waybills")
    op.drop_table("trips")
    op.drop_table("driver_categories")
    op.drop_table("license_categories")
    op.drop_table("drivers")
    op.drop_table("vehicles")
    op.drop_table("vehicle_models")
    op.drop_table("route_points")
    op.drop_table("routes")
    op.drop_table("tariffs")
    op.drop_table("cargos")
    op.drop_table("transport_requests")
    op.drop_table("clients")

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import os
from pathlib import Path
import random
import sys

from faker import Faker
from sqlalchemy import func, select
from sqlalchemy.orm import Session

ROOT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.database import SessionLocal
from app.models import (
    Cargo,
    Client,
    Driver,
    DriverCategory,
    Fueling,
    LicenseCategory,
    Maintenance,
    Route,
    RoutePoint,
    Tariff,
    TransportRequest,
    Trip,
    User,
    Vehicle,
    VehicleModel,
    Waybill,
)
from app.security import hash_password

fake = Faker("ru_RU")
STATUSES = ("new", "confirmed", "in_progress", "completed", "cancelled")
CARGO_ITEMS = ("Стройматериалы", "Металлопрокат", "Оборудование", "Пиломатериалы", "Паллеты с товаром")
SERVICE_TYPES = ("Плановое ТО-1", "Плановое ТО-2", "Замена масла и фильтров", "Ремонт тормозов", "Диагностика ходовой")
CITIES = ("Белгород", "Воронеж", "Курск", "Орёл", "Липецк", "Тула", "Москва", "Тамбов", "Ростов-на-Дону", "Старый Оскол")
PLATE_LETTERS = ("А", "В", "Е", "К", "М", "Н", "О", "Р", "С", "Т", "У", "Х")

DEMO_USERS = (
    ("admin", "Администратор системы", "SEED_ADMIN_PASSWORD", "Admin1234!", "admin"),
    ("dispatcher", "Иванова Елена Сергеевна", "SEED_DISPATCHER_PASSWORD", "Dispatcher1234!", "dispatcher"),
    ("mechanic", "Петров Алексей Николаевич", "SEED_MECHANIC_PASSWORD", "Mechanic1234!", "mechanic"),
)


def seed_users(db: Session) -> int:
    existing = set(db.scalars(select(User.username)).all())
    created: list[User] = []
    for username, full_name, env_key, default_pwd, role in DEMO_USERS:
        if username not in existing:
            password = os.getenv(env_key, default_pwd)
            created.append(
                User(
                    username=username,
                    full_name=full_name,
                    password_hash=hash_password(password),
                    role=role,
                )
            )
    if created:
        db.add_all(created)
        db.flush()
    return len(created)


def seed_reference_tables(db: Session) -> tuple[list[LicenseCategory], list[VehicleModel], list[Tariff]]:
    categories = [LicenseCategory(category_name=code) for code in ("B", "BE", "C", "CE", "C1", "C1E")]
    models = [
        VehicleModel(model_name="КАМАЗ-54901", capacity_kg=20000, base_fuel_consumption=Decimal("31.50"), service_interval_km=20000, service_interval_days=180),
        VehicleModel(model_name="ГАЗон Next", capacity_kg=5000, base_fuel_consumption=Decimal("18.20"), service_interval_km=15000, service_interval_days=180),
        VehicleModel(model_name="Volvo FH", capacity_kg=22000, base_fuel_consumption=Decimal("29.80"), service_interval_km=25000, service_interval_days=180),
        VehicleModel(model_name="Scania R450", capacity_kg=21000, base_fuel_consumption=Decimal("28.90"), service_interval_km=25000, service_interval_days=180),
        VehicleModel(model_name="МАЗ-5440", capacity_kg=18000, base_fuel_consumption=Decimal("33.40"), service_interval_km=15000, service_interval_days=150),
        VehicleModel(model_name="MAN TGX", capacity_kg=20500, base_fuel_consumption=Decimal("30.10"), service_interval_km=20000, service_interval_days=180),
    ]
    tariffs = [
        Tariff(name="Стандарт", price_per_km=Decimal("65.00"), price_per_kg=Decimal("1.50")),
        Tariff(name="Экспресс", price_per_km=Decimal("92.00"), price_per_kg=Decimal("2.40")),
        Tariff(name="Тяжеловес", price_per_km=Decimal("80.00"), price_per_kg=Decimal("2.10")),
        Tariff(name="Межгород", price_per_km=Decimal("58.00"), price_per_kg=Decimal("1.20")),
        Tariff(name="Городской", price_per_km=Decimal("75.00"), price_per_kg=Decimal("1.80")),
    ]
    db.add_all(categories + models + tariffs)
    db.flush()
    return categories, models, tariffs


def seed_routes(db: Session, count: int) -> list[Route]:
    routes: list[Route] = []
    for iter in range(count):
        start_city = CITIES[iter % len(CITIES)]
        end_city = CITIES[(iter + 3 + iter // len(CITIES)) % len(CITIES)]
        distance = Decimal(str(random.randint(120, 1400)))
        routes.append(Route(name=f"{start_city} — {end_city} (#{iter + 1})", total_distance_km=distance))
    db.add_all(routes)
    db.flush()
    points: list[RoutePoint] = []
    for route in routes:
        parts = route.name.split(" — ")
        names = [parts[0], random.choice(CITIES), parts[1].split(" (#")[0]]
        for jter, point_name in enumerate(names, start=1):
            points.append(RoutePoint(route_id=route.id, order_number=jter, point_name=point_name))
    db.add_all(points)
    db.flush()
    return routes


def seed_clients_and_vehicles(db: Session, models: list[VehicleModel]) -> tuple[list[Client], list[Vehicle]]:
    clients = [
        Client(name=fake.company(), contact_person=fake.name(), phone=f"+79{100000000 + iter}")
        for iter in range(80)
    ]
    vehicles = [
        Vehicle(
            model_id=random.choice(models).id,
            plate_number=f"{PLATE_LETTERS[iter % 12]}{100 + iter}{PLATE_LETTERS[(iter + 4) % 12]}{PLATE_LETTERS[(iter + 7) % 12]}31",
            mileage=random.randint(15000, 320000),
        )
        for iter in range(40)
    ]
    db.add_all(clients + vehicles)
    db.flush()
    return clients, vehicles


def seed_drivers(db: Session, categories: list[LicenseCategory]) -> list[Driver]:
    drivers = [
        Driver(full_name=fake.name(), experience_years=random.randint(1, 35))
        for iter in range(50)
    ]
    db.add_all(drivers)
    db.flush()
    links = [
        DriverCategory(
            driver_id=driver.id,
            category_id=cat.id,
            issue_date=date.today() - timedelta(days=random.randint(365, 5000)),
        )
        for driver in drivers
        for cat in random.sample(categories, k=random.randint(1, 3))
    ]
    db.add_all(links)
    db.flush()
    return drivers


def seed_requests_and_cargos(db: Session, clients: list[Client], count: int) -> list[TransportRequest]:
    requests = [
        TransportRequest(
            client_id=random.choice(clients).id,
            request_date=date.today() - timedelta(days=random.randint(0, 365)),
            status=random.choice(STATUSES),
        )
        for iter in range(count)
    ]
    db.add_all(requests)
    db.flush()
    cargos = [
        Cargo(
            request_id=requests[iter % count].id,
            description=f"{random.choice(CARGO_ITEMS)} (партия {iter + 1})",
            weight_kg=Decimal(str(round(random.uniform(250.0, 18000.0), 2))),
            volume_m3=Decimal(str(round(random.uniform(2.0, 60.0), 2))),
        )
        for iter in range(count + 300)
    ]
    db.add_all(cargos)
    db.flush()
    return requests


def build_trip(
    req: TransportRequest,
    vehicles: list[Vehicle],
    drivers: list[Driver],
    routes: list[Route],
    tariffs: list[Tariff],
    now: datetime,
) -> Trip:
    route = random.choice(routes)
    tariff = random.choice(tariffs)
    departure = now - timedelta(days=random.randint(1, 360), hours=random.randint(0, 23))
    arrival = departure + timedelta(hours=random.randint(4, 48))
    cost = (route.total_distance_km * tariff.price_per_km).quantize(Decimal("0.01"))
    return Trip(
        request_id=req.id,
        vehicle_id=random.choice(vehicles).id,
        driver_id=random.choice(drivers).id,
        route_id=route.id,
        tariff_id=tariff.id,
        departure_time=departure,
        arrival_time=arrival,
        total_cost=cost,
    )


def seed_trips(
    db: Session,
    requests: list[TransportRequest],
    vehicles: list[Vehicle],
    drivers: list[Driver],
    routes: list[Route],
    tariffs: list[Tariff],
) -> list[Trip]:
    now = datetime.now(timezone.utc)
    trips = [build_trip(req, vehicles, drivers, routes, tariffs, now) for req in requests]
    db.add_all(trips)
    db.flush()
    return trips


def seed_waybills(db: Session, trips: list[Trip]) -> None:
    waybills: list[Waybill] = []
    for iter, trip in enumerate(trips, start=1):
        odo_start = random.randint(20000, 280000)
        fuel_start = Decimal(str(round(random.uniform(80.0, 350.0), 2)))
        spent = Decimal(str(round(random.uniform(20.0, 140.0), 2)))
        waybills.append(
            Waybill(
                trip_id=trip.id,
                waybill_number=f"WB-2026-{iter:05d}",
                issue_date=trip.departure_time.date(),
                odometer_start=odo_start,
                odometer_end=odo_start + random.randint(120, 1400),
                fuel_start_liters=fuel_start,
                fuel_end_liters=max(Decimal("10.00"), fuel_start - spent),
            )
        )
    db.add_all(waybills)
    db.flush()


def seed_fuelings(db: Session, vehicles: list[Vehicle], trips: list[Trip], count: int) -> None:
    now = datetime.now(timezone.utc)
    fuelings: list[Fueling] = []
    for iter in range(count):
        trip = trips[iter % len(trips)]
        liters = Decimal(str(round(random.uniform(40.0, 380.0), 2)))
        price = Decimal(str(round(random.uniform(58.0, 69.0), 2)))
        linked = iter % 5 != 0
        fuelings.append(
            Fueling(
                vehicle_id=trip.vehicle_id if linked else random.choice(vehicles).id,
                trip_id=trip.id if linked else None,
                fueling_date=now - timedelta(days=random.randint(0, 360)),
                odometer_km=random.randint(15000, 320000),
                volume_liters=liters,
                total_sum=(liters * price).quantize(Decimal("0.01")),
            )
        )
    db.add_all(fuelings)
    db.flush()


def seed_maintenance(db: Session, vehicles: list[Vehicle], count: int) -> None:
    records = [
        Maintenance(
            vehicle_id=random.choice(vehicles).id,
            service_date=date.today() - timedelta(days=random.randint(0, 720)),
            mileage_at_service=random.randint(10000, 310000),
            description=random.choice(SERVICE_TYPES),
            cost=Decimal(str(round(random.uniform(4500.0, 85000.0), 2))),
        )
        for iter in range(count)
    ]
    db.add_all(records)
    db.flush()


def run_seed() -> None:
    random.seed(42)
    Faker.seed(42)
    with SessionLocal() as db:
        created_users = seed_users(db)
        existing_count = db.scalar(select(func.count(Client.id))) or 0
        if existing_count == 0:
            categories, models, tariffs = seed_reference_tables(db)
            routes = seed_routes(db, count=20)
            clients, vehicles = seed_clients_and_vehicles(db, models)
            drivers = seed_drivers(db, categories)
            requests = seed_requests_and_cargos(db, clients, count=1200)
            trips = seed_trips(db, requests, vehicles, drivers, routes, tariffs)
            seed_waybills(db, trips)
            seed_fuelings(db, vehicles, trips, count=1200)
            seed_maintenance(db, vehicles, count=1100)
            db.commit()
            print(f"Тестовые данные сгенерированы (добавлено пользователей: {created_users}).")
        elif created_users > 0:
            db.commit()
            print(f"Добавлено тестовых пользователей: {created_users}.")
        else:
            print("База данных уже содержит записи, генерация пропущена.")


if __name__ == "__main__":
    run_seed()

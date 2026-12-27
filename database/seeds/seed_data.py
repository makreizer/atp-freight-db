import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import os
from pathlib import Path
import random
import sys

from faker import Faker
from sqlalchemy import func, select, text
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
CARGO_ITEMS = ("Стройматериалы", "Металлопрокат", "Оборудование", "Пиломатериалы", "Паллеты с товаром")
SERVICE_TYPES = (
    "Плановое ТО-1",
    "Плановое ТО-2",
    "Замена масла и фильтров",
    "Ремонт тормозной системы",
    "Диагностика ходовой",
)
CITIES = (
    "Белгород",
    "Воронеж",
    "Курск",
    "Орёл",
    "Липецк",
    "Тула",
    "Москва",
    "Тамбов",
    "Ростов-на-Дону",
    "Старый Оскол",
)
PLATE_LETTERS = ("А", "В", "Е", "К", "М", "Н", "О", "Р", "С", "Т", "У", "Х")

DEMO_USERS = (
    ("admin", "Администратор системы", "SEED_ADMIN_PASSWORD", "Admin1234!", "admin"),
    ("dispatcher", "Иванова Елена Сергеевна", "SEED_DISPATCHER_PASSWORD", "Dispatcher1234!", "dispatcher"),
    ("mechanic", "Петров Алексей Николаевич", "SEED_MECHANIC_PASSWORD", "Mechanic1234!", "mechanic"),
)


def interpolate_odo(timeline: list[tuple[datetime, int]], target_dt: datetime) -> int:
    if target_dt <= timeline[0][0]:
        return timeline[0][1]
    if target_dt >= timeline[-1][0]:
        return timeline[-1][1]
    for idx in range(len(timeline) - 1):
        t1, o1 = timeline[idx]
        t2, o2 = timeline[idx + 1]
        if t1 <= target_dt <= t2:
            span = (t2 - t1).total_seconds()
            if span <= 0:
                return o2
            ratio = (target_dt - t1).total_seconds() / span
            return int(round(o1 + (o2 - o1) * ratio))
    return timeline[-1][1]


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
        VehicleModel(
            model_name="КАМАЗ-54901",
            capacity_kg=20000,
            base_fuel_consumption=Decimal("31.50"),
            service_interval_km=20000,
            service_interval_days=180,
        ),
        VehicleModel(
            model_name="ГАЗон Next",
            capacity_kg=5000,
            base_fuel_consumption=Decimal("18.20"),
            service_interval_km=15000,
            service_interval_days=180,
        ),
        VehicleModel(
            model_name="Volvo FH",
            capacity_kg=22000,
            base_fuel_consumption=Decimal("29.80"),
            service_interval_km=25000,
            service_interval_days=180,
        ),
        VehicleModel(
            model_name="Scania R450",
            capacity_kg=21000,
            base_fuel_consumption=Decimal("28.90"),
            service_interval_km=25000,
            service_interval_days=180,
        ),
        VehicleModel(
            model_name="МАЗ-5440",
            capacity_kg=18000,
            base_fuel_consumption=Decimal("33.40"),
            service_interval_km=15000,
            service_interval_days=150,
        ),
        VehicleModel(
            model_name="MAN TGX",
            capacity_kg=20500,
            base_fuel_consumption=Decimal("30.10"),
            service_interval_km=20000,
            service_interval_days=180,
        ),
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
    route_city_pairs: list[tuple[str, str]] = []
    for idx in range(count):
        start_city = CITIES[idx % len(CITIES)]
        end_idx = (idx + 3 + idx // len(CITIES)) % len(CITIES)
        if end_idx == idx % len(CITIES):
            end_idx = (end_idx + 1) % len(CITIES)
        end_city = CITIES[end_idx]
        distance = Decimal(str(random.randint(150, 1250)))
        routes.append(Route(name=f"{start_city} — {end_city} (#{idx + 1})", total_distance_km=distance))
        route_city_pairs.append((start_city, end_city))

    db.add_all(routes)
    db.flush()

    points: list[RoutePoint] = []
    for route, (start_city, end_city) in zip(routes, route_city_pairs):
        mid_candidates = [city for city in CITIES if city not in (start_city, end_city)]
        mid_city = random.choice(mid_candidates)
        for order_num, point_name in enumerate((start_city, mid_city, end_city), start=1):
            points.append(RoutePoint(route_id=route.id, order_number=order_num, point_name=point_name))
    db.add_all(points)
    db.flush()
    return routes


def seed_clients_and_vehicles(db: Session, models: list[VehicleModel]) -> tuple[list[Client], list[Vehicle]]:
    clients = [
        Client(name=fake.company(), contact_person=fake.name(), phone=f"+79{100000000 + idx}")
        for idx in range(80)
    ]
    vehicles = [
        Vehicle(
            model_id=models[idx % len(models)].id,
            plate_number=(
                f"{PLATE_LETTERS[idx % 12]}{100 + idx}"
                f"{PLATE_LETTERS[(idx + 4) % 12]}{PLATE_LETTERS[(idx + 7) % 12]}31"
            ),
            mileage=0,
        )
        for idx in range(40)
    ]
    db.add_all(clients + vehicles)
    db.flush()
    return clients, vehicles


def seed_drivers(db: Session, categories: list[LicenseCategory]) -> list[Driver]:
    drivers = [
        Driver(full_name=fake.name(), experience_years=random.randint(1, 35))
        for _ in range(50)
    ]
    db.add_all(drivers)
    db.flush()

    today = date.today()
    links: list[DriverCategory] = []
    for driver in drivers:
        max_days = max(60, min(driver.experience_years * 365, 12775))
        for cat in random.sample(categories, k=random.randint(1, 3)):
            links.append(
                DriverCategory(
                    driver_id=driver.id,
                    category_id=cat.id,
                    issue_date=today - timedelta(days=random.randint(30, max_days)),
                )
            )
    db.add_all(links)
    db.flush()
    return drivers


def seed_requests_and_cargos(
    db: Session,
    clients: list[Client],
    completed_count: int = 1185,
    in_progress_count: int = 15,
    no_trip_count: int = 60,
) -> tuple[list[TransportRequest], dict[int, Decimal]]:
    today = date.today()
    requests: list[TransportRequest] = []

    for _ in range(completed_count):
        requests.append(
            TransportRequest(
                client_id=random.choice(clients).id,
                request_date=today - timedelta(days=random.randint(4, 360)),
                status="completed",
            )
        )
    for _ in range(in_progress_count):
        requests.append(
            TransportRequest(
                client_id=random.choice(clients).id,
                request_date=today - timedelta(days=random.randint(0, 2)),
                status="in_progress",
            )
        )
    for idx in range(no_trip_count):
        status = ("new", "confirmed", "cancelled")[idx % 3]
        days_back = random.randint(0, 14) if status in ("new", "confirmed") else random.randint(3, 180)
        requests.append(
            TransportRequest(
                client_id=random.choice(clients).id,
                request_date=today - timedelta(days=days_back),
                status=status,
            )
        )

    db.add_all(requests)
    db.flush()

    cargos: list[Cargo] = []
    weight_by_req: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    cargo_seq = 1
    for req in requests:
        items_in_req = 2 if random.random() < 0.25 else 1
        max_total = 17500.0 if random.random() < 0.8 else 4200.0
        for _ in range(items_in_req):
            weight = Decimal(str(round(random.uniform(350.0, max_total / items_in_req), 2)))
            volume = Decimal(str(round(random.uniform(2.0, 48.0 / items_in_req), 2)))
            cargos.append(
                Cargo(
                    request_id=req.id,
                    description=f"{random.choice(CARGO_ITEMS)} (партия {cargo_seq})",
                    weight_kg=weight,
                    volume_m3=volume,
                )
            )
            weight_by_req[req.id] += weight
            cargo_seq += 1

    db.add_all(cargos)
    db.flush()
    return requests, weight_by_req


def seed_fleet_operations(
    db: Session,
    requests: list[TransportRequest],
    weight_by_req: dict[int, Decimal],
    vehicles: list[Vehicle],
    models: list[VehicleModel],
    drivers: list[Driver],
    routes: list[Route],
    tariffs: list[Tariff],
) -> None:
    now = datetime.now(timezone.utc)
    today = date.today()
    model_by_id = {m.id: m for m in models}
    vehicle_by_id = {v.id: v for v in vehicles}

    # 1. Распределяем заявки (completed и in_progress) по подходящим по грузоподъёмности ТС
    planned_by_vehicle: dict[int, list[dict]] = defaultdict(list)
    active_requests = [r for r in requests if r.status in ("completed", "in_progress")]

    for req in active_requests:
        req_weight = weight_by_req[req.id]
        eligible = [v for v in vehicles if model_by_id[v.model_id].capacity_kg >= req_weight]
        vehicle = random.choice(eligible or vehicles)
        route = random.choice(routes)
        tariff = random.choice(tariffs)
        driver = random.choice(drivers)

        base_dt = datetime(
            req.request_date.year,
            req.request_date.month,
            req.request_date.day,
            random.randint(6, 18),
            random.choice((0, 15, 30, 45)),
            tzinfo=timezone.utc,
        )
        dep_dt = base_dt + timedelta(hours=random.randint(1, 24))
        if dep_dt > now - timedelta(hours=2):
            dep_dt = now - timedelta(hours=random.randint(2, 10))

        planned_by_vehicle[vehicle.id].append(
            {
                "req": req,
                "weight": req_weight,
                "route": route,
                "tariff": tariff,
                "driver": driver,
                "dep_dt": dep_dt,
            }
        )

    # 2. Строим единую монотонную шкалу пробега для каждого автомобиля
    t_hist_start = now - timedelta(days=730)
    t_year_start = now - timedelta(days=366)

    trips_to_create: list[Trip] = []
    trip_meta: list[dict] = []
    timelines: dict[int, list[tuple[datetime, int]]] = {}

    for vehicle in vehicles:
        items = sorted(planned_by_vehicle.get(vehicle.id, []), key=lambda x: x["dep_dt"])
        init_odo_2y = random.randint(12000, 140000)
        year1_km = random.randint(16000, 34000)
        current_odo = init_odo_2y + year1_km

        timeline: list[tuple[datetime, int]] = [
            (t_hist_start, init_odo_2y),
            (t_year_start, current_odo),
        ]
        prev_end = t_year_start

        for item in items:
            req = item["req"]
            route = item["route"]
            tariff = item["tariff"]
            dep_dt = item["dep_dt"]

            if dep_dt < prev_end + timedelta(hours=2):
                dep_dt = prev_end + timedelta(hours=random.randint(2, 5))
            if dep_dt > now - timedelta(hours=2):
                dep_dt = now - timedelta(hours=2)

            duration_h = max(3, int(float(route.total_distance_km) / random.uniform(55.0, 72.0)) + random.randint(1, 4))
            actual_dist = max(30, int(round(float(route.total_distance_km) * random.uniform(0.97, 1.05))))

            current_odo += random.randint(10, 70)
            odo_start = current_odo
            timeline.append((dep_dt, odo_start))

            if req.status == "in_progress":
                arr_dt = None
                odo_end = None
                current_odo = odo_start + int(actual_dist * 0.45)
                prev_end = now
            else:
                arr_dt = min(now - timedelta(minutes=20), dep_dt + timedelta(hours=duration_h))
                if arr_dt < dep_dt:
                    arr_dt = dep_dt + timedelta(hours=1)
                odo_end = odo_start + actual_dist
                current_odo = odo_end
                timeline.append((arr_dt, odo_end))
                prev_end = arr_dt

            total_cost = (
                route.total_distance_km * tariff.price_per_km
                + item["weight"] * tariff.price_per_kg
            ).quantize(Decimal("0.01"))

            trip = Trip(
                request_id=req.id,
                vehicle_id=vehicle.id,
                driver_id=item["driver"].id,
                route_id=route.id,
                tariff_id=tariff.id,
                departure_time=dep_dt,
                arrival_time=arr_dt,
                total_cost=total_cost,
            )
            trips_to_create.append(trip)
            trip_meta.append(
                {
                    "trip": trip,
                    "vehicle_id": vehicle.id,
                    "odo_start": odo_start,
                    "odo_end": odo_end,
                    "actual_dist": actual_dist,
                }
            )

        final_odo = current_odo + random.randint(20, 160)
        timeline.append((now, final_odo))
        timelines[vehicle.id] = timeline
        vehicle.mileage = final_odo

    db.add_all(trips_to_create)
    db.flush()

    # 3. Путевые листы и заправки — строго в координатах шкалы пробега своего ТС
    waybills: list[Waybill] = []
    fuelings: list[Fueling] = []
    efficiency_by_vehicle = {v.id: random.uniform(0.91, 1.14) for v in vehicles}

    trip_meta.sort(key=lambda m: m["trip"].departure_time)
    for wb_idx, meta in enumerate(trip_meta, start=1):
        trip: Trip = meta["trip"]
        vehicle = vehicle_by_id[meta["vehicle_id"]]
        model = model_by_id[vehicle.model_id]
        base_norm = float(model.base_fuel_consumption)
        eff = efficiency_by_vehicle[vehicle.id]
        timeline = timelines[vehicle.id]

        expected_liters = meta["actual_dist"] * base_norm / 100.0 * eff * random.uniform(0.95, 1.05)
        fuel_start = Decimal(str(round(random.uniform(140.0, 420.0), 2)))
        if meta["odo_end"] is not None:
            fuel_end = max(
                Decimal("20.00"),
                (fuel_start - Decimal(str(round(min(expected_liters * 0.45, 120.0), 2)))).quantize(Decimal("0.01")),
            )
        else:
            fuel_end = None

        waybills.append(
            Waybill(
                trip_id=trip.id,
                waybill_number=f"WB-{trip.departure_time.year}-{wb_idx:05d}",
                issue_date=trip.departure_time.date(),
                odometer_start=meta["odo_start"],
                odometer_end=meta["odo_end"],
                fuel_start_liters=fuel_start,
                fuel_end_liters=fuel_end,
            )
        )

        # Заправка в рейсе (привязана к trip_id и лежит внутри временного интервала и пробега рейса)
        end_dt = trip.arrival_time or now
        span_sec = max(60, int((end_dt - trip.departure_time).total_seconds()))
        fuel_dt = trip.departure_time + timedelta(seconds=int(span_sec * random.uniform(0.25, 0.8)))
        fuel_odo = interpolate_odo(timeline, fuel_dt)
        if meta["odo_end"] is not None:
            fuel_odo = max(meta["odo_start"], min(meta["odo_end"], fuel_odo))
        else:
            fuel_odo = max(meta["odo_start"], fuel_odo)

        price_per_liter = Decimal(str(round(random.uniform(62.0, 68.5), 2)))
        split_extra = random.random() < 0.15 and trip.arrival_time is not None
        main_liters = Decimal(str(round(max(20.0, expected_liters * (0.78 if split_extra else 1.0)), 2)))

        fuelings.append(
            Fueling(
                vehicle_id=vehicle.id,
                trip_id=trip.id,
                fueling_date=fuel_dt,
                odometer_km=fuel_odo,
                volume_liters=main_liters,
                total_sum=(main_liters * price_per_liter).quantize(Decimal("0.01")),
            )
        )

        if split_extra and trip.arrival_time is not None:
            extra_dt = min(now - timedelta(minutes=10), trip.arrival_time + timedelta(hours=random.randint(1, 6)))
            extra_liters = Decimal(str(round(max(15.0, expected_liters * 0.22), 2)))
            fuelings.append(
                Fueling(
                    vehicle_id=vehicle.id,
                    trip_id=None,
                    fueling_date=extra_dt,
                    odometer_km=interpolate_odo(timeline, extra_dt),
                    volume_liters=extra_liters,
                    total_sum=(extra_liters * price_per_liter).quantize(Decimal("0.01")),
                )
            )

    db.add_all(waybills)
    db.add_all(fuelings)

    # 4. Техническое обслуживание — регулярные интервалы, строго монотонный пробег
    # и распределение статусов контроля ТО: no_records (2), overdue (6), soon (6), ok (26)
    maintenance_records: list[Maintenance] = []
    for v_idx, vehicle in enumerate(vehicles):
        if v_idx < 2:
            continue

        model = model_by_id[vehicle.model_id]
        timeline = timelines[vehicle.id]

        if v_idx < 8:
            days_ago = model.service_interval_days + random.randint(18, 95)
        elif v_idx < 14:
            days_ago = int(model.service_interval_days * random.uniform(0.84, 0.96))
        else:
            days_ago = random.randint(6, 75)

        service_dates: list[date] = []
        cursor_date = today - timedelta(days=days_ago)
        min_date = today - timedelta(days=715)
        while cursor_date >= min_date:
            service_dates.append(cursor_date)
            cursor_date -= timedelta(days=random.randint(42, 78))

        service_dates.sort()
        prev_mileage = 0
        for srv_date in service_dates:
            srv_dt = datetime(srv_date.year, srv_date.month, srv_date.day, 12, 0, tzinfo=timezone.utc)
            srv_mileage = max(prev_mileage, interpolate_odo(timeline, srv_dt))
            srv_mileage = min(srv_mileage, vehicle.mileage)
            prev_mileage = srv_mileage
            maintenance_records.append(
                Maintenance(
                    vehicle_id=vehicle.id,
                    service_date=srv_date,
                    mileage_at_service=srv_mileage,
                    description=random.choice(SERVICE_TYPES),
                    cost=Decimal(str(round(random.uniform(7500.0, 68000.0), 2))),
                )
            )

    db.add_all(maintenance_records)
    db.flush()


def reset_domain_tables(db: Session) -> None:
    db.execute(
        text(
            """
            TRUNCATE TABLE
                fuelings,
                maintenance,
                waybills,
                trips,
                cargos,
                transport_requests,
                driver_categories,
                drivers,
                license_categories,
                vehicles,
                vehicle_models,
                route_points,
                routes,
                tariffs,
                clients
            RESTART IDENTITY CASCADE
            """
        )
    )
    db.flush()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Генерация согласованных тестовых данных для БД АТП.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Очистить предметные таблицы (кроме users) и сгенерировать данные заново",
    )
    return parser.parse_args()


def run_seed(reset: bool = False) -> None:
    random.seed(42)
    Faker.seed(42)
    with SessionLocal() as db:
        created_users = seed_users(db)
        if reset:
            reset_domain_tables(db)

        existing_count = db.scalar(select(func.count(Client.id))) or 0
        if existing_count == 0:
            categories, models, tariffs = seed_reference_tables(db)
            routes = seed_routes(db, count=20)
            clients, vehicles = seed_clients_and_vehicles(db, models)
            drivers = seed_drivers(db, categories)
            requests, weight_by_req = seed_requests_and_cargos(db, clients)
            seed_fleet_operations(
                db=db,
                requests=requests,
                weight_by_req=weight_by_req,
                vehicles=vehicles,
                models=models,
                drivers=drivers,
                routes=routes,
                tariffs=tariffs,
            )
            db.commit()
            print(f"Согласованные тестовые данные сгенерированы (добавлено пользователей: {created_users}).")
        elif created_users > 0:
            db.commit()
            print(f"Добавлено тестовых пользователей: {created_users}.")
        else:
            print("База данных уже содержит записи (для перегенерации передайте --reset).")


if __name__ == "__main__":
    args = parse_args()
    run_seed(reset=args.reset)

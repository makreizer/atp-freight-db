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

PLATE_LETTERS = ("А", "В", "Е", "К", "М", "Н", "О", "Р", "С", "Т", "У", "Х")

# 15 базовых направлений -> 30 симметричных маршрутов (связный граф без телепортации)
BASE_ROUTES: tuple[tuple[int, tuple[str, ...]], ...] = (
    (255, ("Белгород", "Старый Оскол", "Воронеж")),
    (145, ("Белгород", "Обоянь", "Курск")),
    (140, ("Белгород", "Короча", "Губкин", "Старый Оскол")),
    (375, ("Белгород", "Воронеж", "Липецк")),
    (665, ("Белгород", "Курск", "Орёл", "Тула", "Москва")),
    (680, ("Белгород", "Россошь", "Миллерово", "Ростов-на-Дону")),
    (520, ("Воронеж", "Елец", "Тула", "Москва")),
    (565, ("Воронеж", "Павловск", "Каменск-Шахтинский", "Ростов-на-Дону")),
    (220, ("Воронеж", "Новая Усмань", "Тамбов")),
    (125, ("Воронеж", "Хлевное", "Липецк")),
    (225, ("Воронеж", "Горшечное", "Курск")),
    (525, ("Курск", "Орёл", "Тула", "Москва")),
    (160, ("Курск", "Фатеж", "Орёл")),
    (365, ("Орёл", "Мценск", "Тула", "Москва")),
    (135, ("Липецк", "Грязи", "Тамбов")),
)

# Лёгкие грузы строго <= 4 500 кг (для ГАЗон Next)
LIGHT_CARGOS: tuple[tuple[str, float, float, float, float], ...] = (
    ("Утеплитель базальтовый в упаковках", 900.0, 4100.0, 18.0, 32.0),
    ("Бытовая техника в заводской таре", 1100.0, 4300.0, 16.0, 30.0),
    ("Запасные части для сельхозтехники", 750.0, 4200.0, 6.0, 18.0),
    ("Сварочное и компрессорное оборудование", 850.0, 4100.0, 6.0, 16.0),
    ("Электротехническая продукция на паллетах", 1200.0, 4400.0, 8.0, 22.0),
    ("Канцелярские и упаковочные материалы", 950.0, 3900.0, 12.0, 26.0),
)

# Крупнотоннажные грузы строго > 4 500 кг (для магистральных тягачей 18-22 т)
HEAVY_CARGOS: tuple[tuple[str, float, float, float, float], ...] = (
    ("Кирпич облицовочный на поддонах", 6200.0, 17500.0, 14.0, 34.0),
    ("Арматура стальная А500С в связках", 5800.0, 17800.0, 10.0, 24.0),
    ("Промышленное насосное оборудование", 5200.0, 12500.0, 12.0, 30.0),
    ("Доска обрезная хвойных пород", 5400.0, 16500.0, 20.0, 46.0),
    ("Сухие строительные смеси на европаллетах", 5600.0, 17200.0, 14.0, 34.0),
    ("Металлопрофиль оцинкованный", 5200.0, 16000.0, 14.0, 36.0),
    ("Трубы стальные профильные", 5500.0, 17500.0, 12.0, 28.0),
    ("Кабельная продукция на барабанах", 5100.0, 14800.0, 12.0, 32.0),
    ("Плитка тротуарная на поддонах", 7200.0, 17800.0, 12.0, 26.0),
    ("Лакокрасочные материалы в металлических бочках", 5000.0, 13500.0, 14.0, 32.0),
    ("Стеклопакеты в транспортных пирамидах", 5200.0, 13800.0, 16.0, 36.0),
    ("Продукты длительного хранения на паллетах", 5000.0, 13000.0, 20.0, 46.0),
    ("Полимерные гранулы в биг-бэгах", 5400.0, 16800.0, 16.0, 42.0),
    ("Гипсокартон влагостойкий в пачках", 5200.0, 15800.0, 14.0, 32.0),
    ("Плиты ЛДСП и мебельная фурнитура", 5000.0, 14500.0, 18.0, 44.0),
    ("Минеральные удобрения в биг-бэгах", 6000.0, 17800.0, 14.0, 34.0),
)

SCHEDULED_SERVICE_WORKS: tuple[tuple[str, float, float], ...] = (
    ("ТО-1: замена моторного масла, масляного и воздушного фильтров, смазка узлов", 18500.0, 34000.0),
    ("ТО-2: комплексное обслуживание, замена всех фильтров, проверка КПП и рулевого управления", 32000.0, 56000.0),
    ("Сезонное ТО: замена технических жидкостей, проверка АКБ и системы охлаждения", 16000.0, 29000.0),
    ("ТО-1: плановая замена масла ДВС, проверка тормозной и пневматической систем", 21000.0, 38000.0),
    ("ТО-2: замена масла в двигателе и редукторе моста, регулировка клапанов", 36000.0, 62000.0),
    ("Плановое ТО: диагностика электронных блоков, замена фильтров и осушителя воздуха", 24000.0, 41000.0),
)

UNSCHEDULED_REPAIR_WORKS: tuple[tuple[str, float, float], ...] = (
    ("Замена тормозных колодок и проточка дисков передней оси", 22000.0, 44000.0),
    ("Ремонт пневмоподвески и замена двух пневмобаллонов", 28000.0, 52000.0),
    ("Регулировка углов установки колёс и диагностика ходовой части", 9500.0, 18500.0),
    ("Замена комплекта сцепления и выжимного подшипника", 48000.0, 82000.0),
    ("Обслуживание топливной аппаратуры и замена фильтра тонкой очистки", 17000.0, 35000.0),
    ("Замена генератора и поликлинового приводного ремня", 24000.0, 42000.0),
    ("Ремонт электропроводки и замена датчика ABS задней оси", 11500.0, 23000.0),
    ("Замена ступичных подшипников и сальников ведущего моста", 26000.0, 49000.0),
    ("Замена радиатора охлаждения и патрубков интеркулера", 31000.0, 58000.0),
    ("Замена рулевых наконечников и поперечной тяги", 15000.0, 29000.0),
    ("Ремонт автономного отопителя кабины", 12000.0, 24000.0),
    ("Замена амортизаторов передней подвески и втулок стабилизатора", 19000.0, 36000.0),
)

# Штатные объёмы топливных баков (ГАЗон Next 5 т — штатный бак 105 л)
TANK_CAPACITY_BY_MODEL: dict[str, float] = {
    "ГАЗон Next": 105.0,
    "МАЗ-5440": 550.0,
    "КАМАЗ-54901": 650.0,
    "MAN TGX": 680.0,
    "Volvo FH": 720.0,
    "Scania R450": 700.0,
}

LIGHT_WEIGHT_LIMIT = Decimal("4500.00")
WINTER_MONTHS = {11, 12, 1, 2, 3}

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


def find_dt_for_odo(timeline: list[tuple[datetime, int]], target_odo: int) -> datetime:
    if target_odo <= timeline[0][1]:
        return timeline[0][0]
    if target_odo >= timeline[-1][1]:
        return timeline[-1][0]
    for idx in range(len(timeline) - 1):
        t1, o1 = timeline[idx]
        t2, o2 = timeline[idx + 1]
        if o1 <= target_odo <= o2:
            if o2 == o1:
                return t1
            ratio = (target_odo - o1) / (o2 - o1)
            return t1 + timedelta(seconds=(t2 - t1).total_seconds() * ratio)
    return timeline[-1][0]


def is_date_in_trip(target: date, intervals: list[tuple[date, date]]) -> bool:
    for d_start, d_end in intervals:
        if d_start <= target <= d_end:
            return True
    return False


def pick_idle_date(
    target: date,
    intervals: list[tuple[date, date]],
    min_date: date,
    max_date: date,
    prefer_earlier: bool = False,
) -> date:
    if min_date <= target <= max_date and not is_date_in_trip(target, intervals):
        return target
    offsets: list[int] = []
    for step in range(1, 25):
        if prefer_earlier:
            offsets.extend((-step, step))
        else:
            offsets.extend((step, -step))
    for delta in offsets:
        cand = target + timedelta(days=delta)
        if min_date <= cand <= max_date and not is_date_in_trip(cand, intervals):
            return cand
    return max(min_date, min(max_date, target))


def compute_rto_duration_hours(distance_km: float) -> float:
    """Расчёт длительности рейса по нормам тахографа (Приказ Минтранса № 424)."""
    avg_speed = random.uniform(60.0, 67.0)
    drive_h = distance_km / avg_speed
    # 45-минутный перерыв каждые 4.5 часа вождения
    short_breaks_h = 0.75 * int(drive_h // 4.5)
    # Обязательный 11-часовой ежедневный отдых после каждых 9 часов вождения
    daily_rests_h = 11.0 * int(max(0.0, drive_h - 0.01) // 9.0)
    # Погрузка, оформление документов и разгрузка
    loading_h = random.uniform(2.0, 3.5)
    return round(drive_h + short_breaks_h + daily_rests_h + loading_h, 2)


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
        Tariff(name="Стандарт", price_per_km=Decimal("65.00"), price_per_kg=Decimal("0.80")),
        Tariff(name="Экспресс", price_per_km=Decimal("88.00"), price_per_kg=Decimal("1.20")),
        Tariff(name="Крупнотоннажный", price_per_km=Decimal("74.00"), price_per_kg=Decimal("0.90")),
        Tariff(name="Межгород", price_per_km=Decimal("58.00"), price_per_kg=Decimal("0.60")),
        Tariff(name="Городской", price_per_km=Decimal("72.00"), price_per_kg=Decimal("1.10")),
    ]
    db.add_all(categories + models + tariffs)
    db.flush()
    return categories, models, tariffs


def seed_routes(db: Session) -> tuple[list[Route], dict[int, tuple[str, str]]]:
    specs: list[tuple[str, int, tuple[str, ...]]] = []
    for dist_km, pts in BASE_ROUTES:
        specs.append((f"{pts[0]} — {pts[-1]}", dist_km, pts))
        rev = tuple(reversed(pts))
        specs.append((f"{rev[0]} — {rev[-1]}", dist_km, rev))

    routes = [Route(name=name, total_distance_km=Decimal(f"{dist_km}.00")) for name, dist_km, _ in specs]
    db.add_all(routes)
    db.flush()

    points: list[RoutePoint] = []
    route_endpoints: dict[int, tuple[str, str]] = {}
    for route, (_, _, point_names) in zip(routes, specs):
        route_endpoints[route.id] = (point_names[0], point_names[-1])
        for order_num, point_name in enumerate(point_names, start=1):
            points.append(RoutePoint(route_id=route.id, order_number=order_num, point_name=point_name))
    db.add_all(points)
    db.flush()
    return routes, route_endpoints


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


def seed_drivers(db: Session, categories: list[LicenseCategory]) -> tuple[list[Driver], dict[int, set[str]]]:
    cat_by_code = {c.category_name: c for c in categories}
    drivers = [
        Driver(full_name=fake.name(), experience_years=random.randint(3, 34))
        for _ in range(50)
    ]
    db.add_all(drivers)
    db.flush()

    today = date.today()
    links: list[DriverCategory] = []
    driver_codes: dict[int, set[str]] = {}

    # 38 водителей с B -> C -> CE (разрыв между C и CE строго >= 365 дней по закону РФ)
    # 12 водителей с B -> C (+ C1 для половины) — работают на ГАЗон Next
    for idx, driver in enumerate(drivers):
        exp_days = driver.experience_years * 365  # минимум 1095 дней (3 года)
        b_days_ago = random.randint(max(950, int(exp_days * 0.88)), exp_days)
        c_days_ago = random.randint(max(520, int(b_days_ago * 0.65)), b_days_ago)

        assigned: list[tuple[str, date]] = [
            ("B", today - timedelta(days=b_days_ago)),
            ("C", today - timedelta(days=c_days_ago)),
        ]
        if idx < 38:
            # CE выдаётся минимум через 365 дней после C
            max_ce_days_ago = c_days_ago - 365
            min_ce_days_ago = min(60, max_ce_days_ago)
            ce_days_ago = random.randint(min_ce_days_ago, max_ce_days_ago)
            assigned.append(("CE", today - timedelta(days=ce_days_ago)))
        elif idx % 2 == 0:
            assigned.append(("C1", today - timedelta(days=c_days_ago)))

        codes_set: set[str] = set()
        for code, issue_dt in assigned:
            links.append(
                DriverCategory(
                    driver_id=driver.id,
                    category_id=cat_by_code[code].id,
                    issue_date=min(today, issue_dt),
                )
            )
            codes_set.add(code)
        driver_codes[driver.id] = codes_set

    db.add_all(links)
    db.flush()
    return drivers, driver_codes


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
                request_date=today - timedelta(days=random.randint(4, 355)),
                status="completed",
            )
        )
    for _ in range(in_progress_count):
        requests.append(
            TransportRequest(
                client_id=random.choice(clients).id,
                request_date=today - timedelta(days=random.randint(0, 1)),
                status="in_progress",
            )
        )
    for idx in range(no_trip_count):
        status = ("new", "confirmed", "cancelled")[idx % 3]
        days_back = random.randint(0, 10) if status in ("new", "confirmed") else random.randint(3, 180)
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

    for req in requests:
        is_light = random.random() < 0.18
        if is_light:
            desc, w_min, w_max, v_min, v_max = random.choice(LIGHT_CARGOS)
            weight = Decimal(str(round(random.uniform(w_min, min(w_max, float(LIGHT_WEIGHT_LIMIT))), 2)))
            volume = Decimal(str(round(random.uniform(v_min, v_max), 2)))
            cargos.append(Cargo(request_id=req.id, description=desc, weight_kg=weight, volume_m3=volume))
            weight_by_req[req.id] += weight
        else:
            items_count = 2 if random.random() < 0.22 else 1
            chosen = random.sample(HEAVY_CARGOS, k=items_count)
            scale = 0.48 if items_count == 2 else 1.0
            for desc, w_min, w_max, v_min, v_max in chosen:
                weight = Decimal(str(round(random.uniform(w_min * scale, w_max * scale), 2)))
                volume = Decimal(str(round(random.uniform(v_min * scale, v_max * scale), 2)))
                cargos.append(Cargo(request_id=req.id, description=desc, weight_kg=weight, volume_m3=volume))
                weight_by_req[req.id] += weight

    db.add_all(cargos)
    db.flush()
    return requests, weight_by_req


def select_tariff(tariffs_by_name: dict[str, Tariff], distance_km: Decimal, weight_kg: Decimal) -> Tariff:
    if distance_km <= Decimal("165"):
        return tariffs_by_name["Городской"] if random.random() < 0.75 else tariffs_by_name["Стандарт"]
    if weight_kg >= Decimal("14500"):
        return tariffs_by_name["Крупнотоннажный"] if random.random() < 0.75 else tariffs_by_name["Межгород"]
    if distance_km >= Decimal("450"):
        return random.choices(
            [tariffs_by_name["Межгород"], tariffs_by_name["Стандарт"], tariffs_by_name["Экспресс"]],
            weights=[0.60, 0.25, 0.15],
            k=1,
        )[0]
    return tariffs_by_name["Стандарт"] if random.random() < 0.78 else tariffs_by_name["Экспресс"]


def seed_fleet_operations(
    db: Session,
    requests: list[TransportRequest],
    weight_by_req: dict[int, Decimal],
    vehicles: list[Vehicle],
    models: list[VehicleModel],
    drivers: list[Driver],
    driver_codes: dict[int, set[str]],
    routes: list[Route],
    route_endpoints: dict[int, tuple[str, str]],
    tariffs: list[Tariff],
) -> None:
    now = datetime.now(timezone.utc)
    today = date.today()
    t_hist_start = now - timedelta(days=730)
    t_year_start = now - timedelta(days=366)

    model_by_id = {m.id: m for m in models}
    tariffs_by_name = {t.name: t for t in tariffs}

    # Индекс исходящих маршрутов из каждого города для географической цепочки
    routes_from_all: dict[str, list[Route]] = defaultdict(list)
    routes_from_short: dict[str, list[Route]] = defaultdict(list)
    for route in routes:
        start_city, _ = route_endpoints[route.id]
        routes_from_all[start_city].append(route)
        if route.total_distance_km <= Decimal("380"):
            routes_from_short[start_city].append(route)

    # 1. Планирование рейсов: вес -> ТС -> географическая цепочка -> РТО -> водитель с нужной категорией
    completed_reqs = sorted(
        [r for r in requests if r.status == "completed"],
        key=lambda r: (r.request_date, r.id),
    )
    in_progress_reqs = sorted(
        [r for r in requests if r.status == "in_progress"],
        key=lambda r: (r.request_date, r.id),
    )

    vehicle_city: dict[int, str] = {v.id: "Белгород" for v in vehicles}
    vehicle_free_at: dict[int, datetime] = {v.id: t_year_start for v in vehicles}
    driver_free_at: dict[int, datetime] = {d.id: t_year_start for d in drivers}
    vehicle_trip_count: dict[int, int] = defaultdict(int)
    driver_trip_count: dict[int, int] = defaultdict(int)
    vehicle_in_progress: set[int] = set()
    driver_in_progress: set[int] = set()

    scheduled_by_vehicle: dict[int, list[dict]] = defaultdict(list)

    for req in completed_reqs + in_progress_reqs:
        req_weight = weight_by_req[req.id]
        is_light = req_weight <= LIGHT_WEIGHT_LIMIT

        # Жёсткая граница по весу: <= 4500 кг -> ГАЗон Next, > 4500 кг -> магистральный тягач
        if is_light:
            eligible_vehicles = [
                v for v in vehicles if model_by_id[v.model_id].capacity_kg == 5000 and v.id not in vehicle_in_progress
            ]
        else:
            eligible_vehicles = [
                v
                for v in vehicles
                if model_by_id[v.model_id].capacity_kg > 5000
                and model_by_id[v.model_id].capacity_kg >= req_weight
                and v.id not in vehicle_in_progress
            ]

        if req.status == "completed":
            desired_dep = datetime(
                req.request_date.year,
                req.request_date.month,
                req.request_date.day,
                random.randint(6, 16),
                random.choice((0, 15, 30, 45)),
                tzinfo=timezone.utc,
            ) + timedelta(hours=random.randint(1, 10))
        else:
            desired_dep = now - timedelta(hours=random.randint(1, 5), minutes=random.choice((0, 15, 30, 45)))

        free_vehicles = [
            v for v in eligible_vehicles if vehicle_free_at[v.id] + timedelta(hours=12) <= desired_dep
        ]
        if free_vehicles:
            free_vehicles.sort(key=lambda v: (vehicle_trip_count[v.id], random.random()))
            vehicle = random.choice(free_vehicles[: min(6, len(free_vehicles))])
            dep_dt = desired_dep
        else:
            vehicle = min(eligible_vehicles, key=lambda v: vehicle_free_at[v.id])
            dep_dt = max(desired_dep, vehicle_free_at[vehicle.id] + timedelta(hours=12))

        # Подбираем маршрут строго из текущего города пребывания этого ТС
        cur_city = vehicle_city[vehicle.id]
        route_pool = routes_from_short[cur_city] if is_light else routes_from_all[cur_city]
        route = random.choice(route_pool)
        _, next_city = route_endpoints[route.id]

        tariff = select_tariff(tariffs_by_name, route.total_distance_km, req_weight)
        actual_dist = max(40, int(round(float(route.total_distance_km) * random.uniform(1.00, 1.04))))
        duration_h = compute_rto_duration_hours(float(actual_dist))

        # Подбираем водителя с нужной категорией (CE для тягачей, C/CE для ГАЗон Next) и отдыхом >= 11 ч
        needs_ce = model_by_id[vehicle.model_id].capacity_kg > 10000
        qualified_drivers = [
            d
            for d in drivers
            if d.id not in driver_in_progress
            and (("CE" in driver_codes[d.id]) if needs_ce else ("C" in driver_codes[d.id] or "CE" in driver_codes[d.id]))
        ]
        free_drivers = [
            d for d in qualified_drivers if driver_free_at[d.id] + timedelta(hours=11) <= dep_dt
        ]
        if free_drivers:
            free_drivers.sort(key=lambda d: (driver_trip_count[d.id], random.random()))
            driver = random.choice(free_drivers[: min(8, len(free_drivers))])
        else:
            driver = min(qualified_drivers, key=lambda d: driver_free_at[d.id])
            dep_dt = max(dep_dt, driver_free_at[driver.id] + timedelta(hours=11))

        if req.status == "completed":
            arr_dt = dep_dt + timedelta(hours=duration_h)
            if arr_dt > now - timedelta(hours=1):
                max_allowed_dep = now - timedelta(hours=duration_h + 2)
                min_allowed_dep = max(
                    vehicle_free_at[vehicle.id] + timedelta(hours=12),
                    driver_free_at[driver.id] + timedelta(hours=11),
                )
                dep_dt = max(min_allowed_dep, max_allowed_dep)
                arr_dt = dep_dt + timedelta(hours=duration_h)
        else:
            arr_dt = None

        if req.request_date > dep_dt.date():
            req.request_date = dep_dt.date()

        vehicle_city[vehicle.id] = next_city
        if arr_dt is None:
            vehicle_in_progress.add(vehicle.id)
            driver_in_progress.add(driver.id)
            vehicle_free_at[vehicle.id] = now
            driver_free_at[driver.id] = now
        else:
            vehicle_free_at[vehicle.id] = arr_dt
            driver_free_at[driver.id] = arr_dt

        vehicle_trip_count[vehicle.id] += 1
        driver_trip_count[driver.id] += 1

        scheduled_by_vehicle[vehicle.id].append(
            {
                "req": req,
                "weight": req_weight,
                "route": route,
                "tariff": tariff,
                "driver": driver,
                "dep_dt": dep_dt,
                "arr_dt": arr_dt,
                "actual_dist": actual_dist,
            }
        )

    # 2. Непрерывная цепочка одометра и физическая модель бака для каждого ТС
    trips_to_create: list[Trip] = []
    trip_records: list[dict] = []
    timelines: dict[int, list[tuple[datetime, int]]] = {}
    trip_date_intervals: dict[int, list[tuple[date, date]]] = defaultdict(list)

    for vehicle in vehicles:
        model = model_by_id[vehicle.model_id]
        base_norm = float(model.base_fuel_consumption)
        tank_cap = TANK_CAPACITY_BY_MODEL[model.model_name]
        vehicle_eff = random.uniform(0.96, 1.06)

        items = sorted(scheduled_by_vehicle.get(vehicle.id, []), key=lambda x: x["dep_dt"])
        planned_year2_km = sum(int(item["actual_dist"]) for item in items)
        year1_km = max(12000, int(round(planned_year2_km * random.uniform(0.90, 1.12))))
        init_odo_2y = random.randint(20000, 130000)
        current_odo = init_odo_2y + year1_km

        timeline: list[tuple[datetime, int]] = [
            (t_hist_start, init_odo_2y),
            (t_year_start, current_odo),
        ]
        current_fuel = Decimal(str(round(tank_cap * random.uniform(0.75, 0.90), 2)))

        for item in items:
            req: TransportRequest = item["req"]
            route: Route = item["route"]
            tariff: Tariff = item["tariff"]
            dep_dt: datetime = item["dep_dt"]
            arr_dt: datetime | None = item["arr_dt"]
            actual_dist: int = item["actual_dist"]

            odo_start = current_odo
            fuel_start = current_fuel
            timeline.append((dep_dt, odo_start))
            trip_date_intervals[vehicle.id].append((dep_dt.date(), (arr_dt or now).date()))

            trip_fuelings_spec: list[tuple[datetime, int, Decimal, Decimal]] = []

            if arr_dt is None:
                # Открытый путевой лист: arrival_time, odometer_end, fuel_end_liters = NULL;
                # vehicles.mileage остаётся равным odometer_start (последний зафиксированный пробег)
                odo_end = None
                fuel_end = None
            else:
                odo_end = odo_start + actual_dist
                current_odo = odo_end
                timeline.append((arr_dt, odo_end))

                # Реалистичный расход: базовая норма * состояние ТС * сезонность (зима +7..13%) * загрузка
                season_mult = random.uniform(1.07, 1.13) if dep_dt.month in WINTER_MONTHS else random.uniform(0.98, 1.02)
                load_ratio = min(1.0, float(item["weight"]) / float(model.capacity_kg))
                load_mult = 0.91 + 0.14 * load_ratio
                trip_rate = base_norm * vehicle_eff * season_mult * load_mult * random.uniform(0.97, 1.03)
                trip_consumption = Decimal(str(round(actual_dist * trip_rate / 100.0, 2)))

                # Физическая симуляция уровня топлива в баке по ходу рейса
                span_sec = max(1800, int((arr_dt - dep_dt).total_seconds()))
                year_progress = max(0.0, min(1.0, (dep_dt - t_year_start).days / 365.0))
                price = Decimal(str(round(62.8 + 5.2 * year_progress + random.uniform(-0.8, 0.8), 2)))

                total_burn = float(trip_consumption)
                fuel_lvl = float(fuel_start)
                rem_burn = total_burn
                progress = 0.0
                total_refueled = Decimal("0.00")

                end_reserve = tank_cap * 0.20
                min_safe_lvl = tank_cap * 0.15

                for _ in range(3):
                    if fuel_lvl - rem_burn >= end_reserve:
                        break

                    trigger_lvl = tank_cap * random.uniform(0.18, 0.24)
                    burn_until_stop = max(0.0, fuel_lvl - trigger_lvl)
                    if burn_until_stop <= 0.0:
                        step_frac = min(0.10, max(0.04, (0.90 - progress) * 0.2))
                        step_burn = min(rem_burn * 0.5, total_burn * step_frac)
                    else:
                        step_frac = burn_until_stop / max(1.0, total_burn)
                        if progress + step_frac > 0.90:
                            step_frac = max(0.04, 0.90 - progress)
                        step_burn = total_burn * step_frac

                    if fuel_lvl - step_burn < min_safe_lvl and total_burn > 0:
                        step_burn = max(0.0, fuel_lvl - min_safe_lvl)
                        step_frac = max(0.03, step_burn / total_burn)

                    progress = min(0.92, progress + step_frac)
                    fuel_at_stop = max(tank_cap * 0.12, fuel_lvl - step_burn)
                    rem_burn = max(0.0, rem_burn - step_burn)

                    fill_target = tank_cap * random.uniform(0.88, 0.94)
                    refill_f = max(20.0, min(tank_cap * 0.82, fill_target - fuel_at_stop))
                    refill_l = Decimal(str(round(refill_f, 2)))
                    ref_dt = dep_dt + timedelta(seconds=int(span_sec * progress))
                    ref_odo = max(odo_start, min(odo_end, odo_start + int(round(actual_dist * progress))))

                    trip_fuelings_spec.append((ref_dt, ref_odo, refill_l, (refill_l * price).quantize(Decimal("0.01"))))
                    total_refueled += refill_l
                    fuel_lvl = fuel_at_stop + float(refill_l)

                fuel_end = (fuel_start + total_refueled - trip_consumption).quantize(Decimal("0.01"))
                current_fuel = fuel_end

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
            trip_records.append(
                {
                    "trip": trip,
                    "vehicle_id": vehicle.id,
                    "odo_start": odo_start,
                    "odo_end": odo_end,
                    "fuel_start": fuel_start,
                    "fuel_end": fuel_end,
                    "fuelings": trip_fuelings_spec,
                }
            )

        timeline.append((now, current_odo))
        timelines[vehicle.id] = timeline
        vehicle.mileage = current_odo

    db.add_all(trips_to_create)
    db.flush()

    # 3. Путевые листы и заправки (нумерация ПЛ в хронологическом порядке)
    trip_records.sort(key=lambda r: (r["trip"].departure_time, r["trip"].id))
    waybills: list[Waybill] = []
    fuelings: list[Fueling] = []

    for wb_idx, rec in enumerate(trip_records, start=1):
        trip: Trip = rec["trip"]
        waybills.append(
            Waybill(
                trip_id=trip.id,
                waybill_number=f"ПЛ-{trip.departure_time.year}-{wb_idx:05d}",
                issue_date=trip.departure_time.date(),
                odometer_start=rec["odo_start"],
                odometer_end=rec["odo_end"],
                fuel_start_liters=rec["fuel_start"],
                fuel_end_liters=rec["fuel_end"],
            )
        )
        for ref_dt, ref_odo, ref_l, ref_sum in rec["fuelings"]:
            fuelings.append(
                Fueling(
                    vehicle_id=rec["vehicle_id"],
                    trip_id=trip.id,
                    fueling_date=ref_dt,
                    odometer_km=ref_odo,
                    volume_liters=ref_l,
                    total_sum=ref_sum,
                )
            )

    db.add_all(waybills)
    db.add_all(fuelings)

    # 4. Техническое обслуживание строго по регламенту и только в свободные от рейсов дни
    # Статусы контроля ТО: no_records (2), overdue (6), soon (6), ok (26)
    maintenance_records: list[Maintenance] = []
    min_hist_date = t_hist_start.date() + timedelta(days=15)
    max_srv_date = today - timedelta(days=1)

    for v_idx, vehicle in enumerate(vehicles):
        if v_idx < 2:
            continue

        model = model_by_id[vehicle.model_id]
        timeline = timelines[vehicle.id]
        intervals = trip_date_intervals.get(vehicle.id, [])
        int_km = model.service_interval_km
        int_days = model.service_interval_days

        if v_idx < 8:
            dt_days = now - timedelta(days=int(int_days * random.uniform(1.12, 1.32)))
            dt_km = find_dt_for_odo(timeline, vehicle.mileage - int(int_km * random.uniform(1.10, 1.28)))
            last_dt = min(dt_days, dt_km)
            prefer_earlier = True
        elif v_idx < 14:
            dt_days = now - timedelta(days=int(int_days * random.uniform(0.88, 0.95)))
            dt_km = find_dt_for_odo(timeline, vehicle.mileage - int(int_km * random.uniform(0.88, 0.95)))
            last_dt = max(dt_days, dt_km)
            prefer_earlier = False
        else:
            dt_days = now - timedelta(days=int(int_days * random.uniform(0.10, 0.58)))
            dt_km = find_dt_for_odo(timeline, vehicle.mileage - int(int_km * random.uniform(0.10, 0.58)))
            last_dt = max(dt_days, dt_km)
            prefer_earlier = False

        last_date = pick_idle_date(
            last_dt.date(),
            intervals,
            min_hist_date + timedelta(days=20),
            max_srv_date,
            prefer_earlier=prefer_earlier,
        )

        scheduled_dates: list[date] = []
        cursor_date = last_date
        while cursor_date >= min_hist_date:
            scheduled_dates.append(cursor_date)
            cur_dt = datetime(cursor_date.year, cursor_date.month, cursor_date.day, 12, 0, tzinfo=timezone.utc)
            cur_odo = interpolate_odo(timeline, cur_dt)
            step_days = int(int_days * random.uniform(0.88, 1.00))
            step_km = int(int_km * random.uniform(0.88, 1.00))
            prev_by_days = cursor_date - timedelta(days=step_days)
            prev_by_km = find_dt_for_odo(timeline, cur_odo - step_km).date()
            prev_target = max(prev_by_days, prev_by_km)
            if (cursor_date - prev_target).days < 60:
                prev_target = cursor_date - timedelta(days=max(60, step_days))
            if prev_target < min_hist_date:
                break
            cursor_date = pick_idle_date(
                prev_target, intervals, min_hist_date, cursor_date - timedelta(days=30), prefer_earlier=True
            )

        scheduled_dates = sorted(set(scheduled_dates))

        vehicle_events: list[tuple[date, int, str, Decimal]] = []
        for s_idx, srv_date in enumerate(scheduled_dates):
            srv_dt = datetime(srv_date.year, srv_date.month, srv_date.day, 12, 0, tzinfo=timezone.utc)
            srv_odo = min(vehicle.mileage, interpolate_odo(timeline, srv_dt))
            work_desc, c_min, c_max = SCHEDULED_SERVICE_WORKS[(v_idx + s_idx) % len(SCHEDULED_SERVICE_WORKS)]
            cost = Decimal(str(round(random.uniform(c_min, c_max), 2)))
            vehicle_events.append((srv_date, srv_odo, work_desc, cost))

        if len(scheduled_dates) >= 2 and random.random() < 0.40:
            slot = random.randint(0, len(scheduled_dates) - 2)
            d_left, d_right = scheduled_dates[slot], scheduled_dates[slot + 1]
            if (d_right - d_left).days >= 60:
                mid_target = d_left + timedelta(days=int((d_right - d_left).days * random.uniform(0.35, 0.65)))
                rep_date = pick_idle_date(mid_target, intervals, d_left + timedelta(days=15), d_right - timedelta(days=15))
                if all(abs((rep_date - ev[0]).days) >= 15 for ev in vehicle_events):
                    rep_dt = datetime(rep_date.year, rep_date.month, rep_date.day, 12, 0, tzinfo=timezone.utc)
                    rep_odo = min(vehicle.mileage, interpolate_odo(timeline, rep_dt))
                    rep_desc, c_min, c_max = random.choice(UNSCHEDULED_REPAIR_WORKS)
                    rep_cost = Decimal(str(round(random.uniform(c_min, c_max), 2)))
                    vehicle_events.append((rep_date, rep_odo, rep_desc, rep_cost))

        vehicle_events.sort(key=lambda e: e[0])
        prev_odo_guard = 0
        for srv_date, srv_odo, desc, cost in vehicle_events:
            safe_odo = min(vehicle.mileage, max(prev_odo_guard, srv_odo))
            prev_odo_guard = safe_odo
            maintenance_records.append(
                Maintenance(
                    vehicle_id=vehicle.id,
                    service_date=srv_date,
                    mileage_at_service=safe_odo,
                    description=desc,
                    cost=cost,
                )
            )

    db.add_all(maintenance_records)
    db.flush()


def verify_consistency(db: Session) -> None:
    checks = {
        "Наложения рейсов у одного ТС": """
            SELECT COUNT(*) FROM trips a
            JOIN trips b ON a.vehicle_id = b.vehicle_id AND a.id < b.id
            WHERE a.departure_time < COALESCE(b.arrival_time, NOW())
              AND b.departure_time < COALESCE(a.arrival_time, NOW())
        """,
        "Наложения рейсов у одного водителя": """
            SELECT COUNT(*) FROM trips a
            JOIN trips b ON a.driver_id = b.driver_id AND a.id < b.id
            WHERE a.departure_time < COALESCE(b.arrival_time, NOW())
              AND b.departure_time < COALESCE(a.arrival_time, NOW())
        """,
        "Телепортации ТС между городами": """
            WITH route_bounds AS (
                SELECT route_id,
                       (ARRAY_AGG(point_name ORDER BY order_number ASC))[1] AS start_city,
                       (ARRAY_AGG(point_name ORDER BY order_number DESC))[1] AS end_city
                FROM route_points GROUP BY route_id
            ),
            ordered AS (
                SELECT t.vehicle_id, rb.start_city,
                       LAG(rb.end_city) OVER (PARTITION BY t.vehicle_id ORDER BY t.departure_time, t.id) AS prev_end_city
                FROM trips t JOIN route_bounds rb ON rb.route_id = t.route_id
            )
            SELECT COUNT(*) FROM ordered WHERE prev_end_city IS NOT NULL AND start_city <> prev_end_city
        """,
        "Нарушения границы веса (<=4.5 т ГАЗон / >4.5 т тягач)": """
            SELECT COUNT(*) FROM trips t
            JOIN vehicles v ON v.id = t.vehicle_id
            JOIN vehicle_models vm ON vm.id = v.model_id
            JOIN (SELECT request_id, SUM(weight_kg) AS w FROM cargos GROUP BY request_id) c
              ON c.request_id = t.request_id
            WHERE (c.w <= 4500 AND vm.capacity_kg > 5000)
               OR (c.w > 4500 AND vm.capacity_kg <= 5000)
               OR (c.w > vm.capacity_kg)
        """,
        "Водитель на тягаче (>10 т) без категории CE": """
            SELECT COUNT(*) FROM trips t
            JOIN vehicles v ON v.id = t.vehicle_id
            JOIN vehicle_models vm ON vm.id = v.model_id
            WHERE vm.capacity_kg > 10000
              AND NOT EXISTS (
                  SELECT 1 FROM driver_categories dc
                  JOIN license_categories lc ON lc.id = dc.category_id
                  WHERE dc.driver_id = t.driver_id AND lc.category_name = 'CE'
              )
        """,
        "Разрыв C -> CE меньше 1 года (365 дн.)": """
            SELECT COUNT(*) FROM driver_categories dc_ce
            JOIN license_categories lc_ce ON lc_ce.id = dc_ce.category_id AND lc_ce.category_name = 'CE'
            JOIN driver_categories dc_c ON dc_c.driver_id = dc_ce.driver_id
            JOIN license_categories lc_c ON lc_c.id = dc_c.category_id AND lc_c.category_name = 'C'
            WHERE (dc_ce.issue_date - dc_c.issue_date) < 365
        """,
        "Разрывы одометра между ПЛ одной машины": """
            WITH ordered AS (
                SELECT t.vehicle_id, w.odometer_start,
                       LAG(w.odometer_end) OVER (PARTITION BY t.vehicle_id ORDER BY t.departure_time, t.id) AS prev_end
                FROM waybills w JOIN trips t ON t.id = w.trip_id
            )
            SELECT COUNT(*) FROM ordered WHERE prev_end IS NOT NULL AND odometer_start <> prev_end
        """,
        "Разрывы остатка топлива между ПЛ одной машины": """
            WITH ordered AS (
                SELECT t.vehicle_id, w.fuel_start_liters,
                       LAG(w.fuel_end_liters) OVER (PARTITION BY t.vehicle_id ORDER BY t.departure_time, t.id) AS prev_fuel
                FROM waybills w JOIN trips t ON t.id = w.trip_id
            )
            SELECT COUNT(*) FROM ordered WHERE prev_fuel IS NOT NULL AND fuel_start_liters <> prev_fuel
        """,
        "Несовпадение vehicles.mileage с последним ПЛ": """
            WITH last_wb AS (
                SELECT DISTINCT ON (t.vehicle_id)
                       t.vehicle_id, COALESCE(w.odometer_end, w.odometer_start) AS last_odo
                FROM waybills w JOIN trips t ON t.id = w.trip_id
                ORDER BY t.vehicle_id, t.departure_time DESC, t.id DESC
            )
            SELECT COUNT(*) FROM vehicles v JOIN last_wb lw ON lw.vehicle_id = v.id
            WHERE v.mileage <> lw.last_odo
        """,
        "Заправки вне временного окна или пробега рейса": """
            SELECT COUNT(*) FROM fuelings f
            LEFT JOIN trips t ON t.id = f.trip_id
            LEFT JOIN waybills w ON w.trip_id = f.trip_id
            WHERE f.trip_id IS NULL
               OR f.fueling_date < t.departure_time
               OR (t.arrival_time IS NOT NULL AND f.fueling_date > t.arrival_time)
               OR f.odometer_km < w.odometer_start
               OR (w.odometer_end IS NOT NULL AND f.odometer_km > w.odometer_end)
        """,
        "Залив выше объёма бака ГАЗон Next (>105 л)": """
            SELECT COUNT(*) FROM fuelings f
            JOIN vehicles v ON v.id = f.vehicle_id
            JOIN vehicle_models vm ON vm.id = v.model_id
            WHERE vm.model_name = 'ГАЗон Next' AND f.volume_liters > 105
        """,
        "Нарушения РТО (рейс >600 км короче 18 ч)": """
            SELECT COUNT(*) FROM trips t
            JOIN waybills w ON w.trip_id = t.id
            WHERE t.arrival_time IS NOT NULL
              AND (w.odometer_end - w.odometer_start) > 600
              AND EXTRACT(EPOCH FROM (t.arrival_time - t.departure_time)) / 3600.0 < 18
        """,
        "Нарушения монотонности пробега в ТО": """
            WITH ordered AS (
                SELECT vehicle_id, mileage_at_service,
                       LAG(mileage_at_service) OVER (PARTITION BY vehicle_id ORDER BY service_date, id) AS prev_m
                FROM maintenance
            )
            SELECT COUNT(*) FROM ordered WHERE prev_m IS NOT NULL AND mileage_at_service < prev_m
        """,
    }
    print("Проверка согласованности БД (13 инвариантов):")
    for title, sql_query in checks.items():
        bad = db.execute(text(sql_query)).scalar_one()
        status = "OK" if bad == 0 else f"ОШИБОК: {bad}"
        print(f"  - {title}: {status}")

    counts = {
        "рейсов": db.scalar(select(func.count(Trip.id))) or 0,
        "путевых листов": db.scalar(select(func.count(Waybill.id))) or 0,
        "заправок": db.scalar(select(func.count(Fueling.id))) or 0,
        "записей ТО": db.scalar(select(func.count(Maintenance.id))) or 0,
    }
    print(
        f"Итого: {counts['рейсов']} рейсов, {counts['путевых листов']} ПЛ, "
        f"{counts['заправок']} заправок (~{counts['заправок'] / 40:.1f} на ТС/год), "
        f"{counts['записей ТО']} записей ТО (~{counts['записей ТО'] / 40:.1f} на ТС за 2 года)."
    )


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
            routes, route_endpoints = seed_routes(db)
            clients, vehicles = seed_clients_and_vehicles(db, models)
            drivers, driver_codes = seed_drivers(db, categories)
            requests, weight_by_req = seed_requests_and_cargos(db, clients)
            seed_fleet_operations(
                db=db,
                requests=requests,
                weight_by_req=weight_by_req,
                vehicles=vehicles,
                models=models,
                drivers=drivers,
                driver_codes=driver_codes,
                routes=routes,
                route_endpoints=route_endpoints,
                tariffs=tariffs,
            )
            db.commit()
            print(f"Согласованные тестовые данные сгенерированы (добавлено пользователей: {created_users}).")
            verify_consistency(db)
        elif created_users > 0:
            db.commit()
            print(f"Добавлено тестовых пользователей: {created_users}.")
        else:
            print("База данных уже содержит записи (для перегенерации передайте --reset).")


if __name__ == "__main__":
    args = parse_args()
    run_seed(reset=args.reset)

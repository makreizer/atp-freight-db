-- Схема базы данных: Автотранспортное предприятие (грузоперевозки)
-- СУБД: PostgreSQL 16+

-- 1. Клиенты (грузоотправители)
CREATE TABLE clients (
    id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name            VARCHAR(200) NOT NULL,
    contact_person  VARCHAR(150) NOT NULL,
    phone           VARCHAR(30)  NOT NULL UNIQUE
);

-- 2. Заявки на перевозку
CREATE TABLE transport_requests (
    id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id       INTEGER      NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
    request_date    DATE         NOT NULL DEFAULT CURRENT_DATE,
    status          VARCHAR(30)  NOT NULL DEFAULT 'new'
                    CHECK (status IN ('new', 'confirmed', 'in_progress', 'completed', 'cancelled'))
);

-- 3. Грузы
CREATE TABLE cargos (
    id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id      INTEGER        NOT NULL REFERENCES transport_requests(id) ON DELETE CASCADE,
    description     TEXT           NOT NULL,
    weight_kg       NUMERIC(10, 2) NOT NULL CHECK (weight_kg > 0),
    volume_m3       NUMERIC(10, 2) NOT NULL CHECK (volume_m3 > 0)
);

-- 4. Тарифы
CREATE TABLE tariffs (
    id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name            VARCHAR(120)   NOT NULL UNIQUE,
    price_per_km    NUMERIC(10, 2) NOT NULL CHECK (price_per_km >= 0),
    price_per_kg    NUMERIC(10, 2) NOT NULL CHECK (price_per_kg >= 0)
);

-- 5. Маршруты
CREATE TABLE routes (
    id                  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name                VARCHAR(200)   NOT NULL UNIQUE,
    total_distance_km   NUMERIC(10, 2) NOT NULL CHECK (total_distance_km > 0)
);

-- 6. Пункты маршрута
CREATE TABLE route_points (
    id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    route_id        INTEGER      NOT NULL REFERENCES routes(id) ON DELETE CASCADE,
    order_number    SMALLINT     NOT NULL CHECK (order_number > 0),
    point_name      VARCHAR(200) NOT NULL,
    CONSTRAINT uq_route_point_order UNIQUE (route_id, order_number)
);

-- 7. Модели транспортных средств
CREATE TABLE vehicle_models (
    id                      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    model_name              VARCHAR(150)   NOT NULL UNIQUE,
    capacity_kg             INTEGER        NOT NULL CHECK (capacity_kg > 0),
    base_fuel_consumption   NUMERIC(5, 2)  NOT NULL CHECK (base_fuel_consumption > 0),
    service_interval_km     INTEGER        NOT NULL DEFAULT 15000 CHECK (service_interval_km > 0),
    service_interval_days   INTEGER        NOT NULL DEFAULT 180   CHECK (service_interval_days > 0)
);

-- 8. Транспортные средства
CREATE TABLE vehicles (
    id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    model_id        INTEGER     NOT NULL REFERENCES vehicle_models(id) ON DELETE RESTRICT,
    plate_number    VARCHAR(20) NOT NULL UNIQUE,
    mileage         INTEGER     NOT NULL DEFAULT 0 CHECK (mileage >= 0)
);

-- 9. Водители
CREATE TABLE drivers (
    id                  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name           VARCHAR(150) NOT NULL,
    experience_years    SMALLINT     NOT NULL DEFAULT 0 CHECK (experience_years >= 0 AND experience_years <= 70)
);

-- 10. Категории водительского удостоверения
CREATE TABLE license_categories (
    id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    category_name   VARCHAR(10) NOT NULL UNIQUE
);

-- 11. Связь M:N Водитель <-> Категория ВУ (с собственным атрибутом issue_date)
CREATE TABLE driver_categories (
    driver_id       INTEGER NOT NULL REFERENCES drivers(id) ON DELETE CASCADE,
    category_id     INTEGER NOT NULL REFERENCES license_categories(id) ON DELETE RESTRICT,
    issue_date      DATE    NOT NULL CHECK (issue_date <= CURRENT_DATE),
    PRIMARY KEY (driver_id, category_id)
);

-- 12. Рейсы
CREATE TABLE trips (
    id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id      INTEGER        NOT NULL REFERENCES transport_requests(id) ON DELETE RESTRICT,
    vehicle_id      INTEGER        NOT NULL REFERENCES vehicles(id) ON DELETE RESTRICT,
    driver_id       INTEGER        NOT NULL REFERENCES drivers(id) ON DELETE RESTRICT,
    route_id        INTEGER        NOT NULL REFERENCES routes(id) ON DELETE RESTRICT,
    tariff_id       INTEGER        NOT NULL REFERENCES tariffs(id) ON DELETE RESTRICT,
    departure_time  TIMESTAMPTZ    NOT NULL,
    arrival_time    TIMESTAMPTZ,
    total_cost      NUMERIC(12, 2) NOT NULL CHECK (total_cost >= 0),
    CONSTRAINT chk_trip_times CHECK (arrival_time IS NULL OR arrival_time >= departure_time)
);

-- 13. Путевые листы (связь 1:1 с таблицей trips)
CREATE TABLE waybills (
    id                  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    trip_id             INTEGER        NOT NULL UNIQUE REFERENCES trips(id) ON DELETE CASCADE,
    waybill_number      VARCHAR(50)    NOT NULL UNIQUE,
    issue_date          DATE           NOT NULL DEFAULT CURRENT_DATE,
    odometer_start      INTEGER        NOT NULL CHECK (odometer_start >= 0),
    odometer_end        INTEGER,
    fuel_start_liters   NUMERIC(7, 2)  NOT NULL CHECK (fuel_start_liters >= 0),
    fuel_end_liters     NUMERIC(7, 2),
    CONSTRAINT chk_waybill_odometer CHECK (odometer_end IS NULL OR odometer_end >= odometer_start),
    CONSTRAINT chk_waybill_fuel_end CHECK (fuel_end_liters IS NULL OR fuel_end_liters >= 0)
);

-- 14. Техническое обслуживание и ремонты
CREATE TABLE maintenance (
    id                  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vehicle_id          INTEGER        NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
    service_date        DATE           NOT NULL,
    mileage_at_service  INTEGER        NOT NULL CHECK (mileage_at_service >= 0),
    description         TEXT           NOT NULL,
    cost                NUMERIC(12, 2) NOT NULL CHECK (cost >= 0)
);

-- 15. Заправки
CREATE TABLE fuelings (
    id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vehicle_id      INTEGER        NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
    trip_id         INTEGER        REFERENCES trips(id) ON DELETE SET NULL,
    fueling_date    TIMESTAMPTZ    NOT NULL,
    odometer_km     INTEGER        NOT NULL CHECK (odometer_km >= 0),
    volume_liters   NUMERIC(7, 2)  NOT NULL CHECK (volume_liters > 0),
    total_sum       NUMERIC(12, 2) NOT NULL CHECK (total_sum >= 0)
);

-- 16. Пользователи приложения (Базовое задание 1)
CREATE TABLE users (
    id              INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username        VARCHAR(64)  NOT NULL UNIQUE,
    full_name       VARCHAR(150) NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    role            VARCHAR(20)  NOT NULL CHECK (role IN ('admin', 'dispatcher', 'mechanic')),
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    token_version   INTEGER      NOT NULL DEFAULT 1 CHECK (token_version >= 1),
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Индексы по внешним ключам и часто фильтруемым атрибутам
CREATE INDEX idx_transport_requests_client_id ON transport_requests(client_id);
CREATE INDEX idx_transport_requests_status_date ON transport_requests(status, request_date);

CREATE INDEX idx_cargos_request_id ON cargos(request_id);
CREATE INDEX idx_route_points_route_id ON route_points(route_id);
CREATE INDEX idx_vehicles_model_id ON vehicles(model_id);
CREATE INDEX idx_driver_categories_category_id ON driver_categories(category_id);

CREATE INDEX idx_trips_request_id ON trips(request_id);
CREATE INDEX idx_trips_vehicle_id ON trips(vehicle_id);
CREATE INDEX idx_trips_driver_id ON trips(driver_id);
CREATE INDEX idx_trips_route_id ON trips(route_id);
CREATE INDEX idx_trips_tariff_id ON trips(tariff_id);
CREATE INDEX idx_trips_departure_time ON trips(departure_time);

CREATE INDEX idx_maintenance_vehicle_date ON maintenance(vehicle_id, service_date DESC);

CREATE INDEX idx_fuelings_vehicle_date ON fuelings(vehicle_id, fueling_date DESC);
CREATE INDEX idx_fuelings_trip_id ON fuelings(trip_id);

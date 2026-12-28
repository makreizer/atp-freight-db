# АИС «Автотранспортное предприятие (грузоперевозки)»

Веб-приложение для автоматизации работы с реляционной базой данных грузового автотранспортного предприятия. Курсовая работа по дисциплине «Базы данных» (БГТУ им. В. Г. Шухова, кафедра ПОВТиАС, гр. ПВ-242).

## Назначение системы
- учёт автопарка, моделей транспортных средств и водительского состава (включая категории ВУ);
- ведение базы клиентов (с категоризацией лояльности `standard` / `regular` / `vip`), заявок и грузов;
- планирование маршрутов и промежуточных точек, оформление рейсов и путевых листов;
- учёт пробега, заправок и технического обслуживания ТС;
- расчёт стоимости перевозок по тарифам, аналитическая отчётность и экспорт в PDF/CSV;
- разграничение прав доступа по ролям (RBAC), кэширование ответов и автоматизированное резервное копирование.

## Стек технологий
- **СУБД:** PostgreSQL 17 (`postgres:17-alpine`)
- **Кэш:** Redis 7 (`redis:7-alpine`)
- **Backend:** Python 3.13, FastAPI, SQLAlchemy 2.0, Alembic, Argon2 (`argon2-cffi`), PyJWT, ReportLab, Faker
- **Frontend:** HTML5, CSS3, Vanilla JavaScript (SPA), Bootstrap 5, Bootstrap Icons, Chart.js (локальные vendor-файлы)
- **Инфраструктура:** Docker, Docker Compose

## Архитектура Docker Compose
Стек состоит из пяти сервисов:
- `postgres` — СУБД PostgreSQL 17 с именованным томом `pg_data` и `healthcheck` (`pg_isready`);
- `redis` — брокер кэша Redis 7 с `healthcheck` (`redis-cli ping`);
- `init` — одноразовый контейнер инициализации (`database/init_container.py`): применяет миграции `alembic upgrade head`, при чистой БД дополнительно накатывает `database/roles.sql` и `database/seeds/seed_data.py`, завершается с кодом `0`;
- `backend` — FastAPI-приложение (`uvicorn`, порт `8000`) с `healthcheck` на `/health`, монтированием каталогов дампов и фронтенда;
- `backup` — планировщик резервного копирования (`database/backup/scheduler.py`, интервал по умолчанию 24 ч, настраивается через `BACKUP_INTERVAL_HOURS` и `BACKUP_RETENTION_DAYS`).

## Быстрый старт с нуля
1. Подготовьте файл переменных окружения и при необходимости замените пароли и `SECRET_KEY`:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Соберите образы и поднимите весь стек одной командой:
   ```powershell
   docker compose up -d --build
   ```
3. Проверьте состояние сервисов:
   ```powershell
   docker compose ps -a
   ```
   Ожидаемое состояние: `atp_postgres`, `atp_redis`, `atp_backend` — `healthy`; `atp_init` — `Exited (0)`; `atp_backup` — `Up`.

После запуска доступны:
- **Веб-интерфейс:** `http://localhost:8000`
- **Документация API (Swagger):** `http://localhost:8000/docs`
- **Проверка доступности:** `http://localhost:8000/health`

## Ролевая модель доступа и тестовые учётные записи
Учётные записи создаются скриптом `database/seeds/seed_data.py` (пароли хешируются через Argon2 и могут переопределяться переменными `SEED_*_PASSWORD`):

| Логин | Роль | Пароль по умолчанию | Основные права |
|---|---|---|---|
| `admin` | Администратор | `Admin1234!` | Полный доступ, управление пользователями, ролями и резервным копированием |
| `dispatcher` | Диспетчер | `Dispatcher1234!` | Клиенты, заявки, грузы, маршруты, рейсы, путевые листы, тарифы |
| `mechanic` | Механик | `Mechanic1234!` | Автопарк, заправки, техническое обслуживание и контроль сроков ТО |

## Реализованные вариативные задания

### Задание 11. Управление миграциями схемы (Alembic)
Цепочка последовательных ревизий по паттерну **Expand → Backfill → Contract**:
- `0001_initial_schema` — создание 16 предметных таблиц и индексов;
- `0002_client_tier_trip_notes` — добавление `clients.tier`, индекса `idx_clients_tier` и `trips.notes`;
- `0003_populate_client_tier` — заполнение `clients.tier` по истории заявок (`vip`: 11, `regular`: 61, `standard`: 8), установка `NOT NULL`, `DEFAULT 'standard'` и ограничения `CHECK chk_client_tier`.

Основные команды:
```powershell
docker compose exec backend alembic history
docker compose exec backend alembic current
docker compose exec backend alembic upgrade head
docker compose exec backend alembic downgrade 0001_initial_schema
```

### Задание 13. Контейнеризация приложения
Полный запуск с нуля через `docker compose up -d --build` с проверками `healthcheck`, автоматической инициализацией БД (`init`) и фоновым планировщиком бэкапов (`backup`).

### Задание 14. Кэширование в Redis
Подключено кэширование ответов с автоматической инвалидацией при изменении данных во всех роутерах. По результатам бенчмарка `scripts/bench_cache.py` (200 запросов):
- среднее время ответа: **7.29 мс → 4.00 мс** (ускорение **~1.82×**);
- доля попаданий в кэш (**Hit Rate**): **84.0%**.

Повторный запуск бенчмарка:
```powershell
Get-Content scripts\bench_cache.py -Raw -Encoding UTF8 | docker compose exec -T backend python -
```

## Резервное копирование и проверка восстановления
Логи планировщика:
```powershell
docker compose logs backup --tail 15
```
Ручное создание дампа:
```powershell
docker compose exec backend python /workspace/database/backup/backup_db.py
```
Бинарные дампы (`*.dump`) и контрольные суммы (`*.sha256`) сохраняются в `database/backup/dumps/` и исключены из Git. Контрольное восстановление дампа `atp_freight_20261228_083533.dump` (142 802 байт, 121 объект, SHA-256 `b921fd3ef73cd5f181992e2ae20669f6453770dc9eeaabe36e521831b38c7842`) через `pg_restore` подтвердило совпадение всех 17 таблиц (6 122 строки).

## Структура репозитория
```text
atp-freight-db/
├── backend/
│   ├── alembic/versions/       # Миграции 0001–0003
│   ├── app/
│   │   ├── models/             # ORM-модели (auth, fleet, logistics)
│   │   ├── routers/            # REST API (admin, auth, drivers, fleet, logistics_refs, reports, requests, trips)
│   │   ├── schemas/            # Pydantic-схемы
│   │   ├── services/           # Отчёты и экспорт (PDF/CSV)
│   │   ├── cache.py            # Клиент и инвалидация Redis
│   │   ├── config.py           # Настройки окружения
│   │   ├── database.py         # Подключение SQLAlchemy
│   │   ├── main.py             # Точка входа FastAPI
│   │   └── security.py         # Argon2 + JWT + RBAC
│   ├── alembic.ini
│   ├── Dockerfile
│   └── requirements.txt
├── database/
│   ├── backup/                 # backup_db.py, restore_db.py, scheduler.py, README.md, dumps/
│   ├── seeds/seed_data.py      # Генерация тестовых данных
│   ├── init_container.py       # Инициализация контейнера БД и запуск Alembic
│   ├── roles.sql               # Роли и права PostgreSQL
│   └── schema.sql              # DDL-схема БД
├── docs/                       # Схема модели БД (image.png)
├── frontend/                   # SPA: index.html, css/, js/, vendor/
├── screenshots/                # Скриншоты интерфейса по ролям (12 файлов)
├── scripts/                    # bench_cache.py, e2e_check.py
├── .env.example
└── docker-compose.yml
```
import os
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path("/workspace/database")
BACKEND_DIR = Path("/workspace/backend")
PG_ENV = {
    **os.environ,
    "PGPASSWORD": os.environ.get("POSTGRES_PASSWORD", "atp_strong_password_2026"),
}
PG_HOST = os.environ.get("POSTGRES_HOST", "postgres")
PG_PORT = os.environ.get("POSTGRES_PORT", "5432")
PG_USER = os.environ.get("POSTGRES_USER", "atp_app")
PG_DB = os.environ.get("POSTGRES_DB", "atp_freight")


def run_psql(args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    cmd = ["psql", "-h", PG_HOST, "-p", PG_PORT, "-U", PG_USER, "-d", PG_DB, *args]
    return subprocess.run(cmd, env=PG_ENV, check=check, text=True, capture_output=True)


def run_alembic_upgrade() -> None:
    print("[init] Применяем миграции Alembic (alembic upgrade head)...")
    subprocess.run(["alembic", "upgrade", "head"], cwd=str(BACKEND_DIR), check=True)


def main() -> None:
    res = run_psql(["-tAc", "SELECT to_regclass('public.users');"])
    already_initialized = res.stdout.strip() == "users"

    if already_initialized:
        print("[init] База данных уже инициализирована, проверяем актуальность миграций...")
        run_alembic_upgrade()
        print("[init] Миграции актуальны.")
        return

    print("[init] Чистая БД — создаём схему через Alembic...")
    run_alembic_upgrade()

    roles_file = BASE_DIR / "roles.sql"
    if roles_file.exists():
        print("[init] Применяем database/roles.sql...")
        r = run_psql(["-f", str(roles_file)], check=False)
        if r.returncode != 0:
            print(f"[init] Предупреждение roles.sql: {r.stderr.strip()}")

    seed_file = BASE_DIR / "seeds" / "seed_data.py"
    if seed_file.exists():
        print("[init] Запускаем database/seeds/seed_data.py...")
        subprocess.run([sys.executable, str(seed_file)], check=True)

    print("[init] Инициализация базы данных завершена успешно.")


if __name__ == "__main__":
    main()

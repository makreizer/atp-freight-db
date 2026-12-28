import os
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path("/workspace/database")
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


def main() -> None:
    res = run_psql(["-tAc", "SELECT to_regclass('public.users');"])
    if res.stdout.strip() == "users":
        print("[init] Схема БД уже инициализирована, повторное заполнение не требуется.")
        return

    print("[init] Применяем database/schema.sql...")
    run_psql(["-v", "ON_ERROR_STOP=1", "-f", str(BASE_DIR / "schema.sql")])

    roles_file = BASE_DIR / "roles.sql"
    if roles_file.exists():
        print("[init] Применяем database/roles.sql...")
        r = run_psql(["-f", str(roles_file)], check=False)
        if r.returncode != 0:
            print(f"[init] Предупреждение roles.sql (возможно, роли уже созданы): {r.stderr.strip()}")

    seed_file = BASE_DIR / "seeds" / "seed_data.py"
    if seed_file.exists():
        print("[init] Запускаем database/seeds/seed_data.py...")
        subprocess.run([sys.executable, str(seed_file)], check=True)

    print("[init] Инициализация базы данных завершена успешно.")


if __name__ == "__main__":
    main()

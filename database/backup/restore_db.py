import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
from typing import Optional

import psycopg
from psycopg import sql
from sqlalchemy.engine import URL, make_url

BACKUP_DIR = Path(__file__).resolve().parent
if str(BACKUP_DIR) not in sys.path:
    sys.path.insert(0, str(BACKUP_DIR))

from backup_db import (  # noqa: E402
    DEFAULT_BACKUP_DIR,
    compute_sha256,
    find_pg_tool,
    load_database_url,
    verify_dump_archive,
)

CHECK_TABLES = ("users", "clients", "vehicles", "drivers", "trips", "waybills")


def resolve_backup_file(backup_file: Optional[Path], backup_dir: Path) -> Path:
    if backup_file is not None:
        if not backup_file.is_file():
            raise FileNotFoundError(f"Файл резервной копии не найден: {backup_file}")
        return backup_file

    dumps = sorted(
        backup_dir.glob("*.dump"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    if not dumps:
        raise FileNotFoundError(f"В каталоге {backup_dir} нет файлов *.dump")
    return dumps[0]


def verify_checksum_if_present(dump_path: Path) -> Optional[str]:
    checksum_path = dump_path.with_suffix(".dump.sha256")
    actual = compute_sha256(dump_path)
    if not checksum_path.is_file():
        return None
    expected = checksum_path.read_text(encoding="utf-8").strip().split()[0]
    if actual != expected:
        raise RuntimeError(
            f"Контрольная сумма SHA-256 не совпадает! Ожидалось: {expected}, получено: {actual}"
        )
    return actual


def pg_connect(url: URL, dbname: str, autocommit: bool = False) -> psycopg.Connection:
    return psycopg.connect(
        host=url.host or "localhost",
        port=url.port or 5432,
        user=url.username or "postgres",
        password=url.password,
        dbname=dbname,
        autocommit=autocommit,
    )


def run_pg_restore(url: URL, target_db: str, dump_path: Path, clean: bool) -> None:
    pg_restore = find_pg_tool("pg_restore")
    cmd = [
        pg_restore,
        "-h",
        url.host or "localhost",
        "-p",
        str(url.port or 5432),
        "-U",
        url.username or "postgres",
        "-d",
        target_db,
        "--no-owner",
        "--no-privileges",
        "--exit-on-error",
    ]
    if clean:
        cmd.extend(["--clean", "--if-exists"])
    cmd.append(str(dump_path))

    env = os.environ.copy()
    if url.password:
        env["PGPASSWORD"] = url.password

    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Ошибка pg_restore: {proc.stderr.strip()}")


def collect_db_summary(url: URL, dbname: str) -> tuple[int, dict[str, int]]:
    with pg_connect(url, dbname) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM information_schema.tables
                WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
                """
            )
            tables_count = int(cur.fetchone()[0])

            counts: dict[str, int] = {}
            for table_name in CHECK_TABLES:
                cur.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM information_schema.tables
                        WHERE table_schema = 'public' AND table_name = %s
                    )
                    """,
                    (table_name,),
                )
                if cur.fetchone()[0]:
                    cur.execute(
                        sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(table_name))
                    )
                    counts[table_name] = int(cur.fetchone()[0])
    return tables_count, counts


def verify_restore_in_temp_db(url: URL, dump_path: Path) -> tuple[int, dict[str, int]]:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    temp_db = f"atp_verify_{stamp}"

    with pg_connect(url, "postgres", autocommit=True) as admin_conn:
        with admin_conn.cursor() as cur:
            cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(temp_db)))

    try:
        run_pg_restore(url, temp_db, dump_path, clean=False)
        return collect_db_summary(url, temp_db)
    finally:
        with pg_connect(url, "postgres", autocommit=True) as admin_conn:
            with admin_conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT pg_terminate_backend(pid)
                    FROM pg_stat_activity
                    WHERE datname = %s AND pid <> pg_backend_pid()
                    """,
                    (temp_db,),
                )
                cur.execute(
                    sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db))
                )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Проверка и восстановление резервной копии PostgreSQL."
    )
    parser.add_argument(
        "--backup-file",
        type=Path,
        default=None,
        help="Путь к файлу *.dump (если не указан, берётся самый свежий из --backup-dir)",
    )
    parser.add_argument(
        "--backup-dir",
        type=Path,
        default=DEFAULT_BACKUP_DIR,
        help="Каталог с резервными копиями (по умолчанию database/backup/dumps)",
    )
    parser.add_argument(
        "--target-db",
        type=str,
        default=None,
        help="Имя целевой БД (по умолчанию берётся из DATABASE_URL)",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Безопасная проверка: восстановление во временную БД с последующим удалением",
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Обязательное подтверждение перезаписи целевой БД при полном восстановлении",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        url = make_url(load_database_url())
        target_db = args.target_db or url.database
        if not target_db:
            raise ValueError("Не указано имя целевой базы данных")

        dump_path = resolve_backup_file(args.backup_file, args.backup_dir)
        sha256_hex = verify_checksum_if_present(dump_path)
        toc_entries = verify_dump_archive(dump_path)

        print(f"Выбран дамп: {dump_path}")
        print(f"Объектов в архиве: {toc_entries}")
        if sha256_hex:
            print(f"SHA-256 подтверждён: {sha256_hex}")
        else:
            print("Файл .sha256 отсутствует, проверка контрольной суммы пропущена.")

        if args.verify_only:
            tables_count, counts = verify_restore_in_temp_db(url, dump_path)
            print(f"Тестовое восстановление успешно! Таблиц в схеме public: {tables_count}")
            for name, cnt in counts.items():
                print(f"  - {name}: {cnt} записей")
            return 0

        if not args.confirm:
            print(
                "[ОТМЕНА] Для перезаписи рабочей БД укажите флаг --confirm "
                "(или используйте --verify-only для безопасной проверки).",
                file=sys.stderr,
            )
            return 2

        run_pg_restore(url, target_db, dump_path, clean=True)
        tables_count, counts = collect_db_summary(url, target_db)
        print(f"База данных '{target_db}' восстановлена. Таблиц: {tables_count}")
        for name, cnt in counts.items():
            print(f"  - {name}: {cnt} записей")
        return 0
    except Exception as exc:
        print(f"[ОШИБКА] Восстановление не выполнено: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

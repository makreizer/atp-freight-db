import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Optional

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_BACKUP_DIR = Path(__file__).resolve().parent / "dumps"
DEFAULT_RETENTION_DAYS = 14
DEFAULT_KEEP_LAST = 7


def load_database_url() -> str:
    env_file = ROOT_DIR / ".env"
    if env_file.is_file():
        load_dotenv(env_file)
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise RuntimeError(
            "Переменная окружения DATABASE_URL не задана. Проверьте файл .env."
        )
    return db_url


def find_pg_tool(tool_name: str) -> str:
    direct = shutil.which(tool_name)
    if direct:
        return direct

    pg_root = Path("C:/Program Files/PostgreSQL")
    if pg_root.is_dir():
        candidates = sorted(
            pg_root.glob(f"*/bin/{tool_name}.exe"),
            reverse=True,
        )
        if candidates:
            return str(candidates[0])

    raise FileNotFoundError(
        f"Утилита {tool_name} не найдена в PATH и в C:\\Program Files\\PostgreSQL."
    )


def compute_sha256(file_path: Path) -> str:
    hasher = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify_dump_archive(dump_path: Path) -> int:
    pg_restore = find_pg_tool("pg_restore")
    result = subprocess.run(
        [pg_restore, "--list", str(dump_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Проверка архива pg_restore --list завершилась ошибкой: {result.stderr.strip()}"
        )
    toc_lines = [
        line for line in result.stdout.splitlines() if line.strip() and not line.startswith(";")
    ]
    return len(toc_lines)


def list_backups(backup_dir: Path = DEFAULT_BACKUP_DIR) -> list[dict[str, Any]]:
    if not backup_dir.is_dir():
        return []

    dumps = sorted(
        backup_dir.glob("*.dump"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    result: list[dict[str, Any]] = []
    for dump_path in dumps:
        stat = dump_path.stat()
        checksum_path = dump_path.with_suffix(".dump.sha256")
        sha256_value: Optional[str] = None
        if checksum_path.is_file():
            sha256_value = checksum_path.read_text(encoding="utf-8").strip().split()[0]
        result.append(
            {
                "filename": dump_path.name,
                "size_bytes": stat.st_size,
                "created_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
                "sha256": sha256_value,
            }
        )
    return result


def rotate_backups(
    backup_dir: Path = DEFAULT_BACKUP_DIR,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    keep_last: int = DEFAULT_KEEP_LAST,
) -> list[str]:
    if not backup_dir.is_dir():
        return []

    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    dumps = sorted(
        backup_dir.glob("*.dump"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )

    removed: list[str] = []
    for index, dump_path in enumerate(dumps):
        if index < keep_last:
            continue
        modified = datetime.fromtimestamp(dump_path.stat().st_mtime, tz=timezone.utc)
        if modified < cutoff:
            dump_path.unlink(missing_ok=True)
            dump_path.with_suffix(".dump.sha256").unlink(missing_ok=True)
            removed.append(dump_path.name)
    return removed


def create_backup(
    backup_dir: Path = DEFAULT_BACKUP_DIR,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    keep_last: int = DEFAULT_KEEP_LAST,
    database_url: Optional[str] = None,
) -> dict[str, Any]:
    url = make_url(database_url or load_database_url())
    if not url.database:
        raise ValueError("В DATABASE_URL не указано имя базы данных")

    pg_dump = find_pg_tool("pg_dump")
    backup_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dump_path = backup_dir / f"{url.database}_{stamp}.dump"
    checksum_path = dump_path.with_suffix(".dump.sha256")

    cmd = [
        pg_dump,
        "-h",
        url.host or "localhost",
        "-p",
        str(url.port or 5432),
        "-U",
        url.username or "postgres",
        "-F",
        "c",
        "-Z",
        "6",
        "-f",
        str(dump_path),
        url.database,
    ]
    env = os.environ.copy()
    if url.password:
        env["PGPASSWORD"] = url.password

    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        dump_path.unlink(missing_ok=True)
        raise RuntimeError(f"Ошибка pg_dump: {proc.stderr.strip()}")

    try:
        toc_entries = verify_dump_archive(dump_path)
    except Exception:
        dump_path.unlink(missing_ok=True)
        raise

    sha256_hex = compute_sha256(dump_path)
    checksum_path.write_text(f"{sha256_hex}  {dump_path.name}\n", encoding="utf-8")
    removed = rotate_backups(backup_dir, retention_days=retention_days, keep_last=keep_last)

    stat = dump_path.stat()
    return {
        "filename": dump_path.name,
        "path": str(dump_path),
        "size_bytes": stat.st_size,
        "created_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
        "sha256": sha256_hex,
        "toc_entries": toc_entries,
        "removed_old_backups": removed,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Создание резервной копии PostgreSQL с проверкой и ротацией."
    )
    parser.add_argument(
        "--backup-dir",
        type=Path,
        default=DEFAULT_BACKUP_DIR,
        help="Каталог для сохранения дампов (по умолчанию database/backup/dumps)",
    )
    parser.add_argument(
        "--retention-days",
        type=int,
        default=DEFAULT_RETENTION_DAYS,
        help="Срок хранения резервных копий в днях (по умолчанию 14)",
    )
    parser.add_argument(
        "--keep-last",
        type=int,
        default=DEFAULT_KEEP_LAST,
        help="Минимальное количество последних копий, которые не удаляются (по умолчанию 7)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        info = create_backup(
            backup_dir=args.backup_dir,
            retention_days=args.retention_days,
            keep_last=args.keep_last,
        )
    except Exception as exc:
        print(f"[ОШИБКА] Резервное копирование не выполнено: {exc}", file=sys.stderr)
        return 1

    print(f"Резервная копия создана: {info['path']}")
    print(f"Размер: {info['size_bytes']} байт | Объектов в дампе: {info['toc_entries']}")
    print(f"SHA-256: {info['sha256']}")
    if info["removed_old_backups"]:
        print(f"Удалено устаревших копий: {', '.join(info['removed_old_backups'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

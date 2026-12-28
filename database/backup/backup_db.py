import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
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
DEFAULT_RETENTION_DAYS = int(os.getenv("BACKUP_RETENTION_DAYS", "7"))
DEFAULT_KEEP_LAST = 7
LOG_FILENAME = "backup_log.jsonl"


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


def append_backup_log(backup_dir: Path, entry: dict[str, Any]) -> None:
    backup_dir.mkdir(parents=True, exist_ok=True)
    log_path = backup_dir / LOG_FILENAME
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_backup_logs(
    backup_dir: Path = DEFAULT_BACKUP_DIR,
    limit: int = 50,
) -> list[dict[str, Any]]:
    log_path = backup_dir / LOG_FILENAME
    if not log_path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    entries.reverse()
    return entries[:limit]


def rotate_sftp_backups(
    sftp: Any,
    remote_dir: str,
    retention_days: int,
    keep_last: int,
) -> list[str]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    entries = [
        attr
        for attr in sftp.listdir_attr(remote_dir)
        if attr.filename.endswith(".dump")
    ]
    entries.sort(key=lambda item: item.st_mtime or 0, reverse=True)

    removed: list[str] = []
    for index, attr in enumerate(entries):
        if index < keep_last:
            continue
        modified = datetime.fromtimestamp(attr.st_mtime or 0, tz=timezone.utc)
        if modified < cutoff:
            for fname in (attr.filename, f"{attr.filename}.sha256"):
                try:
                    sftp.remove(f"{remote_dir}/{fname}")
                except OSError:
                    pass
            removed.append(attr.filename)
    return removed


def upload_to_sftp(
    dump_path: Path,
    checksum_path: Path,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    keep_last: int = DEFAULT_KEEP_LAST,
) -> dict[str, Any]:
    host = os.getenv("BACKUP_SFTP_HOST", "").strip()
    if not host:
        return {
            "remote_status": "skipped",
            "remote_path": None,
            "remote_removed": [],
        }

    import paramiko

    port = int(os.getenv("BACKUP_SFTP_PORT", "22"))
    username = os.getenv("BACKUP_SFTP_USER", "atp_backup")
    password = os.getenv("BACKUP_SFTP_PASSWORD", "")
    remote_dir = os.getenv("BACKUP_SFTP_DIR", "upload").strip("/") or "upload"

    transport = paramiko.Transport((host, port))
    try:
        transport.connect(username=username, password=password)
        sftp = paramiko.SFTPClient.from_transport(transport)
        try:
            try:
                sftp.stat(remote_dir)
            except OSError:
                sftp.mkdir(remote_dir)

            remote_dump = f"{remote_dir}/{dump_path.name}"
            remote_sha = f"{remote_dir}/{checksum_path.name}"

            sftp.put(str(dump_path), remote_dump)
            sftp.put(str(checksum_path), remote_sha)

            remote_size = sftp.stat(remote_dump).st_size
            local_size = dump_path.stat().st_size
            if remote_size != local_size:
                raise RuntimeError(
                    f"Несовпадение размера на SFTP: локально {local_size} Б, на сервере {remote_size} Б"
                )

            remote_removed = rotate_sftp_backups(
                sftp,
                remote_dir=remote_dir,
                retention_days=retention_days,
                keep_last=keep_last,
            )
            return {
                "remote_status": "uploaded",
                "remote_path": f"sftp://{host}:{port}/{remote_dump}",
                "remote_removed": remote_removed,
            }
        finally:
            sftp.close()
    finally:
        transport.close()


def list_backups(backup_dir: Path = DEFAULT_BACKUP_DIR) -> list[dict[str, Any]]:
    if not backup_dir.is_dir():
        return []

    remote_by_file: dict[str, dict[str, Any]] = {}
    for log_entry in read_backup_logs(backup_dir, limit=500):
        fname = log_entry.get("filename")
        if fname and fname not in remote_by_file:
            remote_by_file[fname] = log_entry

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
        log_meta = remote_by_file.get(dump_path.name, {})
        result.append(
            {
                "filename": dump_path.name,
                "size_bytes": stat.st_size,
                "created_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
                "sha256": sha256_value,
                "remote_status": log_meta.get("remote_status"),
                "remote_path": log_meta.get("remote_path"),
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
    triggered_by: str = "cli",
) -> dict[str, Any]:
    started_at = datetime.now(timezone.utc)
    dump_name: Optional[str] = None
    size_bytes: Optional[int] = None
    sha256_hex: Optional[str] = None

    try:
        url = make_url(database_url or load_database_url())
        if not url.database:
            raise ValueError("В DATABASE_URL не указано имя базы данных")

        pg_dump = find_pg_tool("pg_dump")
        backup_dir.mkdir(parents=True, exist_ok=True)

        stamp = started_at.strftime("%Y%m%d_%H%M%S")
        dump_path = backup_dir / f"{url.database}_{stamp}.dump"
        dump_name = dump_path.name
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
        stat = dump_path.stat()
        size_bytes = stat.st_size

        sftp_info = upload_to_sftp(
            dump_path=dump_path,
            checksum_path=checksum_path,
            retention_days=retention_days,
            keep_last=keep_last,
        )

        removed = rotate_backups(backup_dir, retention_days=retention_days, keep_last=keep_last)
        finished_at = datetime.now(timezone.utc)

        msg = (
            f"Резервная копия создана и передана на SFTP ({sftp_info['remote_path']})"
            if sftp_info["remote_status"] == "uploaded"
            else "Резервная копия создана локально (BACKUP_SFTP_HOST не задан)"
        )
        append_backup_log(
            backup_dir,
            {
                "started_at": started_at.isoformat(),
                "finished_at": finished_at.isoformat(),
                "status": "SUCCESS",
                "filename": dump_path.name,
                "size_bytes": size_bytes,
                "sha256": sha256_hex,
                "toc_entries": toc_entries,
                "remote_status": sftp_info["remote_status"],
                "remote_path": sftp_info["remote_path"],
                "triggered_by": triggered_by,
                "message": msg,
            },
        )

        return {
            "filename": dump_path.name,
            "path": str(dump_path),
            "size_bytes": size_bytes,
            "created_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
            "sha256": sha256_hex,
            "toc_entries": toc_entries,
            "removed_old_backups": removed,
            "remote_status": sftp_info["remote_status"],
            "remote_path": sftp_info["remote_path"],
            "remote_removed": sftp_info["remote_removed"],
        }
    except Exception as exc:
        append_backup_log(
            backup_dir,
            {
                "started_at": started_at.isoformat(),
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "status": "FAILED",
                "filename": dump_name,
                "size_bytes": size_bytes,
                "sha256": sha256_hex,
                "remote_status": "failed",
                "remote_path": None,
                "triggered_by": triggered_by,
                "message": str(exc),
            },
        )
        raise


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Создание резервной копии PostgreSQL с проверкой, передачей на SFTP и ротацией."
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
        help="Срок хранения резервных копий в днях (по умолчанию BACKUP_RETENTION_DAYS или 7)",
    )
    parser.add_argument(
        "--keep-last",
        type=int,
        default=DEFAULT_KEEP_LAST,
        help="Минимальное количество последних копий, которые не удаляются (по умолчанию 7)",
    )
    parser.add_argument(
        "--triggered-by",
        type=str,
        default="cli",
        help="Инициатор резервного копирования (cli / scheduler / admin)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        info = create_backup(
            backup_dir=args.backup_dir,
            retention_days=args.retention_days,
            keep_last=args.keep_last,
            triggered_by=args.triggered_by,
        )
    except Exception as exc:
        print(f"[ОШИБКА] Резервное копирование не выполнено: {exc}", file=sys.stderr)
        return 1

    print(f"Резервная копия создана: {info['path']}")
    print(f"Размер: {info['size_bytes']} байт | Объектов в дампе: {info['toc_entries']}")
    print(f"SHA-256: {info['sha256']}")
    if info["remote_status"] == "uploaded":
        print(f"Передано на удалённый узел: {info['remote_path']}")
    else:
        print(f"Удалённый узел: {info['remote_status']}")
    if info["removed_old_backups"]:
        print(f"Удалено устаревших локальных копий: {', '.join(info['removed_old_backups'])}")
    if info["remote_removed"]:
        print(f"Удалено устаревших копий на SFTP: {', '.join(info['remote_removed'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
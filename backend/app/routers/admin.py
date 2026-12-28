from datetime import datetime
from pathlib import Path
import sys
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.cache import cache_invalidate_prefix, check_redis_health
from app.config import settings
from app.database import get_db
from app.models import User
from app.schemas.common import MessageResponse
from app.security import require_roles

ROOT_DIR = Path(__file__).resolve().parents[3]
BACKUP_SCRIPTS_DIR = ROOT_DIR / "database" / "backup"
if str(BACKUP_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(BACKUP_SCRIPTS_DIR))

import backup_db  # noqa: E402

router = APIRouter(prefix="/api/admin", tags=["Администрирование и резервное копирование"])

ADMIN_ROLES = ("admin",)


class AdminStatsOut(BaseModel):
    database_size_pretty: str
    database_size_bytes: int
    redis_status: str
    backups_count: int
    table_counts: dict[str, int]


class BackupItemOut(BaseModel):
    filename: str
    size_bytes: int
    created_at: datetime
    sha256: Optional[str] = None
    remote_status: Optional[str] = None
    remote_path: Optional[str] = None


class BackupCreateOut(BackupItemOut):
    toc_entries: int
    removed_old_backups: list[str]


class BackupLogItemOut(BaseModel):
    started_at: str
    finished_at: str
    status: str
    filename: Optional[str] = None
    size_bytes: Optional[int] = None
    sha256: Optional[str] = None
    remote_status: Optional[str] = None
    remote_path: Optional[str] = None
    triggered_by: str
    message: str


@router.get("/stats", response_model=AdminStatsOut)
def get_admin_stats(
    _: User = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> AdminStatsOut:
    size_row = db.execute(
        text(
            """
            SELECT
                pg_database_size(current_database()) AS size_bytes,
                pg_size_pretty(pg_database_size(current_database())) AS size_pretty
            """
        )
    ).mappings().one()

    counts_row = db.execute(
        text(
            """
            SELECT
                (SELECT COUNT(*) FROM users) AS users,
                (SELECT COUNT(*) FROM clients) AS clients,
                (SELECT COUNT(*) FROM vehicle_models) AS vehicle_models,
                (SELECT COUNT(*) FROM vehicles) AS vehicles,
                (SELECT COUNT(*) FROM drivers) AS drivers,
                (SELECT COUNT(*) FROM routes) AS routes,
                (SELECT COUNT(*) FROM tariffs) AS tariffs,
                (SELECT COUNT(*) FROM transport_requests) AS transport_requests,
                (SELECT COUNT(*) FROM cargos) AS cargos,
                (SELECT COUNT(*) FROM trips) AS trips,
                (SELECT COUNT(*) FROM waybills) AS waybills,
                (SELECT COUNT(*) FROM fuelings) AS fuelings,
                (SELECT COUNT(*) FROM maintenance) AS maintenance
            """
        )
    ).mappings().one()

    backups = backup_db.list_backups()
    return AdminStatsOut(
        database_size_pretty=str(size_row["size_pretty"]),
        database_size_bytes=int(size_row["size_bytes"]),
        redis_status=check_redis_health(),
        backups_count=len(backups),
        table_counts={key: int(val) for key, val in counts_row.items()},
    )


@router.get("/backups", response_model=list[BackupItemOut])
def get_backups_list(
    _: User = Depends(require_roles(*ADMIN_ROLES)),
) -> list[BackupItemOut]:
    return [BackupItemOut(**item) for item in backup_db.list_backups()]


@router.get("/backups/logs", response_model=list[BackupLogItemOut])
def get_backups_logs(
    limit: int = 50,
    _: User = Depends(require_roles(*ADMIN_ROLES)),
) -> list[BackupLogItemOut]:
    return [BackupLogItemOut(**item) for item in backup_db.read_backup_logs(limit=limit)]


@router.post(
    "/backups",
    response_model=BackupCreateOut,
    status_code=status.HTTP_201_CREATED,
)
def trigger_backup(
    current_user: User = Depends(require_roles(*ADMIN_ROLES)),
) -> BackupCreateOut:
    try:
        info = backup_db.create_backup(
            database_url=settings.database_url,
            triggered_by=getattr(current_user, "username", "admin"),
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Не удалось создать резервную копию: {exc}",
        ) from exc

    return BackupCreateOut(
        filename=info["filename"],
        size_bytes=info["size_bytes"],
        created_at=info["created_at"],
        sha256=info["sha256"],
        toc_entries=info["toc_entries"],
        removed_old_backups=info["removed_old_backups"],
        remote_status=info["remote_status"],
        remote_path=info["remote_path"],
    )


@router.delete("/cache", response_model=MessageResponse)
def flush_reports_cache(
    _: User = Depends(require_roles(*ADMIN_ROLES)),
) -> MessageResponse:
    deleted = cache_invalidate_prefix("reports")
    return MessageResponse(detail=f"Кэш отчётов в Redis очищен (удалено ключей: {deleted})")
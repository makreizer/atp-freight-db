import os
import signal
import subprocess
import sys
import time
from datetime import datetime

INTERVAL_HOURS = float(os.environ.get("BACKUP_INTERVAL_HOURS", "24"))
BACKUP_SCRIPT = "/workspace/database/backup/backup_db.py"
STOP_REQUESTED = False


def handle_signal(signum, frame) -> None:
    global STOP_REQUESTED
    STOP_REQUESTED = True


def run_backup() -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[backup-scheduler] {ts} — запуск резервного копирования...", flush=True)
    result = subprocess.run(
        [sys.executable, BACKUP_SCRIPT, "--triggered-by", "scheduler"],
        check=False,
    )
    if result.returncode == 0:
        print("[backup-scheduler] Резервная копия успешно создана и передана на SFTP.", flush=True)
    else:
        print(f"[backup-scheduler] Ошибка резервного копирования (код {result.returncode}).", flush=True)


def main() -> None:
    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    interval_sec = max(60, int(INTERVAL_HOURS * 3600))
    print(f"[backup-scheduler] Планировщик запущен (интервал: {INTERVAL_HOURS} ч).", flush=True)

    while not STOP_REQUESTED:
        run_backup()
        slept = 0
        while slept < interval_sec and not STOP_REQUESTED:
            step = min(10, interval_sec - slept)
            time.sleep(step)
            slept += step


if __name__ == "__main__":
    main()
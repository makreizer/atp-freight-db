# Резервное копирование и восстановление БД PostgreSQL

Каталог содержит скрипты автоматического резервного копирования, ротации и проверки восстановления базы данных ИС «Автотранспортное предприятие».

## 1. Создание резервной копии (вручную)

Из корня репозитория при активном `.venv`:

```powershell
python database/backup/backup_db.py
```

Что делает скрипт:
- читает `DATABASE_URL` из `.env`;
- создаёт сжатый дамп формата PostgreSQL custom (`-F c -Z 6`) в `database/backup/dumps/`;
- проверяет читаемость архива командой `pg_restore --list`;
- сохраняет контрольную сумму `.dump.sha256`;
- выполняет ротацию: удаляет дампы старше **14 дней**, но всегда сохраняет минимум **7 последних копий** (`--retention-days`, `--keep-last`).

## 2. Безопасная проверка восстановления (тест на временной БД)

Не затрагивает рабочую базу данных — создаёт временную БД `atp_verify_*`, разворачивает в неё последний дамп, проверяет количество таблиц и строк, после чего удаляет временную БД:

```powershell
python database/backup/restore_db.py --verify-only
```

## 3. Полное восстановление рабочей БД

Для защиты от случайной перезаписи требуется флаг `--confirm`:

```powershell
python database/backup/restore_db.py --confirm
```

Чтобы указать конкретный файл дампа:

```powershell
python database/backup/restore_db.py --backup-file database/backup/dumps/atp_freight_20261226_020000.dump --confirm
```

## 4. Настройка запуска по расписанию

### Windows (Планировщик заданий — ежедневно в 02:00)

```powershell
schtasks /Create /TN "ATP_Freight_DB_Backup" /SC DAILY /ST 02:00 /TR "\"C:\Project_bd\atp-freight-db\.venv\Scripts\python.exe\" \"C:\Project_bd\atp-freight-db\database\backup\backup_db.py\""
```

### Linux (cron — ежедневно в 02:00)

```cron
0 2 * * * /path/to/atp-freight-db/.venv/bin/python /path/to/atp-freight-db/database/backup/backup_db.py >> /var/log/atp_backup.log 2>&1
```

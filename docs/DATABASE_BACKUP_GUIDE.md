# Database Backup & Recovery Guide

## 1. Docker MySQL 8.0 Backup (`mysqldump`)

Create a timestamped SQL dump from the running MySQL container:
```powershell
docker exec smart_classroom_mysql mysqldump -u root -p"$env:MYSQL_ROOT_PASSWORD" smart_classroom > backup_smart_classroom.sql
```

## 2. Restore from Backup

Restore a SQL dump into the MySQL container:
```powershell
Get-Content backup_smart_classroom.sql | docker exec -i smart_classroom_mysql mysql -u root -p"$env:MYSQL_ROOT_PASSWORD" smart_classroom
```

## 3. Docker Volume Snapshot

The MySQL data directory is persisted on the named Docker volume `mysql_data`.
To inspect or back up the raw volume:
```powershell
docker volume inspect cm_mysql_data
```
Ensure the `mysql` container is stopped (`docker compose stop mysql`) before taking filesystem-level volume copies.

$TS = Get-Date -Format "yyyyMMdd_HHmmss"
$BASE = "C:\Users\Lucas\Desktop\Proyecto Ingenieria de Datos"

Write-Output "=== BACKUP SINIESTROS VIALES ==="
Write-Output "Timestamp: $TS"
Write-Output ""

# Paso 1 - Carpetas
New-Item -ItemType Directory -Force "$BASE\backups\$TS\postgres" | Out-Null
New-Item -ItemType Directory -Force "$BASE\backups\$TS\mongo" | Out-Null
Write-Output "[1/6] Carpetas creadas: backups\$TS"

# Paso 2 - pg_dump
docker exec siniestros_postgres pg_dump -U siniestros_user -d siniestros_db -Fc -f /tmp/pg_backup.dump
Write-Output "[2/6] pg_dump exit code: $LASTEXITCODE"

# Paso 3 - Copiar PG al host
docker cp siniestros_postgres:/tmp/pg_backup.dump "$BASE\backups\$TS\postgres\siniestros_db_$TS.dump"
Write-Output "[3/6] Copia PG exit code: $LASTEXITCODE"

# Paso 4 - mongodump
docker exec siniestros_mongodb mongodump -u mongo_admin -p mongo_pass_2026 --authenticationDatabase admin --db siniestros_nosql --archive=/tmp/mongo_backup.archive
Write-Output "[4/6] mongodump exit code: $LASTEXITCODE"

# Paso 5 - Copiar Mongo al host
docker cp siniestros_mongodb:/tmp/mongo_backup.archive "$BASE\backups\$TS\mongo\siniestros_nosql_$TS.archive"
Write-Output "[5/6] Copia Mongo exit code: $LASTEXITCODE"

# Paso 6 - Verificar tamaños
Write-Output ""
Write-Output "[6/6] Archivos generados:"
Get-ChildItem "$BASE\backups\$TS" -Recurse -File | Select-Object Name, @{N="MB";E={[math]::Round($_.Length/1MB,2)}}, LastWriteTime | Format-Table -AutoSize

Write-Output "=== BACKUP COMPLETADO ==="

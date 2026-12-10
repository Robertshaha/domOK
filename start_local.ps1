$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$bin = Join-Path $env:LOCALAPPDATA "domok-pg\pgsql\bin"
$data = Join-Path $env:LOCALAPPDATA "domok-pg\data"
$log = Join-Path $env:LOCALAPPDATA "domok-pg\postgres.log"
New-Item -ItemType Directory -Force -Path (Split-Path $data) | Out-Null
if (-not (Test-Path (Join-Path $bin "initdb.exe"))) {
    $source = Join-Path $root ".tools\pgsql"
    if (-not (Test-Path (Join-Path $source "bin\initdb.exe"))) {
        Write-Host "Нет переносного PostgreSQL. Сначала нужен каталог .tools\pgsql"
        exit 1
    }
    New-Item -ItemType Directory -Force -Path (Split-Path $bin) | Out-Null
    robocopy $source (Join-Path $env:LOCALAPPDATA "domok-pg\pgsql") /E /NFL /NDL /NJH /NJS /nc /ns /np | Out-Null
}
$env:PATH = "$bin;$env:PATH"
$env:PGPORT = "15432"
$env:PGCLIENTENCODING = "UTF8"
if (-not (Test-Path $data)) {
    & "$bin\initdb.exe" -D $data -U domok_owner -E UTF8 --locale=C --auth=trust
    Add-Content -Path (Join-Path $data "postgresql.conf") -Value "listen_addresses = '*'`nport = 15432`n"
}
& "$bin\pg_ctl.exe" -D $data -l $log status | Out-Null
if ($LASTEXITCODE -ne 0) {
    & "$bin\pg_ctl.exe" -D $data -l $log start
    Start-Sleep -Seconds 2
}
$db = & "$bin\psql.exe" -U domok_owner -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = 'domok'"
if ($db.Trim() -ne "1") {
    & "$bin\psql.exe" -U domok_owner -d postgres -c "CREATE DATABASE domok"
    Get-ChildItem (Join-Path $root "db\*.sql") | Sort-Object Name | ForEach-Object {
        & "$bin\psql.exe" -U domok_owner -d domok -v ON_ERROR_STOP=1 -f $_.FullName
        if ($LASTEXITCODE -ne 0) { throw "Ошибка в $($_.Name)" }
    }
} else {
    & "$bin\psql.exe" -U domok_owner -d domok -v ON_ERROR_STOP=1 -f (Join-Path $root "db\07_staff.sql")
    if ($LASTEXITCODE -ne 0) { throw "Ошибка в 07_staff.sql" }
}
New-Item -ItemType Directory -Force -Path (Join-Path $root "backups") | Out-Null
py -3.13 -m pip install -q -r (Join-Path $root "services\core\requirements.txt")
$env:DATABASE_URL = "postgresql://domok_app:domok_app_pwd@127.0.0.1:15432/domok"
$env:PGPORT = "15432"
$env:PHONE_KEY = "domok-phone-key"
$env:AUTH_SECRET = "domok-course-secret"
$env:STATS_URL = "http://127.0.0.1:8001"
$env:WEB_ROOT = Join-Path $root "web"
$env:PGHOST = "127.0.0.1"
$env:PGUSER = "domok_owner"
$env:PGPASSWORD = ""
$env:PGDATABASE = "domok"
$env:BACKUP_DIR = Join-Path $root "backups"
Start-Process -FilePath "py" -ArgumentList "-3.13","-m","uvicorn","reports:app","--host","127.0.0.1","--port","8001" -WorkingDirectory (Join-Path $root "services\stats") -WindowStyle Minimized
Start-Process -FilePath "py" -ArgumentList "-3.13","-m","uvicorn","api:app","--host","127.0.0.1","--port","8080" -WorkingDirectory (Join-Path $root "services\core") -WindowStyle Minimized
Write-Host "Сайт: http://127.0.0.1:8080"
Write-Host "Пароль сотрудников: Demo2026!"
Start-Process "http://127.0.0.1:8080"

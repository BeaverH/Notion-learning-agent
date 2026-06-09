param(
    [string]$PsqlPath = "psql",
    [string]$Database = "chiron",
    [string]$User = "chiron_app",
    [string]$Password = "chiron_dev_password",
    [string]$AdminUser = "postgres",
    [string]$HostName = "127.0.0.1",
    [int]$Port = 5432
)

$ErrorActionPreference = "Stop"

$previousPgPassword = $env:PGPASSWORD
$securePassword = Read-Host "Password for PostgreSQL admin user '$AdminUser'" -AsSecureString
$passwordPtr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
$env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($passwordPtr)

$createUser = @"
DO `$`$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '$User') THEN
        CREATE ROLE $User LOGIN PASSWORD '$Password';
    ELSE
        ALTER ROLE $User WITH LOGIN PASSWORD '$Password';
    END IF;
END
`$`$;
"@

try {
    & $PsqlPath -h $HostName -p $Port -U $AdminUser -d postgres -c $createUser

    $dbOutput = & $PsqlPath -h $HostName -p $Port -U $AdminUser -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$Database'"
    $dbExists = (($dbOutput | Out-String).Trim())
    if ($dbExists -ne "1") {
        & $PsqlPath -h $HostName -p $Port -U $AdminUser -d postgres -c "CREATE DATABASE $Database OWNER $User;"
    }

    & $PsqlPath -h $HostName -p $Port -U $AdminUser -d $Database -c "GRANT ALL PRIVILEGES ON DATABASE $Database TO $User;"

    Write-Host "PostgreSQL is ready."
    Write-Host "CHIRON_DATABASE_URL=postgresql://${User}:${Password}@${HostName}:${Port}/${Database}"
}
finally {
    if ($null -eq $previousPgPassword) {
        Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    }
    else {
        $env:PGPASSWORD = $previousPgPassword
    }
    if ($passwordPtr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($passwordPtr)
    }
}

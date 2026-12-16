param(
    [ValidateSet('Startup', 'API', 'MCP', 'Tunnel', 'Portal')]
    [string]$Role = 'Startup'
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$Host.UI.RawUI.WindowTitle = "COD-Guard | $Role"
$python = '.\.venv\Scripts\python.exe'
$api = 'http://127.0.0.1:8000'
$mcp = 'http://127.0.0.1:8014'
$portal = 'http://localhost:5173'
$ngrokConfig = 'host-data/presentation-ngrok.yml'

function Show-Status($Level, $Message) {
    $color = @{ OK = 'Green'; ERROR = 'Red'; WARN = 'Yellow'; INFO = 'Cyan' }[$Level]
    Write-Host "[$Role][$Level] $Message" -ForegroundColor $color
}

function Wait-Until($Description, [scriptblock]$Check, [int]$Seconds, $Failure) {
    Show-Status INFO "Waiting for $Description (up to $Seconds seconds)."
    $deadline = [DateTime]::UtcNow.AddSeconds($Seconds)
    do {
        if (& $Check) {
            Show-Status OK "$Description is responding."
            return
        }
        Start-Sleep -Seconds 2
    } while ([DateTime]::UtcNow -lt $deadline)
    throw $Failure
}

function Get-HttpResponse($Url) {
    try {
        Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 3 -Headers @{
            'ngrok-skip-browser-warning' = 'true'
        }
    } catch {
        if ($_.Exception.Response) { $_.Exception.Response }
    }
}

function Test-HealthyApi {
    $response = Get-HttpResponse "$api/openapi.json"
    $response.StatusCode -eq 200 -and $response.Content -like '*COD-Guard*' -and
        (Get-HttpResponse "$api/health").StatusCode -eq 200
}

function Test-Gateway($BaseUrl) {
    $health = Get-HttpResponse "$BaseUrl/health"
    $health.StatusCode -eq 200 -and $health.Content -match '"status"\s*:\s*"ok"' -and
        (Get-HttpResponse "$BaseUrl/mcp").StatusCode -eq 401
}

function Test-Port([int]$Port) {
    $socket = New-Object System.Net.Sockets.TcpClient
    try {
        $connection = $socket.ConnectAsync('127.0.0.1', $Port)
        $connection.Wait(500) -and $socket.Connected
    } catch {
        $false
    } finally {
        $socket.Dispose()
    }
}

function Start-ServiceConsole($Name) {
    Show-Status INFO "Opening the $Name terminal."
    $console = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    Start-Process -FilePath $console -WindowStyle Normal -ArgumentList @(
        '-NoLogo', '-NoProfile', '-NoExit', '-ExecutionPolicy', 'Bypass',
        '-File', ('"{0}"' -f $PSCommandPath), '-Role', $Name
    )
}

function Start-CheckedProcess($Executable, [string[]]$Arguments, $Label, [scriptblock]$Probe, [int]$Seconds = 35) {
    Show-Status INFO "Launching $Label. Service output follows in this window."
    $process = Start-Process -FilePath $Executable -ArgumentList $Arguments -NoNewWindow -PassThru
    Wait-Until $Label {
        if ($process.HasExited) {
            throw "$Label exited with code $($process.ExitCode). Check the service output above for the cause."
        }
        & $Probe
    } $Seconds "$Label did not become ready. Check the service output above for the cause."
    Show-Status INFO 'Keep this window open while running the demo.'
    $process.WaitForExit()
    throw "$Label stopped with exit code $($process.ExitCode)."
}

try {
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw 'The project Python environment is missing. Set up .venv with the repo requirements first.'
    }
    if (-not (Test-Path -LiteralPath '.env' -PathType Leaf)) {
        throw 'The private .env file is missing. Restore the configured classroom environment before launching.'
    }
    foreach ($line in Get-Content -LiteralPath '.env') {
        if ($line -match '^\s*(?<name>[A-Z_][A-Z0-9_]*)=(?<value>.*)$') {
            $name = $Matches.name
            $value = $Matches.value.Trim()
            if ($value -match '^"(.*)"$' -or $value -match "^'(.*)'$") { $value = $Matches[1] }
            [Environment]::SetEnvironmentVariable($name, $value, 'Process')
        }
    }
    $env:COD_GUARD_LIVE_BUYER_CONTACT = '0'
    if (-not $env:COD_GUARD_DATABASE_URL) {
        throw 'COD_GUARD_DATABASE_URL is missing from the classroom environment. PostgreSQL is required for the existing demo orders.'
    }
    if ($Role -in @('Startup', 'MCP', 'Tunnel')) {
        $originPath = 'host-data/presentation-ngrok-process.json'
        if (-not (Test-Path -LiteralPath $originPath -PathType Leaf)) {
            throw "Missing $originPath. Restore the local file with the registered HTTPS origin."
        }
        $origin = (Get-Content -LiteralPath $originPath -Raw | ConvertFrom-Json).origin
        if ($origin -notmatch '^https://[A-Za-z0-9.-]+$') {
            throw "The origin in $originPath must be the registered HTTPS hostname, without a path."
        }
    }

    switch ($Role) {
        'Startup' {
            $docker = Get-Command docker.exe -ErrorAction SilentlyContinue
            if (-not $docker) { throw 'docker.exe is missing from PATH. Open or install Docker Desktop.' }
            Show-Status INFO 'Checking Docker Desktop.'
            $dockerProbe = {
                try { & $docker.Source info --format '{{.ServerVersion}}' 2>$null | Out-Null; $LASTEXITCODE -eq 0 }
                catch { $false }
            }
            if (-not (& $dockerProbe)) {
                $desktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
                if (-not (Test-Path -LiteralPath $desktop)) {
                    throw 'The Docker engine is unavailable and Docker Desktop was not found in Program Files.'
                }
                Show-Status INFO 'Starting Docker Desktop.'
                Start-Process -FilePath $desktop -WindowStyle Hidden
                Wait-Until 'the Docker engine' $dockerProbe 90 'Docker did not become ready. Open Docker Desktop and check its engine status.'
            } else {
                Show-Status OK 'Docker engine is running.'
            }
            Show-Status INFO 'Starting the existing cod-guard-postgres and cod-guard-redis containers.'
            & $docker.Source start cod-guard-postgres cod-guard-redis
            if ($LASTEXITCODE -ne 0) {
                throw 'Docker could not start the existing containers. Check the Docker error above for a missing container or port conflict.'
            }
            Wait-Until 'PostgreSQL' {
                try { & $docker.Source exec cod-guard-postgres pg_isready 2>$null | Out-Null; $LASTEXITCODE -eq 0 }
                catch { $false }
            } 35 'PostgreSQL did not become ready. Run docker logs cod-guard-postgres to see why.'
            Wait-Until 'Redis' {
                try { (& $docker.Source exec cod-guard-redis redis-cli ping 2>$null) -eq 'PONG' }
                catch { $false }
            } 20 'Redis did not reply to PING. Run docker logs cod-guard-redis to see why.'
            foreach ($service in 'API', 'MCP', 'Tunnel', 'Portal') { Start-ServiceConsole $service }
            Wait-Until "the public classroom gateway at $origin" { Test-Gateway $origin } 90 'The public gateway did not become ready. Read the API, MCP and Tunnel windows for the failed dependency.'
            Show-Status INFO 'Checking the authenticated MCP connection and order reads.'
            & $python -m scripts.check_presentation_mcp $origin
            if ($LASTEXITCODE -ne 0) {
                throw 'The gateway is reachable, but the signed-in MCP check failed. See the error above and the MCP terminal.'
            }
            Show-Status OK 'Classroom workflow ready. Send START COD, then place the Shopify Dev test order.'
            Show-Status INFO "Portal (optional): $portal"
        }
        'API' {
            if (Test-HealthyApi) { Show-Status OK "COD-Guard API is already running at $api."; break }
            if (Test-Port 8000) { throw 'Port 8000 is occupied, but the COD-Guard API health checks failed. Check the existing process or its logs.' }
            Start-CheckedProcess $python @('-m', 'uvicorn', 'backend.app.main:app', '--host', '127.0.0.1',
                '--port', '8000', '--no-access-log') "COD-Guard API at $api" { Test-HealthyApi }
        }
        'MCP' {
            Wait-Until 'the COD-Guard API' { Test-HealthyApi } 35 'The API did not come up. See the API terminal.'
            if (Test-Gateway $mcp) { Show-Status OK "Muse MCP gateway is already running at $mcp."; break }
            if (Test-Port 8014) { throw 'Port 8014 is occupied, but the Muse MCP gateway did not pass its health and access checks.' }
            Start-CheckedProcess $python @('-m', 'scripts.presentation_mcp', '--public-origin', $origin,
                '--port', '8014', '--api-port', '8000') "Muse MCP gateway at $mcp" { Test-Gateway $mcp }
        }
        'Tunnel' {
            Wait-Until 'the local Muse MCP gateway' { Test-Gateway $mcp } 55 'The gateway did not come up. See the MCP terminal.'
            if (Test-Gateway $origin) { Show-Status OK "The registered ngrok tunnel is already working at $origin."; break }
            if (-not (Test-Path -LiteralPath $ngrokConfig -PathType Leaf)) { throw "Missing $ngrokConfig. Restore the local ngrok configuration." }
            $ngrok = Get-Command ngrok.exe -ErrorAction SilentlyContinue
            if (-not $ngrok) { throw 'ngrok.exe is missing from PATH. Open or install the configured ngrok agent.' }
            Start-CheckedProcess $ngrok.Source @('http', $mcp, '--url', $origin, '--inspect=false',
                '--config', $ngrokConfig, '--log', 'stdout') "ngrok at $origin" { Test-Gateway $origin } 45
        }
        'Portal' {
            Wait-Until 'the COD-Guard API' { Test-HealthyApi } 35 'The API did not come up. See the API terminal.'
            if ($portal -notin ($env:COD_GUARD_PORTAL_ORIGINS -split ',' | ForEach-Object { $_.Trim() })) {
                Show-Status WARN "Add $portal to COD_GUARD_PORTAL_ORIGINS and restart the API if portal sign-in is blocked."
            }
            $smtpPort = 0
            if ($env:COD_GUARD_SMTP_HOST -in @('localhost', '127.0.0.1') -and
                [int]::TryParse($env:COD_GUARD_SMTP_PORT, [ref]$smtpPort)) {
                if (Test-Port $smtpPort) {
                    Show-Status OK "Local mail service is listening on port $smtpPort."
                } else {
                    Show-Status WARN "No local mail service is listening on port $smtpPort. Portal sign-in emails need the configured mail service."
                }
            }
            if ((Get-HttpResponse $portal).Content -like '*COD-Guard*') { Show-Status OK "Portal is already running at $portal."; break }
            if (Test-Port 5173) { throw 'Port 5173 is occupied, but it did not respond as the COD-Guard portal.' }
            if (-not (Test-Path -LiteralPath 'frontend/portal/node_modules/.bin/vite.cmd')) {
                throw 'Portal dependencies are missing. Run npm ci in frontend\portal. The Shopify and Muse workflow can run without the portal.'
            }
            $node = Get-Command node.exe -ErrorAction SilentlyContinue
            if (-not $node) { throw 'Node.js is missing from PATH. The Shopify and Muse workflow can run without the portal.' }
            Set-Location -LiteralPath 'frontend/portal'
            Start-CheckedProcess $node.Source @('node_modules/vite/bin/vite.js', '--host', 'localhost',
                '--port', '5173', '--strictPort') "React portal at $portal" { (Get-HttpResponse $portal).Content -like '*COD-Guard*' }
        }
    }
} catch {
    Show-Status ERROR $_.Exception.Message
    if ($Role -eq 'Startup') { exit 1 }
}

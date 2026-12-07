param(
    [ValidateSet('Start','Status','Stop')][string]$Action = 'Start',
    [string]$Python = "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\python.exe",
    [string]$Java = 'C:\Program Files\Microsoft\jdk-21.0.11.10-hotspot\bin\java.exe',
    [string]$Node = 'C:\Program Files\nodejs\node.exe'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$logs = Join-Path $root 'ModelAI\outputs\dual-pipelines'
$statePath = Join-Path $logs 'services.json'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$services = @()
if (Test-Path -LiteralPath $statePath) {
    $services = @((Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json).services)
}

function Get-OwnedProcess($record) {
    if ($null -eq $record) { return $null }
    $process = Get-Process -Id $record.pid -ErrorAction SilentlyContinue
    if ($process -and $process.StartTime.ToUniversalTime().ToString('o') -eq $record.startedUtc) {
        return $process
    }
    return $null
}
function Save-State {
    $tempPath = "$statePath.tmp"
    @{updatedUtc=[DateTime]::UtcNow.ToString('o');services=@($script:services)} |
        ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $tempPath -Encoding UTF8
    Move-Item -LiteralPath $tempPath -Destination $statePath -Force
}
function Get-Endpoint($url) {
    try { return Invoke-RestMethod -Uri $url -TimeoutSec 20 }
    catch { return $null }
}

if ($Action -eq 'Stop') {
    foreach ($record in $services) {
        $process = Get-OwnedProcess $record
        if ($process) {
            Stop-Process -Id $process.Id
            Write-Host "Stopped $($record.name) (PID $($process.Id))"
        }
    }
    $services = @()
    Save-State
    exit 0
}
if ($Action -eq 'Status') {
    foreach ($record in $services) {
        $process = Get-OwnedProcess $record
        $status = if ($process) { 'running' } else { 'stopped' }
        Write-Host "$($record.name): $status (PID $($record.pid), port $($record.port))"
    }
    foreach ($port in @(8000,8001)) {
        $health = Get-Endpoint "http://127.0.0.1:$port/health"
        if ($health) { Write-Host "AI ${port}: $($health | ConvertTo-Json -Depth 5 -Compress)" }
        else { Write-Host "AI ${port}: not ready; see $logs" }
    }
    $info = Get-Endpoint 'http://127.0.0.1:8080/api/v1/system/info'
    if ($info) { Write-Host "BE: pipelineApiVersion=$($info.pipelineApiVersion)" }
    else { Write-Host 'BE: not ready' }
    Write-Host 'FE: http://127.0.0.1:5173/User/index.html'
    exit 0
}

foreach ($executable in @($Python,$Java,$Node)) {
    if (!(Test-Path -LiteralPath $executable -PathType Leaf)) { throw "Executable not found: $executable" }
}
foreach ($weight in @('best_new.pt','best_resnet50_yolo.pth','yolo11s-regions.pt','resnet50-regions.pth')) {
    $weightPath = Join-Path $root "ModelAI\trashsmart\models\$weight"
    if (!(Test-Path -LiteralPath $weightPath -PathType Leaf)) { throw "Model not installed: $weightPath" }
}
$jar = Join-Path $root 'BE\hauiTrash\target\hauiTrash-0.0.1-SNAPSHOT.jar'
$backend = Join-Path $root 'BE\hauiTrash'
$jarItem = Get-Item -LiteralPath $jar -ErrorAction SilentlyContinue
$changedSources = @(Get-ChildItem (Join-Path $backend 'src\main') -File -Recurse |
    Where-Object { !$jarItem -or $_.LastWriteTimeUtc -gt $jarItem.LastWriteTimeUtc })
if (!$jarItem -or $changedSources.Count -gt 0 -or (Get-Item (Join-Path $backend 'pom.xml')).LastWriteTimeUtc -gt $jarItem.LastWriteTimeUtc) {
    if (Get-OwnedProcess ($services | Where-Object name -eq 'backend' | Select-Object -First 1)) {
        throw 'Backend source changed. Run this script with -Action Stop before rebuilding.'
    }
    Write-Host 'Building backend...'
    Push-Location $backend
    try {
        & '.\mvnw.cmd' '-q' '-DskipTests' 'package' *> (Join-Path $logs 'backend-build.log')
        if ($LASTEXITCODE -ne 0) { throw "Backend build failed. See $logs\backend-build.log" }
    } finally { Pop-Location }
}

$definitions = @(
    @{name='legacy';port=8000;exe=$Python;cwd=(Join-Path $root 'ModelAI');args=@('-u','scripts/run_ai_profile.py','--profile','legacy','--port','8000')},
    @{name='regions';port=8001;exe=$Python;cwd=(Join-Path $root 'ModelAI');args=@('-u','scripts/run_ai_profile.py','--profile','regions','--port','8001')},
    @{name='backend';port=8080;exe=$Java;cwd=$backend;args=@('-Xmx768m','-jar',('"'+$jar+'"'),'--server.port=8080','--ai.yolo.base-url=http://127.0.0.1:8000','--ai.regions.base-url=http://127.0.0.1:8001','--app.admin.bootstrap-enabled=false')},
    @{name='frontend';port=5173;exe=$Node;cwd=(Join-Path $root 'FE');args=@('serve.mjs')}
)
# Check all ports before starting any additional process. Never stop an unrelated service.
foreach ($definition in $definitions) {
    $existing = $services | Where-Object name -eq $definition.name | Select-Object -First 1
    $owned = Get-OwnedProcess $existing
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $definition.port -ErrorAction SilentlyContinue)
    if ($listeners.Count -gt 0 -and (!$owned -or @($listeners | Where-Object OwningProcess -ne $owned.Id).Count -gt 0)) {
        throw "Port $($definition.port) is occupied by another process. No service was stopped."
    }
}
foreach ($definition in $definitions) {
    $existing = $services | Where-Object name -eq $definition.name | Select-Object -First 1
    if (Get-OwnedProcess $existing) { Write-Host "Already running: $($definition.name)"; continue }
    $stdout = Join-Path $logs "$($definition.name).stdout.log"
    $stderr = Join-Path $logs "$($definition.name).stderr.log"
    $oldPort = $env:PORT
    try {
        if ($definition.name -eq 'frontend') { $env:PORT = '5173' }
        $process = Start-Process -FilePath $definition.exe -ArgumentList $definition.args `
            -WorkingDirectory $definition.cwd -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput $stdout -RedirectStandardError $stderr
    } finally { $env:PORT = $oldPort }
    $services = @($services | Where-Object name -ne $definition.name)
    $services += [pscustomobject]@{name=$definition.name;pid=$process.Id;port=$definition.port;
        startedUtc=$process.StartTime.ToUniversalTime().ToString('o');stdout=$stdout;stderr=$stderr}
    Save-State
    Write-Host "Started $($definition.name) (PID $($process.Id), port $($definition.port))"
}
Write-Host 'Services are starting. Check readiness with: .\scripts\Dual-Pipelines.cmd -Action Status'
Write-Host 'Open: http://127.0.0.1:5173/User/index.html'

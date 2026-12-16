$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$logDirectory = Join-Path $PSScriptRoot 'logs'
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
Start-Transcript -Path (Join-Path $logDirectory 'startup.log') -Force | Out-Null
Write-Host 'MicroArch Studio - starting local server...'
$candidates = @(
    (Join-Path $PSScriptRoot '.venv\Scripts\python.exe'),
    (Join-Path $env:LOCALAPPDATA 'Python\pythoncore-3.15-64\python.exe'),
    'python'
)
foreach ($candidate in $candidates) {
    try {
        & $candidate -c 'import sys; assert sys.version_info >= (3, 10)' 2>$null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "Python: $candidate"
            & $candidate -m backend.app.server --open-browser
            $serverExitCode = $LASTEXITCODE
            if ($serverExitCode -ne 0) {
                Write-Host "Server stopped with error code $serverExitCode. See logs\startup.log."
            }
            Stop-Transcript | Out-Null
            exit $serverExitCode
        }
    } catch {
        Write-Host "Could not start with ${candidate}: $($_.Exception.Message)"
    }
}
Write-Error 'Python 3.10+ is required. Install Python, then run this script again.'

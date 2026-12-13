# ATSV v1.42 Breakaway Hardened Real-GUI Launcher (Pure ASCII)
param(
    [int]$Cycles = 0,
    [double]$MaxMinutes = 480,
    [string]$StopAt = ""
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Py = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $Py)) { $Py = 'python.exe' }
$Script = Join-Path $Root 'chaos\real_gui_6user_4software_runner_v142.py'
$OutDir = Join-Path $Root 'output'
$ArgLine = '"' + $Script + '" --repo-root "' + $Root + '" --output-dir "' + $OutDir + '" --gui-driver real --cycles ' + $Cycles + ' --max-minutes ' + $MaxMinutes + ' --check-coursework'
if ($StopAt -ne '') { $ArgLine = $ArgLine + ' --stop-at ' + $StopAt }
$FullCmd = '"' + $Py + '" ' + $ArgLine
$Launched = $false
try {
    $res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $FullCmd; CurrentDirectory = $Root }
    if ($res.ReturnValue -eq 0) {
        Write-Host ('[ATSV v1.42] WMI Breakaway PID=' + $res.ProcessId)
        $Launched = $true
    }
} catch {
    Write-Host ('[ATSV v1.42] WMI breakaway unavailable: ' + $_.Exception.Message)
}
if (-not $Launched) {
    $p = Start-Process -FilePath $Py -ArgumentList $ArgLine -WorkingDirectory $Root -WindowStyle Normal -PassThru
    Write-Host ('[ATSV v1.42] Start-Process PID=' + $p.Id)
}

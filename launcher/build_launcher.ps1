$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir
$PythonExe = "D:\drifting-video\Video-Depth-Anything\.venv\Scripts\python.exe"
$CscExe = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"

if (-not (Test-Path $PythonExe)) {
    throw "No se encontró Python en: $PythonExe"
}
if (-not (Test-Path $CscExe)) {
    throw "No se encontró csc.exe en: $CscExe"
}

Push-Location $RepoRoot
try {
    & $PythonExe "launcher\make_icon.py"
    if ($LASTEXITCODE -ne 0) {
        throw "make_icon.py falló con código $LASTEXITCODE"
    }

    & $CscExe /nologo /target:winexe /optimize+ /win32icon:launcher\app.ico /out:VisualDrifting.exe launcher\VisualDriftingLauncher.cs
    if ($LASTEXITCODE -ne 0) {
        throw "csc.exe falló con código $LASTEXITCODE"
    }

    Write-Host "Compilado correctamente: $RepoRoot\VisualDrifting.exe"
}
finally {
    Pop-Location
}

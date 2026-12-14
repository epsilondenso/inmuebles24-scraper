# Compila launcher/lanzador.py en Inmuebles24Cruce.exe (en la raíz del proyecto).
# Uso, desde la raíz del proyecto:  powershell -ExecutionPolicy Bypass -File launcher\build_exe.ps1

$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz

python -m pip install --upgrade pyinstaller
python -m PyInstaller --onefile --console --clean --name Inmuebles24Cruce `
    --distpath $raiz --workpath build\pyinstaller --specpath build\pyinstaller `
    launcher\lanzador.py

Write-Host "`nListo: $raiz\Inmuebles24Cruce.exe"

# Script de ejecución para GestorNomina
$ErrorActionPreference = "Stop"

Write-Host "=== Iniciando Gestor de Nómina ===" -ForegroundColor Cyan

# 1. Verificar Python
$PYTHON_EXE = "python"
try {
    $pythonVersion = python --version 2>&1
    Write-Host "Python detectado: $pythonVersion" -ForegroundColor Green
} catch {
    try {
        $pythonVersion = py --version 2>&1
        $PYTHON_EXE = "py"
        Write-Host "Python Launcher detectado: $pythonVersion" -ForegroundColor Green
    } catch {
        if (Test-Path ".\.venv\Scripts\python.exe") {
            $PYTHON_EXE = ".\.venv\Scripts\python.exe"
            Write-Host "Usando Python de .venv directamente." -ForegroundColor Green
        } else {
            Write-Error "Python no encontrado. Por favor instala Python."
            exit 1
        }
    }
}

# 2. Configurar Entorno Virtual
$venvPath = ".venv"
if (-not (Test-Path $venvPath)) {
    Write-Host "Creando entorno virtual..." -ForegroundColor Yellow
    & $PYTHON_EXE -m venv $venvPath
}

# Activar venv
$venvActivate = ".\$venvPath\Scripts\Activate.ps1"
if (Test-Path $venvActivate) {
    . $venvActivate
} else {
    Write-Error "No se pudo encontrar el script de activación del entorno virtual."
    exit 1
}

# 3. Instalar Dependencias
if (Test-Path "requirements.txt") {
    Write-Host "Verificando dependencias..." -ForegroundColor Yellow
    pip install -r requirements.txt | Out-Null
}

# 4. Verificar Configuración (Poppler y Tesseract)
if (Test-Path "config.json") {
    $config = Get-Content "config.json" | ConvertFrom-Json
    
    $tesseract = $config.tesseract_cmd
    $poppler = $config.poppler_path

    if (-not (Test-Path $tesseract)) {
        Write-Warning "ALERTA: No se encontró Tesseract en: $tesseract"
        Write-Warning "Por favor edita config.json con la ruta correcta."
    }
    
    if (-not (Test-Path $poppler)) {
        Write-Warning "ALERTA: No se encontró Poppler en: $poppler"
        Write-Warning "Por favor edita config.json con la ruta correcta."
    }
}

# 5. Ejecutar Aplicación
Write-Host "Lanzando aplicación..." -ForegroundColor Green
& $PYTHON_EXE main.py

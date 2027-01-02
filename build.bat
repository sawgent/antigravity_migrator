@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul

set "APP_VERSION=2.4.1"
set "OUT_NAME=antigravity-migrator-v%APP_VERSION%"
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "EMBED_SECRETS=0"

if /I "%~1"=="--embed-secrets" set "EMBED_SECRETS=1"

echo ========================================================
echo   Antigravity Migrator v%APP_VERSION% - EXE Derleme Araci
echo ========================================================
echo.

where py >nul 2>nul
if %errorlevel% equ 0 (
    set "PY_CMD=py"
) else (
    where python >nul 2>nul
    if %errorlevel% equ 0 (
        set "PY_CMD=python"
    ) else (
        echo [HATA] Python bulunamadi! Lutfen Python'u yukleyip PATH'e ekleyin.
        if /I not "%CI%"=="true" pause
        exit /b 1
    )
)

echo [1/3] PyInstaller kontrol ediliyor...
%PY_CMD% -m pip show pyinstaller >nul 2>nul
if %errorlevel% neq 0 (
    echo PyInstaller yukleniyor...
    %PY_CMD% -m pip install -r "%ROOT%\requirements.txt"
)

if not exist "%ROOT%\release" mkdir "%ROOT%\release"
del /Q "%ROOT%\release\antigravity-migrator-v*.exe" >nul 2>nul

set "EXTRA_ARGS="
if exist "%ROOT%\assets\app_icon.ico" (
    set "EXTRA_ARGS=!EXTRA_ARGS! --icon "%ROOT%\assets\app_icon.ico" --add-data "%ROOT%\assets\app_icon.ico;assets""
)

if "%EMBED_SECRETS%"=="1" (
    if exist "%ROOT%\client_secrets.json" (
        echo [UYARI] --embed-secrets aktif: client_secrets.json EXE icine gomulecek!
        echo         Bu EXE'yi herkese acik GitHub Release'te PAYLASMAYIN.
        set "EXTRA_ARGS=!EXTRA_ARGS! --add-data "%ROOT%\client_secrets.json;.""
    ) else (
        echo [HATA] --embed-secrets verildi ancak client_secrets.json bulunamadi!
        if /I not "%CI%"=="true" pause
        exit /b 1
    )
) else (
    echo [BILGI] Temiz genel derleme: client_secrets.json gomulmeyecek.
    echo         (Kisisel kullanim icin --embed-secrets veya EXE yanina dosya birakabilirsiniz.)
)

echo [2/3] Tek dosyalik EXE derleniyor (release\%OUT_NAME%.exe)...
%PY_CMD% -m PyInstaller --onefile --noconsole --noconfirm --name "%OUT_NAME%" --distpath "%ROOT%\release" --workpath "%ROOT%\build" --specpath "%ROOT%\build" --version-file "%ROOT%\version_info.txt" !EXTRA_ARGS! "%ROOT%\migrator.py"

if %errorlevel% equ 0 (
    echo.
    echo [3/3] Tamamlandi!
    echo ========================================================
    echo [BASARILI] release\%OUT_NAME%.exe basariyla olusturuldu!
    echo ========================================================
) else (
    echo.
    echo [HATA] Derleme sirasinda hata olustu.
    if /I not "%CI%"=="true" pause
    exit /b 1
)

if /I not "%CI%"=="true" pause

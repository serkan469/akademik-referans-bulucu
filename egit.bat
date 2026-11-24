@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Yapay zeka modelleri egitiliyor...
if not exist ".venv\Scripts\python.exe" (
  echo Once baslat.bat dosyasini bir kez calistirin, gerekli kurulumu o yapar.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" egit.py %*
echo.
echo Bitti. Uygulama aciksa kapatip baslat.bat ile yeniden acin.
pause

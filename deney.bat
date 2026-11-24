@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Once baslat.bat dosyasini bir kez calistirin, gerekli kurulumu o yapar.
  pause
  exit /b 1
)
echo Ag deneyleri OpenAlex'e yaklasik 350 istek gonderir ve birkac dakika surer.
echo Olcum yaptiginiz agin adini yazin (ornek: ev-wifi, okul, hotspot).
set /p ETIKET=Ag adi: 
if "%ETIKET%"=="" set ETIKET=ag
".venv\Scripts\python.exe" deney.py --etiket %ETIKET%
echo.
echo Bitti. Sonuclari uygulamadaki "Ag analizi" sekmesinde gorebilirsiniz.
pause

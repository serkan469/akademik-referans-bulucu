@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
echo Akademik Referans Bulucu hazirlaniyor...

if exist ".venv\Scripts\python.exe" goto :paketler

call :python_bul
if defined PY goto :venv_kur

echo.
echo Bu bilgisayarda Python bulunamadi.
where winget >nul 2>nul
if errorlevel 1 goto :elle_kur
set /p CEVAP=Python otomatik kurulsun mu? (E/H): 
if /i not "%CEVAP%"=="E" goto :elle_kur
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
call :python_bul
if defined PY goto :venv_kur
echo.
echo Python kuruldu. Lutfen bu pencereyi kapatip baslat.bat dosyasini TEKRAR calistirin.
pause
exit /b 0

:elle_kur
echo.
echo https://www.python.org/downloads/ adresinden Python 3 indirip kurun.
echo Kurulumun ilk ekraninda "Add python.exe to PATH" kutusunu MUTLAKA isaretleyin.
echo Kurulum bitince baslat.bat dosyasini tekrar calistirin.
start "" https://www.python.org/downloads/
pause
exit /b 1

:venv_kur
echo Ilk calistirma: sanal ortam kuruluyor, bu biraz surebilir...
%PY% -m venv .venv
if errorlevel 1 (
  echo HATA: Sanal ortam olusturulamadi.
  pause
  exit /b 1
)

:paketler
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
  echo HATA: Gerekli paketler kurulamadi. Internet baglantinizi kontrol edin.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" app.py
pause
exit /b 0

rem ---- Gercekten calisan bir Python arar (Microsoft Store kisayolunu saymaz) ----
:python_bul
set "PY="
py -3 -c "import sys" >nul 2>nul && (set "PY=py -3" & exit /b 0)
python -c "import sys" >nul 2>nul && (set "PY=python" & exit /b 0)
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%D\python.exe" set "PY="%%D\python.exe""
exit /b 0

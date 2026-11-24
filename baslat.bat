@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Akademik Referans Bulucu hazirlaniyor...
where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)
if not exist ".venv\Scripts\python.exe" (
  echo Ilk calistirma: sanal ortam kuruluyor, bu biraz surebilir...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo.
    echo HATA: Python bulunamadi. https://www.python.org/downloads/ adresinden
    echo Python 3 kurun ve kurulumda "Add Python to PATH" kutusunu isaretleyin.
    pause
    exit /b 1
  )
)
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
  echo HATA: Gerekli paketler kurulamadi. Internet baglantinizi kontrol edin.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" app.py
pause

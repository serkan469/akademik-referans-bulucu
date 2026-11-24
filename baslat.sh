#!/usr/bin/env bash
# Akademik Referans Bulucu - macOS / Linux başlatıcı
set -e
cd "$(dirname "$0")"
if [ ! -x ".venv/bin/python" ]; then
  echo "İlk çalıştırma: sanal ortam kuruluyor..."
  python3 -m venv .venv || { echo "HATA: python3 bulunamadı. Python 3 kurun."; exit 1; }
fi
.venv/bin/python -m pip install -q -r requirements.txt
exec .venv/bin/python app.py

"""
AĞ PERFORMANSI DENEYLERİ
========================
OpenAlex REST API'ye kontrollü HTTPS istekleri göndererek ağ performansını ölçer,
sonuçları CSV/JSON olarak kaydeder ve bir yapay zekâ modeli (çoklu doğrusal regresyon)
ile yanıt süresini tahmin edip ANORMAL derecede yavaş istekleri tespit eder.

Çalıştırma (kendi bilgisayarınızda, vekil sunucu olmadan):
    python deney.py --etiket ev-wifi           # varsayılan: her koşul 20 tekrar
    python deney.py --etiket mobil-hotspot --tekrar 30
Farklı ağlarda (ev Wi-Fi, okul ağı, telefon hotspot'u) çalıştırıp karşılaştırabilirsiniz.

Deneyler:
  D1 Bağlantı kurulumu : her istekte YENİ bağlantı  vs  AÇIK (keep-alive) bağlantı
  D2 Sıkıştırma        : gzip  vs  sıkıştırmasız (identity)
  D3 Yanıt boyutu      : sayfa başına 1, 10, 50, 100, 200 kayıt
  D4 Alan seçimi       : tüm alanlar  vs  sadece gerekli alanlar (select)
  D5 Paralellik        : 24 isteği 1, 2, 4, 8 iş parçacığıyla göndermek
  YZ                   : yanıt süresi tahmin modeli + anomali (aykırı gecikme) tespiti

Çıktılar (veri/ klasörü):
  olcumler_<etiket>_<tarih>.csv : her isteğin ham ölçümü (rapordaki veri seti)
  ozet_<etiket>_<tarih>.json    : özet istatistikler ve model sonuçları (uygulama bunu gösterir)
  ozet_<etiket>_<tarih>.csv     : özet tablo (Excel'de açılır)
"""
import argparse
import csv
import json
import math
import os
import platform
import random
import statistics
import sys
import threading
import time
from datetime import datetime

from ag_olcum import olc

KLASOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "veri")
MODEL_YOLU = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model", "ag_modeli.json")
TOHUM = 42
ALANLAR = ["deney", "kosul", "tekrar", "dns_ms", "tcp_ms", "tunel_ms", "tls_ms", "ttfb_ms", "indirme_ms",
           "toplam_ms", "aktarilan_bayt", "acilmis_bayt", "durum", "yeni_baglanti", "icerik_kodlama",
           "http_surumu", "tls_surumu", "ip_surumu", "uzak_ip", "vekil", "zaman"]


def temel_parametreler(sayfa: int, per_page: int = 25, select: str = "id,title,publication_year,doi") -> dict:
    p = {"filter": "publication_year:2024,has_doi:true", "per_page": per_page, "page": sayfa}
    if select:
        p["select"] = select
    return p


class Deney:
    def __init__(self, tekrar: int):
        self.tekrar = tekrar
        self.satirlar = []

    def kaydet(self, deney: str, kosul: str, tekrar: int, olcum: dict):
        satir = {k: olcum.get(k) for k in ALANLAR}
        satir.update({"deney": deney, "kosul": kosul, "tekrar": tekrar, "zaman": datetime.now().isoformat(timespec="seconds")})
        for k in ("dns_ms", "tcp_ms", "tunel_ms", "tls_ms", "ttfb_ms", "indirme_ms", "toplam_ms"):
            satir[k] = round(satir[k], 2)
        self.satirlar.append(satir)

    # D1 ---------------------------------------------------------------
    def baglanti(self):
        print("D1 Bağlantı kurulumu: yeni bağlantı vs açık bağlantı")
        for i in range(self.tekrar):
            o, _, b = olc("/works", temel_parametreler(i + 1, 5))
            b.close()
            self.kaydet("D1 Bağlantı", "Yeni bağlantı", i + 1, o)
        b = None
        o, _, b = olc("/works", temel_parametreler(1, 5))  # ısınma: bağlantıyı aç
        for i in range(self.tekrar):
            o, _, b = olc("/works", temel_parametreler(i + 1, 5), baglanti=b)
            self.kaydet("D1 Bağlantı", "Açık bağlantı (keep-alive)", i + 1, o)
        b.close()

    # D2 ---------------------------------------------------------------
    def sikistirma(self):
        print("D2 Sıkıştırma: gzip vs sıkıştırmasız")
        b = None
        for i in range(self.tekrar):
            for kosul, gz in (("gzip", True), ("Sıkıştırmasız", False)):
                o, _, b = olc("/works", temel_parametreler(i + 1, 100), baglanti=b, sikistirma=gz)
                self.kaydet("D2 Sıkıştırma", kosul, i + 1, o)
        b.close()

    # D3 ---------------------------------------------------------------
    def boyut(self):
        print("D3 Yanıt boyutu: sayfa başına 1, 10, 50, 100, 200 kayıt")
        b = None
        for i in range(self.tekrar):
            for n in (1, 10, 50, 100, 200):
                o, _, b = olc("/works", temel_parametreler(i + 1, n), baglanti=b)
                self.kaydet("D3 Yanıt boyutu", f"{n} kayıt", i + 1, o)
        b.close()

    # D4 ---------------------------------------------------------------
    def alan_secimi(self):
        print("D4 Alan seçimi: tüm alanlar vs select")
        b = None
        for i in range(self.tekrar):
            for kosul, sec in (("Tüm alanlar", ""), ("Sadece gerekli alanlar", "id,title,publication_year,doi")):
                o, _, b = olc("/works", temel_parametreler(i + 1, 50, sec), baglanti=b)
                self.kaydet("D4 Alan seçimi", kosul, i + 1, o)
        b.close()

    # D5 ---------------------------------------------------------------
    def paralellik(self, istek: int = 24, tur: int = 3) -> list:
        print("D5 Paralellik: 24 istek, 1/2/4/8 iş parçacığı")
        sonuclar = []
        for t in range(tur):
            for is_parcacigi in (1, 2, 4, 8):
                kuyruk = list(range(1, istek + 1))
                kilit = threading.Lock()
                hatalar = {"429": 0, "diger": 0}
                olcumler = []

                def calis():
                    b = None
                    while True:
                        with kilit:
                            if not kuyruk:
                                break
                            sayfa = kuyruk.pop(0)
                        try:
                            o, _, b = olc("/works", temel_parametreler(sayfa + t * istek, 25), baglanti=b)
                            with kilit:
                                olcumler.append(o)
                                if o["durum"] == 429:
                                    hatalar["429"] += 1
                        except Exception:
                            with kilit:
                                hatalar["diger"] += 1
                            b = None
                    if b:
                        b.close()

                t0 = time.perf_counter()
                isler = [threading.Thread(target=calis) for _ in range(is_parcacigi)]
                for i in isler:
                    i.start()
                for i in isler:
                    i.join()
                sure = (time.perf_counter() - t0) * 1000
                for o in olcumler:
                    self.kaydet("D5 Paralellik", f"{is_parcacigi} iş parçacığı", t + 1, o)
                sonuclar.append({"is_parcacigi": is_parcacigi, "tur": t + 1, "istek": istek,
                                 "toplam_sure_ms": round(sure, 1), "hata_429": hatalar["429"], "diger_hata": hatalar["diger"]})
                print(f"   {is_parcacigi} iş parçacığı: {sure:.0f} ms, 429 hatası: {hatalar['429']}")
                time.sleep(1)
        return sonuclar


# --------------------------------------------------------------------------- #
#  İstatistik                                                                 #
# --------------------------------------------------------------------------- #
def yuzdelik(liste: list, p: float) -> float:
    s = sorted(liste)
    k = (len(s) - 1) * p
    a, b = math.floor(k), math.ceil(k)
    return s[a] + (s[b] - s[a]) * (k - a)


def ozetle(satirlar: list) -> list:
    gruplar = {}
    for s in satirlar:
        gruplar.setdefault((s["deney"], s["kosul"]), []).append(s)
    ozet = []
    for (deney, kosul), g in gruplar.items():
        sure = [x["toplam_ms"] for x in g]
        bayt = [x["aktarilan_bayt"] for x in g]
        ozet.append({
            "deney": deney, "kosul": kosul, "n": len(g),
            "ortalama_ms": round(statistics.mean(sure), 1),
            "medyan_ms": round(statistics.median(sure), 1),
            "p95_ms": round(yuzdelik(sure, 0.95), 1),
            "std_ms": round(statistics.stdev(sure), 1) if len(sure) > 1 else 0.0,
            "ort_ttfb_ms": round(statistics.mean(x["ttfb_ms"] for x in g), 1),
            "ort_baglanti_kurulum_ms": round(statistics.mean(x["dns_ms"] + x["tcp_ms"] + x["tunel_ms"] + x["tls_ms"] for x in g), 1),
            "ort_aktarilan_kb": round(statistics.mean(bayt) / 1024, 2),
            "ort_acilmis_kb": round(statistics.mean(x["acilmis_bayt"] for x in g) / 1024, 2),
            "verim_kb_s": round(sum(bayt) / 1024 / (sum(sure) / 1000), 1) if sum(sure) else 0,
        })
    return ozet


# --------------------------------------------------------------------------- #
#  YAPAY ZEKÂ: yanıt süresi tahmini + anomali tespiti                         #
# --------------------------------------------------------------------------- #
def ozellikler(s: dict) -> list:
    """Model girdileri: sabit terim, aktarılan KB, yeni bağlantı mı (0/1), açılmış KB."""
    return [1.0, s["aktarilan_bayt"] / 1024, 1.0 if s["yeni_baglanti"] else 0.0, s["acilmis_bayt"] / 1024]


def en_kucuk_kareler(X: list, y: list, ridge: float = 1e-6) -> list:
    """Normal denklemler (XᵀX)β = Xᵀy, Gauss eliminasyonu ile çözülür."""
    n = len(X[0])
    A = [[sum(r[i] * r[j] for r in X) + (ridge if i == j else 0) for j in range(n)] for i in range(n)]
    b = [sum(r[i] * t for r, t in zip(X, y)) for i in range(n)]
    for k in range(n):
        p = max(range(k, n), key=lambda i: abs(A[i][k]))
        A[k], A[p], b[k], b[p] = A[p], A[k], b[p], b[k]
        for i in range(k + 1, n):
            f = A[i][k] / A[k][k]
            for j in range(k, n):
                A[i][j] -= f * A[k][j]
            b[i] -= f * b[k]
    beta = [0.0] * n
    for i in reversed(range(n)):
        beta[i] = (b[i] - sum(A[i][j] * beta[j] for j in range(i + 1, n))) / A[i][i]
    return beta


def model_egit(satirlar: list) -> dict:
    veri = [s for s in satirlar if s["durum"] == 200]
    rnd = random.Random(TOHUM)
    karisik = veri[:]
    rnd.shuffle(karisik)
    kes = int(len(karisik) * 0.8)
    egitim, test = karisik[:kes], karisik[kes:]

    beta = en_kucuk_kareler([ozellikler(s) for s in egitim], [s["toplam_ms"] for s in egitim])
    tahmin = lambda s: sum(b * x for b, x in zip(beta, ozellikler(s)))

    y = [s["toplam_ms"] for s in test]
    yh = [tahmin(s) for s in test]
    ort = statistics.mean(s["toplam_ms"] for s in egitim)
    mae = statistics.mean(abs(a - b) for a, b in zip(y, yh))
    mae_taban = statistics.mean(abs(a - ort) for a in y)
    ss_res = sum((a - b) ** 2 for a, b in zip(y, yh))
    ss_tot = sum((a - statistics.mean(y)) ** 2 for a in y) or 1
    r2 = 1 - ss_res / ss_tot

    # Anomali: artık (gerçek - tahmin) değerinin sağlam z-skoru 3,5'ten büyükse
    artiklar = [s["toplam_ms"] - tahmin(s) for s in veri]
    med = statistics.median(artiklar)
    mad = statistics.median(abs(a - med) for a in artiklar) or 1.0
    anormal = []
    for s, a in zip(veri, artiklar):
        z = 0.6745 * (a - med) / mad
        if z > 3.5:
            anormal.append({"deney": s["deney"], "kosul": s["kosul"], "tekrar": s["tekrar"],
                            "gercek_ms": s["toplam_ms"], "beklenen_ms": round(tahmin(s), 1), "z": round(z, 1)})
    anormal.sort(key=lambda x: -x["z"])
    model = {
        "algoritma": "Çoklu doğrusal regresyon (en küçük kareler) + sağlam z-skoru ile anomali tespiti",
        "ozellikler": ["sabit", "aktarilan_kb", "yeni_baglanti", "acilmis_kb"],
        "katsayilar": [round(b, 4) for b in beta],
        "artik_medyan": round(med, 3), "artik_mad": round(mad, 3), "z_esigi": 3.5,
        "egitim_n": len(egitim), "test_n": len(test),
        "r2": round(r2, 4), "mae_ms": round(mae, 1), "taban_mae_ms": round(mae_taban, 1),
        "anomali_sayisi": len(anormal), "anomali_orani": round(len(anormal) / len(veri), 4),
        "anomaliler": anormal[:10],
        "tarih": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    return model


def main():
    ayrac = argparse.ArgumentParser(description="OpenAlex API ağ performansı deneyleri")
    ayrac.add_argument("--etiket", default="ag", help="ölçüm yapılan ağın adı (ör. ev-wifi, okul, hotspot)")
    ayrac.add_argument("--tekrar", type=int, default=20, help="her koşul için tekrar sayısı")
    arg = ayrac.parse_args()
    etiket = "".join(c if c.isalnum() or c in "-_" else "-" for c in arg.etiket)

    os.makedirs(KLASOR, exist_ok=True)
    print(f"Ağ deneyleri başlıyor (etiket: {etiket}, tekrar: {arg.tekrar}). Birkaç dakika sürebilir.\n")
    d = Deney(arg.tekrar)
    baslangic = time.time()
    d.baglanti()
    d.sikistirma()
    d.boyut()
    d.alan_secimi()
    paralel = d.paralellik()
    sure = time.time() - baslangic

    ozet = ozetle(d.satirlar)
    model = model_egit(d.satirlar)
    ornek = d.satirlar[0]
    zaman = datetime.now().strftime("%Y%m%d_%H%M")
    ad = f"{etiket}_{zaman}"

    with open(os.path.join(KLASOR, f"olcumler_{ad}.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=ALANLAR, delimiter=";")
        w.writeheader()
        w.writerows(d.satirlar)
    with open(os.path.join(KLASOR, f"ozet_{ad}.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(ozet[0].keys()), delimiter=";")
        w.writeheader()
        w.writerows(ozet)
    sonuc = {
        "etiket": etiket, "tarih": datetime.now().strftime("%Y-%m-%d %H:%M"), "sure_sn": round(sure),
        "ortam": {"isletim_sistemi": platform.platform(), "python": platform.python_version(),
                  "vekil": bool(ornek.get("vekil")), "uzak_ip": ornek.get("uzak_ip"), "ip_surumu": ornek.get("ip_surumu"),
                  "tls_surumu": ornek.get("tls_surumu"), "http_surumu": ornek.get("http_surumu")},
        "toplam_istek": len(d.satirlar), "tekrar": arg.tekrar,
        "ozet": ozet, "paralellik": paralel, "model": model,
    }
    with open(os.path.join(KLASOR, f"ozet_{ad}.json"), "w", encoding="utf-8") as f:
        json.dump(sonuc, f, ensure_ascii=False, indent=2)
    os.makedirs(os.path.dirname(MODEL_YOLU), exist_ok=True)
    with open(MODEL_YOLU, "w", encoding="utf-8") as f:
        json.dump({**{k: v for k, v in model.items() if k != "anomaliler"},
                   "etiket": etiket, "vekil": sonuc["ortam"]["vekil"], "veri": f"olcumler_{ad}.csv"},
                  f, ensure_ascii=False, indent=2)

    print(f"\nTamamlandı: {len(d.satirlar)} istek, {sure:.0f} saniye.")
    if sonuc["ortam"]["vekil"]:
        print("UYARI: Ölçümler bir vekil sunucu (proxy) üzerinden yapıldı; DNS/TCP süreleri vekile aittir.")
    print("\nÖZET (ortalama / medyan / p95 toplam süre, ms; aktarılan KB):")
    for o in ozet:
        print(f"  {o['deney']:16} {o['kosul']:28} {o['ortalama_ms']:8.1f} {o['medyan_ms']:8.1f} {o['p95_ms']:8.1f}   {o['ort_aktarilan_kb']:8.2f} KB")
    print("\nPARALELLİK (24 istek):")
    for n in (1, 2, 4, 8):
        g = [p for p in paralel if p["is_parcacigi"] == n]
        print(f"  {n} iş parçacığı: ortalama {statistics.mean(p['toplam_sure_ms'] for p in g):.0f} ms, 429 hatası: {sum(p['hata_429'] for p in g)}")
    print(f"\nYAPAY ZEKÂ (yanıt süresi tahmini): R² = {model['r2']}, MAE = {model['mae_ms']} ms "
          f"(her zaman ortalamayı söyleyen taban model: {model['taban_mae_ms']} ms)")
    print(f"  Anormal yavaş istek: {model['anomali_sayisi']} (%{model['anomali_orani'] * 100:.1f})")
    print(f"\nDosyalar: {KLASOR}{os.sep}olcumler_{ad}.csv, ozet_{ad}.csv, ozet_{ad}.json")


if __name__ == "__main__":
    sys.exit(main())

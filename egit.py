"""
YAPAY ZEKÂ MODELLERİNİ EĞİTME BETİĞİ
====================================
Bir yayının başlığına ve özetine bakarak hangi bilim alanına ait olduğunu
tahmin eden İKİ model eğitir (Çok Terimli Naive Bayes, denetimli öğrenme):

  * ANA ALAN MODELİ (asıl model) : 4 ana bilim alanı
        Fen ve Mühendislik · Yaşam Bilimleri · Sağlık Bilimleri · Sosyal ve Beşeri
    Modelin emin olmadığı tahminler "belirsiz" sayılır (güven eşiği).
  * ALT ALAN MODELİ (ek bilgi)   : 26 bilim alanı (Bilgisayar Bilimi, Tıp, ...)

Çalıştırma:
    python egit.py                  # alan başına 1200 yayın indirip eğitir
    python egit.py --min-skor 0.8   # etiket temizleme eşiğini değiştir
    python egit.py --yeniden-indir  # eğitim verisini baştan indir

Adımlar:
  1. VERİ     : OpenAlex'ten 26 alanın her birinden rastgele (sabit tohumlu) yayın indirilir.
  2. TEMİZLİK : OpenAlex'in etiketine az güvendiği (skor < 0.9) yayınlar atılır,
                her alandan eşit sayıda yayın bırakılır (dengeli veri).
  3. AYIRMA   : %80 eğitim, %20 test (her alandan eşit oranda).
  4. EĞİTİM   : Yumuşatma katsayısı (alfa) ve güven eşiği, eğitim verisinden ayrılan
                doğrulama kümesiyle seçilir; öğrenme eğrisi çıkarılır.
  5. TEST     : Modeller hiç görmedikleri test verisiyle sınanır.
  6. KAYIT    : model/ana_alan_modeli.json, model/alan_modeli.json, model/egitim_raporu.json
"""
import argparse
import json
import math
import os
import random
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime

from openalex_client import OpenAlexClient
from yz_analiz import kelimelere_ayir, ozet_metni

KLASOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model")
VERI_DOSYASI = os.path.join(KLASOR, "egitim_verisi.jsonl")
ANA_MODEL_DOSYASI = os.path.join(KLASOR, "ana_alan_modeli.json")
MODEL_DOSYASI = os.path.join(KLASOR, "alan_modeli.json")
RAPOR_DOSYASI = os.path.join(KLASOR, "egitim_raporu.json")
TOHUM = 42

ANA_ALANLAR_TR = {
    "Physical Sciences": "Fen ve Mühendislik",
    "Life Sciences": "Yaşam Bilimleri",
    "Health Sciences": "Sağlık Bilimleri",
    "Social Sciences": "Sosyal ve Beşeri Bilimler",
}

ALANLAR_TR = {
    "Agricultural and Biological Sciences": "Tarım ve Biyoloji",
    "Arts and Humanities": "Sanat ve Beşeri Bilimler",
    "Biochemistry, Genetics and Molecular Biology": "Biyokimya ve Genetik",
    "Business, Management and Accounting": "İşletme ve Yönetim",
    "Chemical Engineering": "Kimya Mühendisliği",
    "Chemistry": "Kimya",
    "Computer Science": "Bilgisayar Bilimi",
    "Decision Sciences": "Karar Bilimleri",
    "Dentistry": "Diş Hekimliği",
    "Earth and Planetary Sciences": "Yer ve Gezegen Bilimleri",
    "Economics, Econometrics and Finance": "Ekonomi ve Finans",
    "Energy": "Enerji",
    "Engineering": "Mühendislik",
    "Environmental Science": "Çevre Bilimi",
    "Health Professions": "Sağlık Meslekleri",
    "Immunology and Microbiology": "İmmünoloji ve Mikrobiyoloji",
    "Materials Science": "Malzeme Bilimi",
    "Mathematics": "Matematik",
    "Medicine": "Tıp",
    "Neuroscience": "Sinirbilim",
    "Nursing": "Hemşirelik",
    "Pharmacology, Toxicology and Pharmaceutics": "Farmakoloji",
    "Physics and Astronomy": "Fizik ve Astronomi",
    "Psychology": "Psikoloji",
    "Social Sciences": "Sosyal Bilimler",
    "Veterinary": "Veterinerlik",
}


# --------------------------------------------------------------------------- #
#  1) VERİ İNDİRME                                                             #
# --------------------------------------------------------------------------- #
def veri_indir(istemci: OpenAlexClient, ornek: int) -> list:
    alanlar = istemci._get("fields", {"per_page": 50, "select": "id,display_name"})["results"]
    kayitlar = []
    for sira, alan in enumerate(sorted(alanlar, key=lambda a: a["display_name"]), 1):
        alan_id = alan["id"].split("/")[-1]
        ad = alan["display_name"]
        sonuclar, sayfa = [], 1
        while len(sonuclar) < ornek:
            veri = istemci._get("works", {
                "filter": f"primary_topic.field.id:{alan_id},has_abstract:true",
                "sample": ornek, "seed": TOHUM, "per_page": min(200, ornek), "page": sayfa,
                "select": "id,title,abstract_inverted_index,primary_topic",
            })
            parca = veri.get("results", [])
            if not parca:
                break
            sonuclar.extend(parca)
            sayfa += 1
        for w in sonuclar[:ornek]:
            metin = f"{w.get('title') or ''}. {ozet_metni(w.get('abstract_inverted_index'))}"
            konu = w.get("primary_topic") or {}
            kayitlar.append({
                "id": w["id"].split("/")[-1], "label": ad, "text": metin,
                # OpenAlex'in bu etikete ne kadar emin olduğu (0-1). Düşük skor = gürültülü etiket
                "score": round(konu.get("score") or 0, 4),
                "domain": (konu.get("domain") or {}).get("display_name"),
            })
        print(f"  [{sira:2}/{len(alanlar)}] {ad:45} {len(sonuclar[:ornek])} yayın")
        time.sleep(0.2)
    return kayitlar


# --------------------------------------------------------------------------- #
#  2) AYIRMA (katmanlı: her alandan aynı oranda)                              #
# --------------------------------------------------------------------------- #
def katmanli_ayir(kayitlar: list, test_orani: float = 0.2, tohum: int = TOHUM) -> tuple:
    rnd = random.Random(tohum)
    gruplar = defaultdict(list)
    for k in kayitlar:
        gruplar[k["label"]].append(k)
    egitim, test = [], []
    for etiket in sorted(gruplar):
        g = gruplar[etiket][:]
        rnd.shuffle(g)
        kes = int(round(len(g) * test_orani))
        test.extend(g[:kes])
        egitim.extend(g[kes:])
    return egitim, test


# --------------------------------------------------------------------------- #
#  3) NAIVE BAYES                                                              #
# --------------------------------------------------------------------------- #
class NaiveBayes:
    """
    Çok Terimli Naive Bayes.
    P(alan | metin) ∝ P(alan) × Π P(kelime | alan)
    Çarpım çok küçük sayılar ürettiği için logaritmalarla toplama yapılır.
    """

    def __init__(self, alfa: float = 1.0, en_fazla_kelime: int = 8000):
        self.alfa = alfa
        self.en_fazla_kelime = en_fazla_kelime

    def egit(self, metinler: list, etiketler: list):
        tokenlar = [kelimelere_ayir(m) for m in metinler]

        # Özellik seçimi: en az 3 belgede geçen, en sık kullanılan kelimeler
        belge_sikligi = Counter()
        for t in tokenlar:
            belge_sikligi.update(set(t))
        adaylar = [k for k, df in belge_sikligi.items() if df >= 3]
        adaylar.sort(key=lambda k: (-belge_sikligi[k], k))
        self.sozluk = sorted(adaylar[: self.en_fazla_kelime])
        sozluk_set = set(self.sozluk)

        self.siniflar = sorted(set(etiketler))
        sinif_sayisi = Counter(etiketler)
        kelime_sayisi = {s: Counter() for s in self.siniflar}
        for t, e in zip(tokenlar, etiketler):
            kelime_sayisi[e].update(k for k in t if k in sozluk_set)

        V = len(self.sozluk)
        N = len(etiketler)
        self.log_onsel = {s: math.log(sinif_sayisi[s] / N) for s in self.siniflar}
        self.log_olabilirlik = {}
        for s in self.siniflar:
            toplam = sum(kelime_sayisi[s].values())
            payda = math.log(toplam + self.alfa * V)
            self.log_olabilirlik[s] = {
                k: math.log(kelime_sayisi[s][k] + self.alfa) - payda for k in self.sozluk
            }
            self.log_olabilirlik[s]["<bilinmeyen>"] = math.log(self.alfa) - payda
        return self

    def olasiliklar(self, metin: str) -> dict:
        t = [k for k in kelimelere_ayir(metin) if k in self.log_olabilirlik[self.siniflar[0]]]
        puan = {s: self.log_onsel[s] + sum(self.log_olabilirlik[s][k] for k in t) for s in self.siniflar}
        en_buyuk = max(puan.values())
        us = {s: math.exp(p - en_buyuk) for s, p in puan.items()}
        toplam = sum(us.values())
        return {s: v / toplam for s, v in us.items()}

    def tahmin(self, metin: str) -> str:
        o = self.olasiliklar(metin)
        return max(o, key=o.get)

    def sozluge_cevir(self, ceviri: dict) -> dict:
        return {
            "algoritma": "Multinomial Naive Bayes",
            "alfa": self.alfa,
            "siniflar": self.siniflar,
            "siniflar_tr": {s: ceviri.get(s, s) for s in self.siniflar},
            "sozluk": self.sozluk,
            "log_onsel": {s: round(v, 5) for s, v in self.log_onsel.items()},
            # Her kelime için sınıf sırasına göre log-olasılık listesi (dosya küçük kalsın)
            "log_olabilirlik": {
                k: [round(self.log_olabilirlik[s][k], 4) for s in self.siniflar]
                for k in self.sozluk + ["<bilinmeyen>"]
            },
        }


# --------------------------------------------------------------------------- #
#  4) DEĞERLENDİRME                                                            #
# --------------------------------------------------------------------------- #
def degerlendir(gercek: list, tahmin: list, siniflar: list) -> dict:
    matris = {g: {t: 0 for t in siniflar} for g in siniflar}
    for g, t in zip(gercek, tahmin):
        matris[g][t] += 1
    sinif_sonuclari = {}
    for s in siniflar:
        dp = matris[s][s]
        yp = sum(matris[g][s] for g in siniflar) - dp
        yn = sum(matris[s].values()) - dp
        kesinlik = dp / (dp + yp) if dp + yp else 0.0
        duyarlilik = dp / (dp + yn) if dp + yn else 0.0
        f1 = 2 * kesinlik * duyarlilik / (kesinlik + duyarlilik) if kesinlik + duyarlilik else 0.0
        sinif_sonuclari[s] = {
            "precision": round(kesinlik, 4), "recall": round(duyarlilik, 4),
            "f1": round(f1, 4), "support": sum(matris[s].values()),
        }
    dogru = sum(1 for g, t in zip(gercek, tahmin) if g == t)
    return {
        "accuracy": round(dogru / len(gercek), 4),
        "macro_precision": round(sum(v["precision"] for v in sinif_sonuclari.values()) / len(siniflar), 4),
        "macro_recall": round(sum(v["recall"] for v in sinif_sonuclari.values()) / len(siniflar), 4),
        "macro_f1": round(sum(v["f1"] for v in sinif_sonuclari.values()) / len(siniflar), 4),
        "per_class": sinif_sonuclari,
        "confusion_matrix": {"labels": siniflar, "rows": [[matris[g][t] for t in siniflar] for g in siniflar]},
    }


def temizle_ve_dengele(kayitlar: list, min_skor: float) -> list:
    """Etiket skoru düşük yayınları atar, her alandan eşit sayıda yayın bırakır."""
    temiz = [k for k in kayitlar if k.get("score", 1.0) >= min_skor and k.get("domain")]
    sayi = Counter(k["label"] for k in temiz)
    n = min(sayi.values())
    alinan, dengeli = Counter(), []
    for k in temiz:
        if alinan[k["label"]] < n:
            alinan[k["label"]] += 1
            dengeli.append(k)
    return dengeli


def secici_dogruluk(olasiliklar: list, gercek: list, esik: float) -> tuple:
    """Güveni eşiğin üstündeki tahminlerin doğruluğu ve kapsamı (kaçına cevap verildiği)."""
    cevap = [(max(o, key=o.get), g) for o, g in zip(olasiliklar, gercek) if max(o.values()) >= esik]
    if not cevap:
        return 0.0, 0.0
    return sum(t == g for t, g in cevap) / len(cevap), len(cevap) / len(gercek)


def model_egit(ad: str, egitim: list, test: list, etiket, kelime: int, ceviri: dict, esik_sec: bool) -> tuple:
    """Bir modeli eğitir, test eder; (model, rapor) döndürür."""
    print(f"\n=== {ad} ===")
    metin = lambda liste: [k["text"] for k in liste]
    etk = lambda liste: [etiket(k) for k in liste]

    # Alfa seçimi (eğitimin %15'i doğrulama)
    alt, dogr = katmanli_ayir(egitim, 0.15, tohum=TOHUM + 1)
    alfa_sonuclari = []
    for alfa in [0.03, 0.1, 0.3, 1.0]:
        m = NaiveBayes(alfa, kelime).egit(metin(alt), etk(alt))
        d = sum(m.tahmin(k["text"]) == etiket(k) for k in dogr) / len(dogr)
        alfa_sonuclari.append({"alpha": alfa, "val_accuracy": round(d, 4)})
        print(f"   alfa={alfa:<5} doğrulama doğruluğu = %{d * 100:.1f}")
    alfa = max(alfa_sonuclari, key=lambda x: (x["val_accuracy"], -x["alpha"]))["alpha"]

    # Güven eşiği seçimi: doğrulamada %85 seçici doğruluğa ulaşan en düşük eşik
    esik, esik_tablosu = None, []
    if esik_sec:
        m = NaiveBayes(alfa, kelime).egit(metin(alt), etk(alt))
        o = [m.olasiliklar(k["text"]) for k in dogr]
        for e in [0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99]:
            d, kap = secici_dogruluk(o, etk(dogr), e)
            esik_tablosu.append({"threshold": e, "val_accuracy": round(d, 4), "coverage": round(kap, 4)})
            print(f"   güven >= {e:<4}: doğruluk %{d * 100:.1f}, kapsam %{kap * 100:.1f}")
            if esik is None and d >= 0.85:
                esik = e
        esik = esik or 0.9
        print(f"   Seçilen güven eşiği = {esik}")

    # Öğrenme eğrisi
    karisik = egitim[:]
    random.Random(TOHUM).shuffle(karisik)
    ogrenme = []
    for oran in [0.1, 0.25, 0.5, 0.75, 1.0]:
        parca = karisik[: int(len(karisik) * oran)]
        m = NaiveBayes(alfa, kelime).egit(metin(parca), etk(parca))
        d = sum(m.tahmin(k["text"]) == etiket(k) for k in test) / len(test)
        ogrenme.append({"train_size": len(parca), "test_accuracy": round(d, 4)})
    print("   Öğrenme eğrisi: " + ", ".join(f"{x['train_size']} örnek → %{x['test_accuracy'] * 100:.1f}" for x in ogrenme))

    # Son model ve test
    model = NaiveBayes(alfa, kelime).egit(metin(egitim), etk(egitim))
    olas = [model.olasiliklar(k["text"]) for k in test]
    tahmin = [max(o, key=o.get) for o in olas]
    sonuc = degerlendir(etk(test), tahmin, model.siniflar)
    sonuc["top3_accuracy"] = round(sum(etiket(k) in sorted(o, key=o.get, reverse=True)[:3] for o, k in zip(olas, test)) / len(test), 4)
    cogunluk = Counter(etk(egitim)).most_common(1)[0][0]
    taban = sum(etiket(k) == cogunluk for k in test) / len(test)
    if esik:
        d, kap = secici_dogruluk(olas, etk(test), esik)
        sonuc["selective"] = {"threshold": esik, "accuracy": round(d, 4), "coverage": round(kap, 4)}

    print(f"   TEST ({len(test)} görülmemiş yayın):")
    print(f"     Doğruluk            : %{sonuc['accuracy'] * 100:.1f}   (taban çizgisi: %{taban * 100:.1f})")
    if esik:
        print(f"     Emin olduğu tahminler (güven >= {esik}): doğruluk %{sonuc['selective']['accuracy'] * 100:.1f}, "
              f"kapsam %{sonuc['selective']['coverage'] * 100:.1f}")
    print(f"     İlk 3 tahminde doğru: %{sonuc['top3_accuracy'] * 100:.1f}")
    print(f"     Makro F1            : %{sonuc['macro_f1'] * 100:.1f}")

    model_sozluk = model.sozluge_cevir(ceviri)
    model_sozluk["egitim"] = {
        "tarih": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "egitim_ornegi": len(egitim), "test_ornegi": len(test), "sinif_sayisi": len(model.siniflar),
        "test_dogrulugu": sonuc["accuracy"], "makro_f1": sonuc["macro_f1"], "ilk3_dogrulugu": sonuc["top3_accuracy"],
        "taban_dogruluk": round(taban, 4),
    }
    if esik:
        model_sozluk["guven_esigi"] = esik
        model_sozluk["egitim"].update({"guvenli_dogruluk": sonuc["selective"]["accuracy"], "kapsam": sonuc["selective"]["coverage"]})
    rapor = {
        "algorithm": "Multinomial Naive Bayes", "alpha": alfa, "vocabulary": len(model.sozluk),
        "alpha_search": alfa_sonuclari, "threshold_search": esik_tablosu, "learning_curve": ogrenme,
        "baseline_accuracy": round(taban, 4), "test": sonuc,
    }
    return model_sozluk, rapor


def main():
    ayrac = argparse.ArgumentParser(description="Bilim alanı sınıflandırma modellerini eğitir")
    ayrac.add_argument("--ornek", type=int, default=1200, help="her alandan indirilecek yayın sayısı")
    ayrac.add_argument("--min-skor", type=float, default=0.9, help="OpenAlex etiket güveni bu değerin altındaysa yayın atılır")
    ayrac.add_argument("--yeniden-indir", action="store_true", help="kayıtlı eğitim verisini yok say")
    arg = ayrac.parse_args()

    os.makedirs(KLASOR, exist_ok=True)
    istemci = OpenAlexClient(mailto=os.environ.get("OPENALEX_MAILTO", ""), api_key=os.environ.get("OPENALEX_API_KEY", ""))

    # 1) Veri
    kayitlar = []
    if os.path.exists(VERI_DOSYASI) and not arg.yeniden_indir:
        with open(VERI_DOSYASI, encoding="utf-8") as f:
            kayitlar = [json.loads(s) for s in f]
    if not kayitlar or "score" not in kayitlar[0]:
        print(f"1) OpenAlex'ten eğitim verisi indiriliyor (alan başına {arg.ornek} yayın, birkaç dakika sürer)...")
        kayitlar = veri_indir(istemci, arg.ornek)
        with open(VERI_DOSYASI, "w", encoding="utf-8") as f:
            for k in kayitlar:
                f.write(json.dumps(k, ensure_ascii=False) + "\n")
    print(f"1) Ham veri: {len(kayitlar)} yayın")

    # 2) Temizlik
    veri = temizle_ve_dengele(kayitlar, arg.min_skor)
    print(f"2) Etiket skoru >= {arg.min_skor} olan, dengelenmiş veri: {len(veri)} yayın "
          f"(alan başına {len(veri) // 26})")

    # 3) Ayırma
    egitim, test = katmanli_ayir(veri, 0.2)
    print(f"3) Eğitim: {len(egitim)} yayın, Test: {len(test)} yayın")

    # 4-5) Eğitim ve test
    ana_model, ana_rapor = model_egit("ANA ALAN MODELİ (4 sınıf)", egitim, test, lambda k: k["domain"],
                                      40000, ANA_ALANLAR_TR, esik_sec=True)
    alt_model, alt_rapor = model_egit("ALT ALAN MODELİ (26 sınıf)", egitim, test, lambda k: k["label"],
                                      15000, ALANLAR_TR, esik_sec=False)

    # 6) Kayıt
    for yol, m in [(ANA_MODEL_DOSYASI, ana_model), (MODEL_DOSYASI, alt_model)]:
        with open(yol, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, separators=(",", ":"))
    rapor = {
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "data": {"raw": len(kayitlar), "clean_balanced": len(veri), "train": len(egitim), "test": len(test),
                 "min_label_score": arg.min_skor, "source": "OpenAlex works, has_abstract:true, sample seed=42"},
        "domain_model": ana_rapor,
        "field_model": alt_rapor,
        "labels_tr": {**ANA_ALANLAR_TR, **ALANLAR_TR},
    }
    with open(RAPOR_DOSYASI, "w", encoding="utf-8") as f:
        json.dump(rapor, f, ensure_ascii=False, indent=2)
    print(f"\n6) Modeller kaydedildi: {ANA_MODEL_DOSYASI}, {MODEL_DOSYASI}")
    print(f"   Rapor: {RAPOR_DOSYASI}")
    print("   Uygulamayı yeniden başlatınca yeni modeller kullanılır.")


if __name__ == "__main__":
    sys.exit(main())

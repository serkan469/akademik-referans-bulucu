"""
YAPAY ZEKÂ MODELİNİ EĞİTME BETİĞİ
=================================
Bir yayının başlığına ve özetine bakarak hangi BİLİM ALANINA ait olduğunu
tahmin eden bir model eğitir (Çok Terimli Naive Bayes, denetimli öğrenme).

Çalıştırma:
    python egit.py                 # alan başına 600 yayınla eğit
    python egit.py --ornek 800     # daha fazla veriyle eğit
    python egit.py --yeniden-indir # eğitim verisini baştan indir

Adımlar:
  1. VERİ   : OpenAlex'ten 26 bilim alanının her birinden rastgele (sabit tohumlu)
              yayınlar indirilir. Etiket = OpenAlex'in yayına verdiği alan.
  2. AYIRMA : Veri %80 eğitim, %20 test olarak ayrılır (her alandan eşit oranda).
  3. EĞİTİM : Naive Bayes, her alanda hangi kelimelerin ne sıklıkla geçtiğini öğrenir.
              Yumuşatma katsayısı (alfa) eğitim verisinin bir kısmıyla seçilir.
  4. TEST   : Model daha önce hiç görmediği test verisiyle sınanır; doğruluk,
              kesinlik, duyarlılık, F1 ve karmaşıklık matrisi hesaplanır.
  5. KAYIT  : Model -> model/alan_modeli.json, sonuçlar -> model/egitim_raporu.json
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
MODEL_DOSYASI = os.path.join(KLASOR, "alan_modeli.json")
RAPOR_DOSYASI = os.path.join(KLASOR, "egitim_raporu.json")
TOHUM = 42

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
                "select": "id,title,abstract_inverted_index",
            })
            parca = veri.get("results", [])
            if not parca:
                break
            sonuclar.extend(parca)
            sayfa += 1
        for w in sonuclar[:ornek]:
            metin = f"{w.get('title') or ''}. {ozet_metni(w.get('abstract_inverted_index'))}"
            kayitlar.append({"id": w["id"].split("/")[-1], "label": ad, "text": metin})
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

    def sozluge_cevir(self) -> dict:
        return {
            "algoritma": "Multinomial Naive Bayes",
            "alfa": self.alfa,
            "siniflar": self.siniflar,
            "siniflar_tr": {s: ALANLAR_TR.get(s, s) for s in self.siniflar},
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


def main():
    ayrac = argparse.ArgumentParser(description="Bilim alanı sınıflandırma modelini eğitir")
    ayrac.add_argument("--ornek", type=int, default=600, help="her alandan indirilecek yayın sayısı")
    ayrac.add_argument("--kelime", type=int, default=15000, help="modelin kullanacağı en fazla kelime sayısı")
    ayrac.add_argument("--yeniden-indir", action="store_true", help="kayıtlı eğitim verisini yok say")
    arg = ayrac.parse_args()

    os.makedirs(KLASOR, exist_ok=True)
    istemci = OpenAlexClient(mailto=os.environ.get("OPENALEX_MAILTO", ""), api_key=os.environ.get("OPENALEX_API_KEY", ""))

    # 1) Veri
    if os.path.exists(VERI_DOSYASI) and not arg.yeniden_indir:
        with open(VERI_DOSYASI, encoding="utf-8") as f:
            kayitlar = [json.loads(s) for s in f]
        print(f"1) Kayıtlı eğitim verisi kullanılıyor: {len(kayitlar)} yayın")
    else:
        print(f"1) OpenAlex'ten eğitim verisi indiriliyor (alan başına {arg.ornek} yayın)...")
        kayitlar = veri_indir(istemci, arg.ornek)
        with open(VERI_DOSYASI, "w", encoding="utf-8") as f:
            for k in kayitlar:
                f.write(json.dumps(k, ensure_ascii=False) + "\n")
        print(f"   Toplam {len(kayitlar)} yayın kaydedildi -> {VERI_DOSYASI}")

    # 2) Ayırma
    egitim, test = katmanli_ayir(kayitlar, 0.2)
    print(f"2) Eğitim: {len(egitim)} yayın, Test: {len(test)} yayın")

    # 3) Alfa seçimi: eğitim verisinin %15'i doğrulama için ayrılır
    alt_egitim, dogrulama = katmanli_ayir(egitim, 0.15, tohum=TOHUM + 1)
    print("3) Yumuşatma katsayısı (alfa) seçiliyor:")
    alfa_sonuclari = []
    for alfa in [0.03, 0.1, 0.3, 1.0, 2.0]:
        m = NaiveBayes(alfa, arg.kelime).egit([k["text"] for k in alt_egitim], [k["label"] for k in alt_egitim])
        dogruluk = sum(m.tahmin(k["text"]) == k["label"] for k in dogrulama) / len(dogrulama)
        alfa_sonuclari.append({"alpha": alfa, "val_accuracy": round(dogruluk, 4)})
        print(f"   alfa={alfa:<5} doğrulama doğruluğu = %{dogruluk * 100:.1f}")
    en_iyi_alfa = max(alfa_sonuclari, key=lambda x: (x["val_accuracy"], -x["alpha"]))["alpha"]
    print(f"   Seçilen alfa = {en_iyi_alfa}")

    # Öğrenme eğrisi: daha fazla veri = daha iyi model mi?
    print("   Öğrenme eğrisi:")
    ogrenme = []
    rnd = random.Random(TOHUM)
    karisik = egitim[:]
    rnd.shuffle(karisik)
    for oran in [0.1, 0.25, 0.5, 0.75, 1.0]:
        parca = karisik[: max(len(set(k["label"] for k in egitim)), int(len(karisik) * oran))]
        m = NaiveBayes(en_iyi_alfa, arg.kelime).egit([k["text"] for k in parca], [k["label"] for k in parca])
        d = sum(m.tahmin(k["text"]) == k["label"] for k in test) / len(test)
        ogrenme.append({"train_size": len(parca), "test_accuracy": round(d, 4)})
        print(f"   {len(parca):5} eğitim örneği -> test doğruluğu %{d * 100:.1f}")

    # 4) Son model: tüm eğitim verisiyle
    t0 = time.time()
    model = NaiveBayes(en_iyi_alfa, arg.kelime).egit([k["text"] for k in egitim], [k["label"] for k in egitim])
    sure = time.time() - t0
    tahminler, ilk3 = [], 0
    for k in test:
        o = model.olasiliklar(k["text"])
        sirali = sorted(o, key=o.get, reverse=True)
        tahminler.append(sirali[0])
        ilk3 += int(k["label"] in sirali[:3])
    sonuc = degerlendir([k["label"] for k in test], tahminler, model.siniflar)
    sonuc["top3_accuracy"] = round(ilk3 / len(test), 4)

    # Karşılaştırma için taban çizgisi: her şeye en kalabalık sınıfı demek
    cogunluk = Counter(k["label"] for k in egitim).most_common(1)[0][0]
    taban = sum(k["label"] == cogunluk for k in test) / len(test)

    print(f"4) TEST SONUCU ({len(test)} görülmemiş yayın):")
    print(f"   Doğruluk (accuracy) : %{sonuc['accuracy'] * 100:.1f}   (rastgele/taban: %{taban * 100:.1f})")
    print(f"   İlk 3 tahminde doğru: %{sonuc['top3_accuracy'] * 100:.1f}")
    print(f"   Makro kesinlik      : %{sonuc['macro_precision'] * 100:.1f}")
    print(f"   Makro duyarlılık    : %{sonuc['macro_recall'] * 100:.1f}")
    print(f"   Makro F1            : %{sonuc['macro_f1'] * 100:.1f}")
    en_iyi = sorted(sonuc["per_class"].items(), key=lambda kv: -kv[1]["f1"])
    print("   En iyi tanınan alanlar : " + ", ".join(f"{ALANLAR_TR[s]} (F1 %{v['f1'] * 100:.0f})" for s, v in en_iyi[:3]))
    print("   En zor alanlar         : " + ", ".join(f"{ALANLAR_TR[s]} (F1 %{v['f1'] * 100:.0f})" for s, v in en_iyi[-3:]))

    # 5) Kayıt
    model_sozluk = model.sozluge_cevir()
    model_sozluk["egitim"] = {
        "tarih": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "egitim_ornegi": len(egitim), "test_ornegi": len(test),
        "test_dogrulugu": sonuc["accuracy"], "makro_f1": sonuc["macro_f1"],
        "ilk3_dogrulugu": sonuc["top3_accuracy"], "sinif_sayisi": len(model.siniflar),
    }
    with open(MODEL_DOSYASI, "w", encoding="utf-8") as f:
        json.dump(model_sozluk, f, ensure_ascii=False, separators=(",", ":"))
    rapor = {
        "date": model_sozluk["egitim"]["tarih"],
        "data": {"total": len(kayitlar), "train": len(egitim), "test": len(test),
                 "per_class": dict(Counter(k["label"] for k in kayitlar)), "source": "OpenAlex, has_abstract:true, sample seed=42"},
        "model": {"algorithm": "Multinomial Naive Bayes", "alpha": en_iyi_alfa, "vocabulary": len(model.sozluk),
                  "training_seconds": round(sure, 2)},
        "alpha_search": alfa_sonuclari,
        "learning_curve": ogrenme,
        "baseline_accuracy": round(taban, 4),
        "test": sonuc,
        "labels_tr": ALANLAR_TR,
    }
    with open(RAPOR_DOSYASI, "w", encoding="utf-8") as f:
        json.dump(rapor, f, ensure_ascii=False, indent=2)
    boyut = os.path.getsize(MODEL_DOSYASI) / 1024 / 1024
    print(f"5) Model kaydedildi: {MODEL_DOSYASI} ({boyut:.1f} MB)")
    print(f"   Rapor kaydedildi: {RAPOR_DOSYASI}")
    print("   Uygulamayı yeniden başlatınca yeni model kullanılır.")


if __name__ == "__main__":
    sys.exit(main())

"""
TOPLU KONTROL: Sistemi çok sayıda akademisyen üzerinde sınar
============================================================
Bir kurumdan (varsayılan: Düzce Üniversitesi) son 1 yılda yayını olan akademisyenleri
rastgele (sabit tohumlu) seçer ve her biri için uygulamanın kendi kodunu çalıştırır.

Kontroller:
  * Hata        : istek çöktü mü, kaç saniye sürdü?
  * Bütünlük    : aynı kaynak iki kez sayılmış mı? (aynı OpenAlex kimliği, aynı DOI, aynı başlık+yıl)
                  'kaç eserde kullanıldı' değeri yayın sayısını aşıyor mu?
  * Veri kalitesi: çapraz doğrulama oranı, eklenen/doğrulanamayan kaynak, yıl çelişkisi
  * Yapay zekâ  : modelin OpenAlex etiketleriyle uyumu, küme sayısı

Çalıştırma:
    python toplu_kontrol.py                 # 40 akademisyen
    python toplu_kontrol.py --sayi 20 --kurum I54001450
Çıktı: veri/toplu_kontrol_<tarih>.csv ve .json
"""
import argparse
import csv
import json
import os
import random
import re
import statistics
import sys
import time
import unicodedata
from collections import Counter
from datetime import datetime

os.environ.setdefault("NO_BROWSER", "1")
from app import app, client  # noqa: E402  (uygulamanın kendi kodu kullanılır)
from openalex_client import days_ago  # noqa: E402
from veri_kaynaklari import _ayni_eser  # noqa: E402

KLASOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "veri")


def baslik_anahtari(t: str) -> str:
    t = unicodedata.normalize("NFKD", (t or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def akademisyen_sec(kurum: str, sayi: int) -> list:
    """Kurumdan son 1 yılda yayını olan akademisyenleri rastgele seçer."""
    adaylar = {}
    for sayfa in (1, 2):
        veri = client._get("works", {
            "filter": f"authorships.institutions.id:{kurum},from_publication_date:{days_ago(365)}",
            "sample": 400, "seed": 42, "per_page": 200, "page": sayfa,
            "select": "id,authorships",
        })
        for w in veri.get("results", []):
            for a in w.get("authorships") or []:
                if any((i.get("id") or "").endswith(kurum) for i in a.get("institutions") or []):
                    aid = ((a.get("author") or {}).get("id") or "").replace("https://openalex.org/", "")
                    if aid:
                        adaylar[aid] = (a.get("author") or {}).get("display_name") or ""
    secilen = sorted(adaylar.items())
    random.Random(42).shuffle(secilen)
    return secilen[:sayi]


def dunyadan_sec(sayi: int, tohum: int = 7) -> list:
    """Tüm OpenAlex'ten, son 1 yılda yayını olan yazarları rastgele seçer (her yayından bir yazar)."""
    veri = client._get("works", {"filter": f"from_publication_date:{days_ago(365)}", "sample": min(200, sayi * 3),
                                 "seed": tohum, "per_page": 200, "select": "id,authorships"})
    rnd = random.Random(tohum)
    secilen = {}
    for w in veri.get("results", []):
        yazarlar = [a for a in (w.get("authorships") or []) if (a.get("author") or {}).get("id")]
        if yazarlar:
            a = rnd.choice(yazarlar)["author"]
            secilen[a["id"].replace("https://openalex.org/", "")] = a.get("display_name") or ""
    liste = sorted(secilen.items())
    rnd.shuffle(liste)
    return liste[:sayi]


def uc_durumlar() -> list:
    """Sorun çıkarması muhtemel profilleri bilerek seçer."""
    secilen = []
    durumlar = [
        ("dev ortak çalışma (2000+ yazarlı makale)", {"filter": f"authors_count:>2000,from_publication_date:{days_ago(365)}"}),
        ("Çince yayın", {"filter": f"language:zh,from_publication_date:{days_ago(365)}"}),
        ("Arapça yayın", {"filter": f"language:ar,from_publication_date:{days_ago(365)}"}),
        ("Rusça yayın", {"filter": f"language:ru,from_publication_date:{days_ago(365)}"}),
        ("veri seti yayını", {"filter": f"type:dataset,from_publication_date:{days_ago(365)}"}),
        ("ön baskı (preprint)", {"filter": f"type:preprint,from_publication_date:{days_ago(365)}"}),
        ("DOI'siz yayın", {"filter": f"has_doi:false,from_publication_date:{days_ago(365)}"}),
        ("geri çekilmiş yayın", {"filter": "is_retracted:true"}),
    ]
    for aciklama, p in durumlar:
        try:
            veri = client._get("works", {**p, "sample": 5, "seed": 3, "per_page": 5, "select": "id,authorships"})
        except Exception as exc:
            print(f"  uç durum atlandı ({aciklama}): {exc}")
            continue
        for w in veri.get("results", []):
            yazar = next((a["author"] for a in (w.get("authorships") or []) if (a.get("author") or {}).get("id")), None)
            if yazar:
                secilen.append((yazar["id"].replace("https://openalex.org/", ""), f"{yazar.get('display_name') or ''} [{aciklama}]"))
                break
    # Çok üretken yazar: son 1 yılda en çok yayını olan
    try:
        veri = client._get("works", {"filter": f"from_publication_date:{days_ago(365)}", "group_by": "authorships.author.id"})
        en = (veri.get("group_by") or [{}])[0]
        if en.get("key"):
            secilen.append((en["key"].replace("https://openalex.org/", ""), f"{en.get('key_display_name', '')} [çok üretken: {en.get('count')} yayın]"))
    except Exception as exc:
        print(f"  uç durum atlandı (çok üretken): {exc}")
    return secilen


def ornek_sec(kurum: str = "I54001450", tohum: int = 42, en_az_eser: int = 3, en_az_kaynak: int = 50) -> list:
    """Rapordaki örnek tablo için üç akademisyeni KURALLA seçer (tekrar üretilebilir):
    1) seçilen kurumdan (varsayılan Düzce Üniversitesi), 2) Türkiye'deki başka bir kurumdan,
    3) Türkiye dışından. Her grupta son 1 yılın yayınlarından rastgele (tohum) örneklem alınır ve
    sırayla bakılan yazarlardan son 1 yılda en az 'en_az_eser' yayını ve en az 'en_az_kaynak'
    kaynağı (OpenAlex'te) olan ilk yazar seçilir. Kurum ya da veri yayıncısı profilleri elenir."""
    gruplar = [
        ("Düzce Üniversitesi", f"authorships.institutions.id:{kurum}"),
        ("Türkiye (başka kurum)", f"authorships.institutions.country_code:TR,authorships.institutions.id:!{kurum}"),
        ("Dünya (Türkiye dışı)", "authorships.institutions.country_code:!TR,has_references:true"),
    ]
    secilen = []
    for grup, filtre in gruplar:
        veri = client._get("works", {"filter": f"{filtre},from_publication_date:{days_ago(365)},type:article",
                                     "sample": 100, "seed": tohum, "per_page": 100, "select": "id,authorships"})
        adaylar = []
        for w in veri.get("results", []):
            for a in w.get("authorships") or []:
                yazar = a.get("author") or {}
                kurumlar = [i.get("id") or "" for i in a.get("institutions") or []]
                ulkeler = [i.get("country_code") for i in a.get("institutions") or []]
                if not yazar.get("id"):
                    continue
                if grup.startswith("Düzce") and not any(k.endswith(kurum) for k in kurumlar):
                    continue
                if grup.startswith("Türkiye") and ("TR" not in ulkeler or any(k.endswith(kurum) for k in kurumlar)):
                    continue
                if grup.startswith("Dünya") and (not ulkeler or "TR" in ulkeler):
                    continue
                adaylar.append((yazar["id"].replace("https://openalex.org/", ""), yazar.get("display_name") or ""))
        adaylar = sorted(set(adaylar))
        random.Random(tohum).shuffle(adaylar)
        for aid, ad in adaylar:
            eserler = client.get_author_works(aid, days_ago(365), max_items=200)
            kaynak = len({r for w in eserler for r in (w.get("referenced_works") or [])})
            veri_seti = sum(1 for w in eserler if w.get("type") in ("dataset", "other"))
            if en_az_eser <= len(eserler) < 200 and kaynak >= en_az_kaynak and veri_seti == 0:
                secilen.append((aid, f"{ad} [{grup}]"))
                print(f"  {grup}: {ad} ({aid}) - {len(eserler)} yayın, OpenAlex'te {kaynak} kaynak")
                break
    return secilen


def kontrol_et(test, aid: str, ad: str) -> dict:
    satir = {"author_id": aid, "ad": ad}
    t0 = time.time()
    yanit = test.get(f"/api/references?author_id={aid}&days=365&sources=OA,CR,S2")
    satir["sure_sn"] = round(time.time() - t0, 1)
    d = yanit.get_json(silent=True) or {}
    satir["http"] = yanit.status_code
    if yanit.status_code != 200:
        satir["hata"] = d.get("error", "bilinmeyen hata")[:200]
        return satir

    refs = d.get("references") or []
    st, q = d.get("stats") or {}, d.get("data_quality") or {}
    a = d.get("analysis") or {}
    eser = st.get("total_works", 0)

    # --- Bütünlük kontrolleri
    idler = Counter(r["id"] for r in refs)
    doiler = Counter(r["doi"].lower() for r in refs if r.get("doi"))
    # Başlık tekrarı: aynı başlıklı kayıtlar ancak AYNI ESER ise (yıl farkı ≤ 1 ve ortak yazar soyadı;
    # uygulamanın kendi kuralı) tekrar sayılır. Farklı yazarların aynı başlıklı makaleleri tekrar değildir.
    gruplar = {}
    for r in refs:
        anahtar = baslik_anahtari(r.get("title"))
        if len(anahtar) > 15:
            gruplar.setdefault(anahtar, []).append(r)
    tekrar_baslik, ayni_baslik_farkli = 0, 0
    for grup in gruplar.values():
        for i, r in enumerate(grup[1:], 1):
            if any(_ayni_eser(r, o) for o in grup[:i]):
                tekrar_baslik += 1
            else:
                ayni_baslik_farkli += 1
    satir.update({
        "eser": eser,
        "eser_kaynakcasiz": sum(1 for w in d.get("works") or [] if not w.get("ref_count")),
        "birlesik_kaynak": st.get("unique_refs", 0),
        "toplam_atif": st.get("total_ref_ids", 0),
        "tekrar_id": sum(n - 1 for n in idler.values() if n > 1),
        "tekrar_doi": sum(n - 1 for n in doiler.values() if n > 1),
        "tekrar_baslik": tekrar_baslik,
        "ayni_baslik_farkli_eser": ayni_baslik_farkli,
        "kullanim_tasmasi": sum(1 for r in refs if (r.get("used_in") or 0) > eser),
        # Sayılan ama ayrıntısı getirilemediği için listede görünmeyen kaynak (sınır aşılmadıysa 0 olmalı)
        "listelenmeyen": 0 if st.get("capped") else max(0, st.get("unique_refs", 0) - len(refs)),
        "toplam_tutarli": int(st.get("total_ref_ids", 0) == sum(w.get("ref_count", 0) for w in d.get("works") or [])),
    })
    # --- Veri kalitesi
    if q:
        iki = sum(n for c, n in q.get("kombinasyon", []) if "+" in c)
        satir.update({
            "openalex_kaynak": q.get("sadece_openalex", 0),
            "eklenen": q.get("eklenen", 0),
            "capraz_dogrulama": round(iki / q["birlesik"], 3) if q.get("birlesik") else None,
            "metinle_eslesen": q.get("metinle_eslesen", 0),
            "aramayla_eslesen": q.get("aramayla_eslesen", 0),
            "dogrulanamayan": q.get("dogrulanamayan", 0),
            "yil_celiskisi": q.get("yil_celiskisi", 0),
            "yil_karsilastirilan": q.get("yil_karsilastirilan", 0),
            "crossref_hata": (q.get("kaynaklar", {}).get("CR") or {}).get("hata", 0),
        })
    # --- Yapay zekâ
    f, t = a.get("fields") or {}, a.get("topics") or {}
    satir.update({
        "ana_alan_uyum": f.get("domain_agreement"), "ana_alan_karsilastirilan": f.get("domain_compared"),
        "alt_alan_uyum": f.get("agreement"),
        "belirsiz_orani": round(dict(f.get("domains") or []).get("Belirsiz", 0) / f["classified"], 3) if f.get("classified") else None,
        "kume_sayisi": t.get("k"), "kume_secimi": t.get("k_secim"),
        "istek_sayisi": (d.get("network") or {}).get("istek_sayisi"),
    })
    return satir


def main():
    ayrac = argparse.ArgumentParser(description="Sistemi çok sayıda akademisyen üzerinde sınar")
    ayrac.add_argument("--kurum", default="I54001450", help="OpenAlex kurum kimliği (varsayılan: Düzce Üniversitesi)")
    ayrac.add_argument("--sayi", type=int, default=40, help="kontrol edilecek akademisyen sayısı")
    ayrac.add_argument("--tohum", type=int, default=7, help="dünya örneklemi için rastgelelik tohumu (farklı kişiler için değiştirin)")
    ayrac.add_argument("--kapsam", choices=["kurum", "dunya", "ornek"], default="kurum",
                       help="kurum: tek kurumdan; dunya: tüm OpenAlex'ten rastgele + uç durumlar; "
                            "ornek: --yazarlar ile verilenler, verilmezse kuralla seçilen 3 örnek (Düzce, Türkiye, dünya)")
    ayrac.add_argument("--yazarlar", default="", help='ornek kapsamı için "A123:Ad Soyad,A456:Ad Soyad" biçiminde liste')
    arg = ayrac.parse_args()

    os.makedirs(KLASOR, exist_ok=True)
    if arg.kapsam == "ornek":
        secilen = ([tuple(x.split(":", 1)) if ":" in x else (x, x) for x in arg.yazarlar.split(",") if x.strip()]
                   or ornek_sec(arg.kurum))
    elif arg.kapsam == "dunya":
        secilen = dunyadan_sec(arg.sayi, arg.tohum) + uc_durumlar()
    else:
        secilen = akademisyen_sec(arg.kurum, arg.sayi)
    print(f"{len(secilen)} akademisyen seçildi. Kontrol başlıyor...\n")
    test = app.test_client()
    satirlar = []
    for i, (aid, ad) in enumerate(secilen, 1):
        print(f"    ... {i}/{len(secilen)} {ad} ({aid}) başlıyor", flush=True)
        s = kontrol_et(test, aid, ad)
        satirlar.append(s)
        if "hata" in s:
            print(f"[{i:2}/{len(secilen)}] {ad[:28]:28} HATA: {s['hata']}")
        else:
            print(f"[{i:2}/{len(secilen)}] {ad[:28]:28} {s['sure_sn']:5.1f} sn | eser {s['eser']:3} | kaynak {s['birlesik_kaynak']:4} "
                  f"(+{s.get('eklenen', 0)}) | çapraz {s.get('capraz_dogrulama')} | tekrar {s['tekrar_id'] + s['tekrar_doi'] + s['tekrar_baslik']}")

    alanlar = sorted({k for s in satirlar for k in s}, key=lambda k: list(satirlar[0]).index(k) if k in satirlar[0] else 99)
    zaman = arg.kapsam + "_" + datetime.now().strftime("%Y%m%d_%H%M")
    with open(os.path.join(KLASOR, f"toplu_kontrol_{zaman}.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=alanlar, delimiter=";")
        w.writeheader()
        w.writerows(satirlar)

    ok = [s for s in satirlar if "hata" not in s]
    eserli = [s for s in ok if s["eser"] > 0]
    kaynakli = [s for s in eserli if s["birlesik_kaynak"] > 0]
    def ort(anahtar, liste=kaynakli):
        v = [s[anahtar] for s in liste if s.get(anahtar) is not None]
        return round(statistics.mean(v), 3) if v else None
    ozet = {
        "tarih": datetime.now().strftime("%Y-%m-%d %H:%M"), "kapsam": arg.kapsam, "kurum": arg.kurum if arg.kapsam == "kurum" else None,
        "akademisyen": len(satirlar), "hata": len(satirlar) - len(ok),
        "eseri_olan": len(eserli), "kaynakcasi_olan": len(kaynakli),
        "ortalama_sure_sn": ort("sure_sn", ok), "en_uzun_sure_sn": max((s["sure_sn"] for s in ok), default=None),
        "tekrar_toplam": sum(s["tekrar_id"] + s["tekrar_doi"] + s["tekrar_baslik"] for s in ok),
        "kullanim_tasmasi_toplam": sum(s["kullanim_tasmasi"] for s in ok),
        "listelenmeyen_toplam": sum(s["listelenmeyen"] for s in ok),
        "ayni_baslik_farkli_eser_toplam": sum(s["ayni_baslik_farkli_eser"] for s in ok),
        "tutarsiz_toplam": sum(1 for s in eserli if not s["toplam_tutarli"]),
        "toplam_kaynak": sum(s["birlesik_kaynak"] for s in kaynakli),
        "toplam_eklenen": sum(s.get("eklenen", 0) for s in kaynakli),
        "toplam_dogrulanamayan": sum(s.get("dogrulanamayan", 0) for s in kaynakli),
        "toplam_metinle_eslesen": sum(s.get("metinle_eslesen", 0) for s in kaynakli),
        "ortalama_capraz_dogrulama": ort("capraz_dogrulama"),
        "yil_celiskisi": sum(s.get("yil_celiskisi", 0) for s in kaynakli),
        "yil_karsilastirilan": sum(s.get("yil_karsilastirilan", 0) for s in kaynakli),
        "ortalama_ana_alan_uyum": ort("ana_alan_uyum"),
        "ortalama_alt_alan_uyum": ort("alt_alan_uyum"),
        "ortalama_belirsiz_orani": ort("belirsiz_orani"),
        "kaynakcasiz_eser_orani": round(sum(s["eser_kaynakcasiz"] for s in eserli) / max(1, sum(s["eser"] for s in eserli)), 3),
        "hatalar": [{"ad": s["ad"], "hata": s["hata"]} for s in satirlar if "hata" in s],
    }
    with open(os.path.join(KLASOR, f"toplu_kontrol_{zaman}.json"), "w", encoding="utf-8") as f:
        json.dump({"ozet": ozet, "satirlar": satirlar}, f, ensure_ascii=False, indent=2)
    print("\nÖZET")
    for k, v in ozet.items():
        if k != "hatalar":
            print(f"  {k:28} {v}")
    for h in ozet["hatalar"]:
        print(f"  HATA: {h['ad']}: {h['hata']}")
    print(f"\nDosyalar: veri/toplu_kontrol_{zaman}.csv ve .json")


if __name__ == "__main__":
    sys.exit(main())

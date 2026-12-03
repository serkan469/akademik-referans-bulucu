"""
Yapay Zekâ Analiz Modülü (ek kütüphane gerektirmez)

Bir akademisyenin kullandığı referansları, başlıklarına bakarak
kendiliğinden KONU KÜMELERİNE ayırır ve sayısal özet çıkarır.

Kullanılan yöntemler (raporda anlatılabilir):
  1. Metin ön işleme   : küçük harfe çevirme, kelimelere ayırma, etkisiz
                         kelimeleri (the, ve, bir...) atma
  2. TF-IDF            : her başlığı, kelimelerin "ne kadar ayırt edici"
                         olduğuna göre ağırlıklandırılmış bir sayı vektörüne çevirir
  3. K-Means kümeleme  : benzer vektörleri aynı gruba toplar (gözetimsiz öğrenme);
                         k-means++ ile başlangıç, kosinüs benzerliği ile ölçüm
  4. Siluet skoru      : 2..8 arası her küme sayısı denenir, en tutarlı
                         gruplamayı veren küme sayısı otomatik seçilir
  5. Benzerlik önerisi : her referans için aynı kümedeki en benzer kaynaklar
  6. Alan tahmini      : egit.py ile EĞİTİLMİŞ iki Naive Bayes modeli her kaynağın
                         ana bilim alanını (4 sınıf, güven eşikli) ve alt alanını
                         (26 sınıf) tahmin eder (denetimli öğrenme)

Sonuçlar deterministiktir (sabit rastgelelik tohumu): aynı veri -> aynı sonuç.
"""
import json
import math
import os
import random
import re
from collections import Counter, defaultdict
from datetime import date

TOHUM = 42  # sabit tohum: sonuçlar her çalıştırmada aynı çıksın

# --------------------------------------------------------------------------- #
#  1) METİN ÖN İŞLEME                                                          #
# --------------------------------------------------------------------------- #
ETKISIZ_KELIMELER = set("""
a about above across after again against all almost also although always am among an and another any are
around as at based be because been before being below between both but by can could did do does doing
done during each either else even ever every few for from further get gets given had has have having he her
here hers how however i if in into is it its itself just less like made make makes many may might more most
much must my new no nor not now of off often on once one only or other our out over own per same several she
should since so some such than that the their them then there these they this those through thus to too
toward towards under until up upon us use used uses using very via was we well were what when where whether
which while who whom whose why will with within without would yet you your
study studies analysis approach approaches case effect effects role based results review evidence model
models method methods research paper new towards novel using via role impact factors toward among
ve ile bir bu da de için ile olarak olan üzerine üzerinde ait göre arasındaki arasında ilişkin
bazı çok daha en gibi kadar ya veya hem ise ki mi ne sonra önce yeni örneği örnek etkisi etkileri
analizi analiz inceleme incelenmesi değerlendirilmesi değerlendirme çalışma çalışması üzerine yönelik
araştırma araştırması kullanımı kullanılması rolü sonuçları türkiye'de türkiye
""".split())

KELIME_DESENI = re.compile(r"[^\W\d_]{3,}", re.UNICODE)


TURKCE_HARFLER = set("çğıöşüÇĞİÖŞÜ")


def turkce_kucuk_harf(metin: str) -> str:
    """
    Küçük harfe çevirir. Başlık Türkçe ise (ç, ğ, ı, ö, ş, ü içeriyorsa)
    'I' -> 'ı' ve 'İ' -> 'i' kuralı uygulanır; İngilizce başlıkta 'I' -> 'i' kalır.
    """
    if TURKCE_HARFLER & set(metin):
        metin = metin.replace("İ", "i").replace("I", "ı")
    return metin.lower()


def kelimelere_ayir(metin: str) -> list:
    metin = turkce_kucuk_harf(metin or "")
    kelimeler = KELIME_DESENI.findall(metin)
    return [k for k in kelimeler if k not in ETKISIZ_KELIMELER]


def ozet_metni(ters_dizin) -> str:
    """
    OpenAlex özetleri telif nedeniyle "ters dizin" olarak verir:
    {"deep": [0], "learning": [1, 7], ...}  ->  "deep learning ..."
    Bu fonksiyon kelimeleri konumlarına göre dizip düz metne çevirir.
    """
    if not ters_dizin:
        return ""
    konumlar = [(i, kelime) for kelime, yerler in ters_dizin.items() for i in yerler]
    return " ".join(k for _, k in sorted(konumlar))


# --------------------------------------------------------------------------- #
#  2) TF-IDF VEKTÖRLERİ                                                        #
# --------------------------------------------------------------------------- #
def tfidf_vektorleri(belgeler: list, en_az_belge: int = 2, en_fazla_kelime: int = 40) -> tuple:
    """
    Her belgeyi {kelime: ağırlık} sözlüğü olarak döndürür (seyrek vektör).
    tf  = kelimenin belgedeki sıklığı / belgedeki kelime sayısı
    idf = log((1 + N) / (1 + kelimeyi içeren belge sayısı)) + 1
    Sadece en az 'en_az_belge' belgede geçen kelimeler kullanılır (gürültüyü azaltır).
    Vektörler birim uzunluğa (L2) normalize edilir.
    """
    tokenlar = [kelimelere_ayir(b) for b in belgeler]
    belge_sikligi = Counter()
    for t in tokenlar:
        belge_sikligi.update(set(t))
    N = len(belgeler)
    sozluk = {k for k, df in belge_sikligi.items() if df >= en_az_belge}
    idf = {k: math.log((1 + N) / (1 + belge_sikligi[k])) + 1 for k in sozluk}

    vektorler = []
    for t in tokenlar:
        t = [k for k in t if k in sozluk]
        if not t:
            vektorler.append({})
            continue
        sayim = Counter(t)
        v = {k: (c / len(t)) * idf[k] for k, c in sayim.items()}
        if en_fazla_kelime and len(v) > en_fazla_kelime:
            # Uzun özetlerde sadece en ayırt edici kelimeler tutulur (hız + gürültü azaltma)
            v = dict(sorted(v.items(), key=lambda kv: (-kv[1], kv[0]))[:en_fazla_kelime])
        uzunluk = math.sqrt(sum(x * x for x in v.values()))
        vektorler.append({k: x / uzunluk for k, x in v.items()})
    return vektorler, idf


def kosinus(a: dict, b: dict) -> float:
    """İki birim vektörün kosinüs benzerliği (0 = alakasız, 1 = aynı)."""
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(k, 0.0) for k, x in a.items())


def _ortalama(vektorler: list) -> dict:
    toplam = defaultdict(float)
    for v in vektorler:
        for k, x in v.items():
            toplam[k] += x
    uzunluk = math.sqrt(sum(x * x for x in toplam.values())) or 1.0
    return {k: x / uzunluk for k, x in toplam.items()}


# --------------------------------------------------------------------------- #
#  3) K-MEANS KÜMELEME (kosinüs benzerliği ile, "küresel k-means")            #
# --------------------------------------------------------------------------- #
def kmeans(vektorler: list, k: int, tekrar: int = 25, tohum: int = TOHUM) -> list:
    """(atama, amaç) döndürür: atama = her vektörün küme numarası, amaç = merkezlere toplam benzerlik."""
    rnd = random.Random(tohum)
    n = len(vektorler)

    # k-means++ başlangıcı: merkezleri birbirinden uzak seç
    merkezler = [vektorler[rnd.randrange(n)]]
    while len(merkezler) < k:
        uzakliklar = [1 - max(kosinus(v, m) for m in merkezler) for v in vektorler]
        toplam = sum(uzakliklar)
        if toplam <= 0:
            break
        esik, birikim = rnd.random() * toplam, 0.0
        for v, u in zip(vektorler, uzakliklar):
            birikim += u
            if birikim >= esik:
                merkezler.append(v)
                break

    atama = [0] * n
    for _ in range(tekrar):
        yeni = [max(range(len(merkezler)), key=lambda j: kosinus(v, merkezler[j])) for v in vektorler]
        if yeni == atama and _ > 0:
            break
        atama = yeni
        for j in range(len(merkezler)):
            uyeler = [vektorler[i] for i in range(n) if atama[i] == j]
            if uyeler:
                merkezler[j] = _ortalama(uyeler)
    # Amaç değeri: her kaynağın kendi küme merkezine benzerliklerinin toplamı (yüksek = iyi)
    amac = sum(kosinus(v, merkezler[atama[i]]) for i, v in enumerate(vektorler))
    return atama, amac


def kmeans_coklu(vektorler: list, k: int, baslangic: int = 3) -> list:
    """K-Means'i farklı rastgele başlangıçlarla birkaç kez çalıştırıp en iyi sonucu alır
    (tek başlangıç, şanssız bir başlangıç noktasına takılabilir)."""
    en_iyi = max((kmeans(vektorler, k, tohum=TOHUM + i) for i in range(baslangic)), key=lambda x: x[1])
    return en_iyi[0]


def siluet_skoru(vektorler: list, atama: list, ornek: int = 300, tohum: int = TOHUM) -> float:
    """
    Kümelemenin kalitesi (-1..1). Yüksek = kümeler kendi içinde benzer,
    birbirinden farklı. Hız için en fazla 'ornek' kadar nokta üzerinden hesaplanır.
    """
    idx = list(range(len(vektorler)))
    if len(idx) > ornek:
        idx = random.Random(tohum).sample(idx, ornek)
    kumeler = set(atama[i] for i in idx)
    if len(kumeler) < 2:
        return -1.0
    skorlar = []
    for i in idx:
        mesafe = defaultdict(list)
        for j in idx:
            if i != j:
                mesafe[atama[j]].append(1 - kosinus(vektorler[i], vektorler[j]))
        kendi = mesafe.get(atama[i])
        if not kendi:
            continue
        a = sum(kendi) / len(kendi)
        b = min(sum(m) / len(m) for c, m in mesafe.items() if c != atama[i] and m)
        skorlar.append((b - a) / max(a, b) if max(a, b) > 0 else 0)
    return sum(skorlar) / len(skorlar) if skorlar else -1.0


# --------------------------------------------------------------------------- #
#  4) ANA FONKSİYON: KONU KÜMELERİ                                            #
# --------------------------------------------------------------------------- #
def konu_kumeleri(referanslar: list, en_fazla_kume: int = 8) -> dict:
    """
    referanslar: [{'id', 'title', 'year', 'used_in', ...}, ...]
    Döndürür: kümeler, her referansın kümesi, benzer referanslar, seçilen k ve siluet.
    """
    # Kaynaklar sabit bir sıraya (OpenAlex kimliği) konur: girdi sırası sonucu değiştirmesin
    referanslar = sorted(referanslar, key=lambda r: r.get("id") or "")
    # Başlık + (varsa) özet kullanılır; özet, kısa başlıklara göre çok daha fazla bilgi taşır
    metinler = [r.get("_text") or r.get("title") or "" for r in referanslar]
    vektorler, _ = tfidf_vektorleri(metinler)

    dolu = [i for i, v in enumerate(vektorler) if v]
    sonuc = {
        "clusters": [],
        "assignment": {},
        "similar": {},
        "k": 0,
        "silhouette": None,
        "tried": [],
        "unclustered": len(referanslar) - len(dolu),
    }
    if len(dolu) < 6:
        return sonuc  # kümelemek için çok az veri

    vs = [vektorler[i] for i in dolu]
    en_iyi = None
    ust_sinir = max(2, min(en_fazla_kume, len(vs) // 8))  # her kümeye ortalama en az ~8 kaynak
    denemeler = {}
    for k in range(2, ust_sinir + 1):
        atama, _ = kmeans(vs, k)  # skor karşılaştırması için tek başlangıç yeterli
        skor = siluet_skoru(vs, atama)
        denemeler[k] = (atama, skor)
        sonuc["tried"].append({"k": k, "silhouette": round(skor, 4)})

    # Küme sayısı seçimi: siluet skorları birbirine çok yakınsa (fark < 0,02) en yüksek skoru
    # seçmek rastgele bir seçime dönüşür. Bu durumda yaygın kural k ≈ √(n/2) kullanılır.
    kural_k = max(2, min(ust_sinir, round(math.sqrt(len(vs) / 2))))
    en_iyi_k = max(denemeler, key=lambda k: (denemeler[k][1], -k))
    if denemeler[en_iyi_k][1] - denemeler[kural_k][1] >= 0.02:
        k, sonuc["k_secim"] = en_iyi_k, "siluet"
    else:
        k, sonuc["k_secim"] = kural_k, "kural"
    # Seçilen k için K-Means 3 farklı başlangıçla çalıştırılır, en iyi sonuç alınır
    atama = kmeans_coklu(vs, k)
    skor = siluet_skoru(vs, atama)
    sonuc["k"], sonuc["silhouette"] = k, round(skor, 4)

    # Kümeleri büyüklüğe göre sırala ve etiketle
    gruplar = defaultdict(list)
    for yer, kume in enumerate(atama):
        gruplar[kume].append(yer)
    sirali = sorted(gruplar.values(), key=lambda g: (-len(g), min(g)))

    # Genel merkez: tüm kaynakların ortalaması. Etiket olarak, kümede genele göre
    # en çok ÖNE ÇIKAN kelimeler seçilir (her kümede geçen "learning" gibi kelimeler elenir).
    genel = _ortalama(vs)
    for no, uyeler in enumerate(sirali):
        merkez = _ortalama([vs[u] for u in uyeler])
        ayirt = {k: x - 0.85 * genel.get(k, 0.0) for k, x in merkez.items()}
        anahtar = [k for k, _ in sorted(ayirt.items(), key=lambda kv: (-kv[1], kv[0]))[:5]]
        refler = [referanslar[dolu[u]] for u in uyeler]
        yillar = [r["year"] for r in refler if isinstance(r.get("year"), int)]
        temsilci = sorted(uyeler, key=lambda u: (-kosinus(vs[u], merkez), u))[:3]
        sonuc["clusters"].append({
            "no": no,
            "label": " · ".join(anahtar[:3]),
            "keywords": anahtar,
            "size": len(uyeler),
            "usage": sum(r.get("used_in", 1) or 1 for r in refler),
            "median_year": sorted(yillar)[len(yillar) // 2] if yillar else None,
            "examples": [referanslar[dolu[u]]["id"] for u in temsilci],
        })
        for u in uyeler:
            sonuc["assignment"][referanslar[dolu[u]]["id"]] = no

        # Benzer referans önerisi: aynı kümede en benzer 3 kaynak
        for u in uyeler:
            adaylar = sorted(
                ((kosinus(vs[u], vs[w]), w) for w in uyeler if w != u),
                key=lambda t: (-t[0], t[1]),
            )[:3]
            sonuc["similar"][referanslar[dolu[u]]["id"]] = [
                referanslar[dolu[w]]["id"] for s, w in adaylar if s > 0.15
            ]
    return sonuc


# --------------------------------------------------------------------------- #
#  5) SAYISAL ÖZET (istatistik)                                               #
# --------------------------------------------------------------------------- #
def _medyan(sayilar: list):
    if not sayilar:
        return None
    s = sorted(sayilar)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def istatistikler(referanslar: list, bugun: date = None) -> dict:
    bugun = bugun or date.today()
    yillar = [r["year"] for r in referanslar if isinstance(r.get("year"), int)]
    yaslar = [bugun.year - y for y in yillar if y <= bugun.year]
    n = len(referanslar) or 1

    yil_dagilimi = Counter(yillar)
    dergiler = Counter(r["journal"] for r in referanslar if r.get("journal"))
    yazarlar = Counter(
        a for r in referanslar for a in (r.get("authors") or []) if a and a != "et al."
    )
    turler = Counter(r.get("type") or "unknown" for r in referanslar)

    return {
        "count": len(referanslar),
        "year_histogram": sorted(yil_dagilimi.items()),
        "median_age": _medyan(yaslar),
        "mean_age": round(sum(yaslar) / len(yaslar), 1) if yaslar else None,
        "recent_share": round(sum(1 for a in yaslar if a <= 5) / len(yaslar), 3) if yaslar else None,
        "oa_share": round(sum(1 for r in referanslar if r.get("is_oa")) / n, 3),
        "top_journals": dergiler.most_common(8),
        "top_authors": yazarlar.most_common(8),
        "types": turler.most_common(),
    }


# --------------------------------------------------------------------------- #
#  6) EĞİTİLMİŞ MODELLER: BİLİM ALANI TAHMİNİ (egit.py ile eğitilir)         #
# --------------------------------------------------------------------------- #
class AlanModeli:
    """model/*.json dosyasındaki Naive Bayes modelini yükler ve kullanır."""

    def __init__(self, yol: str):
        with open(yol, encoding="utf-8") as f:
            m = json.load(f)
        self.siniflar = m["siniflar"]
        self.siniflar_tr = m["siniflar_tr"]
        self.log_onsel = [m["log_onsel"][s] for s in self.siniflar]
        self.log_olabilirlik = m["log_olabilirlik"]
        self.esik = m.get("guven_esigi")
        self.bilgi = m.get("egitim", {})
        if self.esik:
            self.bilgi["guven_esigi"] = self.esik

    def tahmin(self, metin: str) -> tuple:
        """(sınıf, Türkçe adı, olasılık) döndürür. Bilinen kelime yoksa (None, None, 0)."""
        kelimeler = [k for k in kelimelere_ayir(metin) if k in self.log_olabilirlik]
        if not kelimeler:
            return None, None, 0.0
        puan = self.log_onsel[:]
        for k in kelimeler:
            for i, x in enumerate(self.log_olabilirlik[k]):
                puan[i] += x
        en_buyuk = max(puan)
        us = [math.exp(p - en_buyuk) for p in puan]
        i = max(range(len(us)), key=us.__getitem__)
        sinif = self.siniflar[i]
        return sinif, self.siniflar_tr.get(sinif, sinif), us[i] / sum(us)


MODEL_KLASORU = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model")
_modeller = {}


# Eğitilmiş modellerin indirme adresi. Teslim klasörüne model dosyaları konmaz (hocanın kuralı);
# model/ klasörü boşsa uygulama ilk çalıştığında modelleri bu adresten indirir.
MODEL_INDIRME_ADRESI = os.environ.get(
    "MODEL_URL", "https://raw.githubusercontent.com/serkan469/akademik-referans-bulucu/main/model/")
MODEL_DOSYALARI = ["ana_alan_modeli.json", "alan_modeli.json", "egitim_raporu.json", "ag_modeli.json"]


def modelleri_indir(zorla: bool = False) -> list:
    """Eksik model dosyalarını indirme adresinden indirir. İndirilen dosya adlarını döndürür."""
    import urllib.request
    os.makedirs(MODEL_KLASORU, exist_ok=True)
    indirilen = []
    for dosya in MODEL_DOSYALARI:
        yol = os.path.join(MODEL_KLASORU, dosya)
        if os.path.exists(yol) and not zorla:
            continue
        try:
            print(f"Model indiriliyor: {dosya} ...", flush=True)
            with urllib.request.urlopen(MODEL_INDIRME_ADRESI + dosya, timeout=60) as yanit:
                veri = yanit.read()
            json.loads(veri)  # bozuk/eksik indirme diske yazılmasın
            with open(yol + ".tmp", "wb") as f:
                f.write(veri)
            os.replace(yol + ".tmp", yol)
            indirilen.append(dosya)
        except Exception as exc:
            print(f"[UYARI] {dosya} indirilemedi ({exc}). Bu dosyaya bağlı özellik (bilim alanı tahmini ya da ağ anomali tespiti) kapalı kalır.")
    return indirilen


def model_yukle(dosya: str):
    """Modeli bir kez yükler; dosya yoksa None döner (uygulama yine çalışır)."""
    if dosya not in _modeller:
        yol = os.path.join(MODEL_KLASORU, dosya)
        _modeller[dosya] = AlanModeli(yol) if os.path.exists(yol) else None
    return _modeller[dosya]


def alanlari_tahmin_et(referanslar: list):
    ana = model_yukle("ana_alan_modeli.json")
    alt = model_yukle("alan_modeli.json")
    if ana is None and alt is None:
        return None
    ana_sayac, alt_sayac = Counter(), Counter()
    uyum = {"ana": [0, 0], "alt": [0, 0]}  # [uyan, karşılaştırılan]
    for r in referanslar:
        metin = r.get("_text") or r.get("title") or ""
        if ana:
            sinif, ad, olas = ana.tahmin(metin)
            emin = sinif is not None and olas >= (ana.esik or 0)
            r["domain"] = ad if emin else "Belirsiz"
            r["domain_en"] = sinif if emin else "Uncertain"
            r["domain_conf"] = round(olas, 3)
            ana_sayac[r["domain"]] += 1
            if emin and r.get("_oa_domain"):
                uyum["ana"][1] += 1
                uyum["ana"][0] += int(r["_oa_domain"] == sinif)
        if alt:
            sinif, ad, olas = alt.tahmin(metin)
            r["field"] = ad
            r["field_en"] = sinif
            r["field_conf"] = round(olas, 3)
            if sinif:
                alt_sayac[ad] += 1
                if r.get("_oa_field"):
                    uyum["alt"][1] += 1
                    uyum["alt"][0] += int(r["_oa_field"] == sinif)
    oran = lambda u: round(u[0] / u[1], 3) if u[1] else None
    return {
        "domains": ana_sayac.most_common(),
        "distribution": alt_sayac.most_common(),
        "classified": len(referanslar),
        "domain_agreement": oran(uyum["ana"]), "domain_compared": uyum["ana"][1],
        "agreement": oran(uyum["alt"]), "compared": uyum["alt"][1],
        # Türkçe ad -> İngilizce ad (arayüzün EN modu için)
        "names_en": {**({v: k for k, v in ana.siniflar_tr.items()} if ana else {}),
                     **({v: k for k, v in alt.siniflar_tr.items()} if alt else {}), "Belirsiz": "Uncertain"},
        "domain_model": ana.bilgi if ana else None,
        "model": alt.bilgi if alt else None,
    }


def analiz_et(referanslar: list) -> dict:
    sonuc = {
        "stats": istatistikler(referanslar),
        "topics": konu_kumeleri(referanslar),
        "fields": alanlari_tahmin_et(referanslar),
    }
    for r in referanslar:  # iç alanları tarayıcıya göndermeye gerek yok
        r.pop("_text", None)
        r.pop("_oa_field", None)
        r.pop("_oa_domain", None)
    return sonuc

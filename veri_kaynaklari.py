"""
ÇOK KAYNAKLI VERİ BİRLEŞTİRME
=============================
Bir akademisyenin yayınlarının kaynakçalarını üç kaynaktan toplar ve TEK TİP
kayıtlara dönüştürür:

  1. OpenAlex          : ana kaynak. Kaynakçadaki eserleri kendi kimlikleriyle (W...) verir,
                         ama kendi veri tabanında eşleştiremediği kaynakları listeye almaz.
  2. Crossref          : yayıncıların bildirdiği kaynakça. DergiPark dahil birçok dergi buraya
                         bildirir; OpenAlex'in atladığı kaynakları tamamlar.
  3. Semantic Scholar  : YEDEK kaynak. Sadece ilk iki kaynakta kaynakçası bulunamayan yayınlar
                         için sorulur (anahtarsız kullanımda yavaş olduğu için).

Yapay zekânın "kafasının karışmaması" için kurallar:
  * EŞLEŞTİRME   : Bir kaynak DOI'si ile tanınır; Crossref/Semantic Scholar'dan gelen DOI'ler
                   OpenAlex'te aranır ve OpenAlex kimliğine çevrilir. Böylece aynı eser hangi
                   kaynaktan gelirse gelsin TEK kayıt olur, iki kez sayılmaz.
  * TEK TİP KAYIT: Eşleşen her kaynağın başlık, yıl, özet, dergi gibi bilgileri tek bir yerden
                   (OpenAlex) alınır. Yapay zekâ her zaman aynı yapıdaki veriyi görür.
  * DOĞRULANAMAYAN: DOI'si olmayan ya da OpenAlex'te bulunamayan kaynaklar (sadece düz metin)
                   ayrı tutulur; listede gösterilir ama istatistiklere ve yapay zekâya girmez.
  * KÖKEN BİLGİSİ: Her kaynağın hangi veri kaynaklarında geçtiği kaydedilir (OA, CR, S2).
"""
import re
import time
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

CROSSREF = "https://api.crossref.org/works/"
S2 = "https://api.semanticscholar.org/graph/v1/paper/DOI:"
KAYNAK_ADLARI = {"OA": "OpenAlex", "CR": "Crossref", "S2": "Semantic Scholar"}


def doi_temizle(doi: str) -> str:
    d = (doi or "").strip().lower()
    for on in ("https://doi.org/", "http://doi.org/", "http://dx.doi.org/", "doi:"):
        if d.startswith(on):
            d = d[len(on):]
    return d.rstrip(".")


def metinden_doi(metin: str) -> str:
    """Düz metin künyenin içinde yazılmış DOI'yi bulur (ör. 'https://doi.org/10.25609/sure.v3.2490')."""
    m = re.search(r"\b10\.\d{4,9}/[^\s\"<>]+", metin or "")
    return doi_temizle(m.group(0).rstrip(".,;)")) if m else ""


def metin_anahtari(metin: str) -> str:
    """Doğrulanamayan kaynakları kendi aralarında eşleştirmek için sadeleştirilmiş metin."""
    m = unicodedata.normalize("NFKD", (metin or "").lower())
    m = "".join(c for c in m if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9ığüşöç]+", " ", m).strip()[:160]


_ONBELLEK = {}  # aynı yayın tekrar sorulursa ağa çıkmadan cevap ver (uygulama açık kaldıkça)


def _onbellekli(anahtar, fonk):
    if anahtar not in _ONBELLEK:
        _ONBELLEK[anahtar] = fonk()
    return _ONBELLEK[anahtar]


def _crossref_kaynakca(client, doi: str) -> dict:
    return _onbellekli(("CR", doi), lambda: _crossref_getir(client, doi))


def _crossref_getir(client, doi: str) -> dict:
    veri = client.istek(CROSSREF + quote(doi), None, "crossref", "yayının kaynakçası", bulunamazsa_none=True)
    if not veri:
        return {"bulundu": False, "kayitlar": [], "bildirilen": 0}
    m = veri.get("message", {})
    kayitlar = []
    for r in m.get("reference") or []:
        metin = r.get("unstructured") or " ".join(
            str(x) for x in (r.get("author"), r.get("year"), r.get("article-title") or r.get("volume-title"),
                             r.get("journal-title")) if x)
        yil = None
        if str(r.get("year", "")).strip()[:4].isdigit():
            yil = int(str(r["year"]).strip()[:4])
        doi = doi_temizle(r.get("DOI")) or metinden_doi(metin)
        kayitlar.append({"doi": doi, "metin": metin.strip(), "yil": yil})
    return {"bulundu": True, "kayitlar": kayitlar, "bildirilen": m.get("reference-count", len(kayitlar))}


def _s2_kaynakca(client, doi: str) -> dict:
    return _onbellekli(("S2", doi), lambda: _s2_getir(client, doi))


def _s2_getir(client, doi: str) -> dict:
    veri = client.istek(S2 + quote(doi) + "/references", {"fields": "externalIds,title,year", "limit": 1000},
                        "semanticscholar", "yayının kaynakçası (yedek)", bulunamazsa_none=True)
    if not veri:
        return {"bulundu": False, "kayitlar": [], "bildirilen": 0}
    kayitlar = []
    for r in veri.get("data") or []:
        p = r.get("citedPaper") or {}
        kayitlar.append({"doi": doi_temizle((p.get("externalIds") or {}).get("DOI")),
                         "metin": p.get("title") or "", "yil": p.get("year")})
    return {"bulundu": True, "kayitlar": kayitlar, "bildirilen": len(kayitlar)}


def birlestir(client, works: list, crossref: bool = True, semantic_scholar: bool = True) -> dict:
    """
    works: OpenAlex'ten gelen yayınlar (referenced_works ve doi alanlarıyla).
    Döndürür:
      usage       : {OpenAlex kimliği: kaç yayında kaynak gösterildiği}
      koken       : {OpenAlex kimliği: {"OA", "CR", "S2"}}
      dogrulanamayan : [{metin, yil, doi, kaynaklar, kullanim}]
      kalite      : kaynak bazında istatistikler
      eser_ref    : {yayın kimliği: o yayının birleşik kaynak sayısı}
    """
    kayit = getattr(client._yerel, "kayit", None)  # paralel iş parçacıkları da aynı ağ kaydına yazsın
    eser_kaynaklari = {}  # yayın kimliği -> {"OA": set(id), "CR": [...], "S2": [...]}

    for w in works:
        wid = (w.get("id") or "").replace("https://openalex.org/", "")
        eser_kaynaklari[wid] = {
            "doi": doi_temizle(w.get("doi")),
            "OA": {r.replace("https://openalex.org/", "") for r in (w.get("referenced_works") or [])},
            "CR": None, "S2": None,
        }

    # --- 2) Crossref: DOI'si olan her yayın için (4 paralel istek)
    if crossref:
        def cr_getir(wid):
            client._yerel.kayit = kayit
            doi = eser_kaynaklari[wid]["doi"]
            try:
                eser_kaynaklari[wid]["CR"] = _crossref_kaynakca(client, doi)
            except Exception as exc:
                eser_kaynaklari[wid]["CR"] = {"bulundu": False, "kayitlar": [], "bildirilen": 0, "hata": str(exc)[:80]}
        hedef = [wid for wid, e in eser_kaynaklari.items() if e["doi"]]
        with ThreadPoolExecutor(max_workers=6) as havuz:
            list(havuz.map(cr_getir, hedef))
        client._yerel.kayit = kayit

    # --- 3) Semantic Scholar: sadece kaynakçası hâlâ boş olan yayınlar (yedek, sıralı ve yavaş)
    if semantic_scholar:
        for wid, e in eser_kaynaklari.items():
            cr_bos = not e["CR"] or not e["CR"]["kayitlar"]
            if e["doi"] and not e["OA"] and cr_bos:
                try:
                    e["S2"] = _s2_kaynakca(client, e["doi"])
                except Exception as exc:
                    e["S2"] = {"bulundu": False, "kayitlar": [], "bildirilen": 0, "hata": str(exc)[:80]}
                time.sleep(1.0)  # Semantic Scholar anahtarsız: saniyede ~1 istek

    # --- 4) DOI -> OpenAlex kimliği eşleştirmesi (tek toplu sorgu)
    dis_doiler = {r["doi"] for e in eser_kaynaklari.values() for k in ("CR", "S2") if e[k]
                  for r in e[k]["kayitlar"] if r["doi"]}
    eslesme = client.get_works_by_dois(list(dis_doiler)) if dis_doiler else {}

    # --- 5) Her yayın için birleşik kaynakça (aynı eser bir yayında bir kez sayılır)
    usage, koken = Counter(), defaultdict(set)
    yil_celiskisi, yil_karsilastirilan = 0, 0
    dogrulanamayan = {}
    eser_ref = {}
    for wid, e in eser_kaynaklari.items():
        birlesik = set(e["OA"])
        for r in e["OA"]:
            koken[r].add("OA")
        for k in ("CR", "S2"):
            if not e[k]:
                continue
            for r in e[k]["kayitlar"]:
                hedef = eslesme.get(r["doi"]) if r["doi"] else None
                if hedef:
                    birlesik.add(hedef["id"])
                    koken[hedef["id"]].add(k)
                    if r.get("yil") and hedef.get("yil"):
                        yil_karsilastirilan += 1
                        yil_celiskisi += int(abs(r["yil"] - hedef["yil"]) > 1)
                elif r["metin"]:
                    anahtar = r["doi"] or metin_anahtari(r["metin"])
                    d = dogrulanamayan.setdefault(anahtar, {"metin": r["metin"], "yil": r.get("yil"), "doi": r["doi"],
                                                            "kaynaklar": set(), "eserler": set()})
                    d["kaynaklar"].add(k)
                    d["eserler"].add(wid)
        usage.update(birlesik)
        eser_ref[wid] = len(birlesik)
        e["birlesik"] = birlesik

    # --- 6) Kalite istatistikleri
    def kaynak_ozeti(k):
        sorulan = [e for e in eser_kaynaklari.values() if (k == "OA") or e[k] is not None]
        if k == "OA":
            return {"sorulan": len(eser_kaynaklari), "kaynakcali": sum(1 for e in eser_kaynaklari.values() if e["OA"]),
                    "kayit": sum(len(e["OA"]) for e in eser_kaynaklari.values())}
        return {"sorulan": len(sorulan), "kaynakcali": sum(1 for e in sorulan if e[k]["kayitlar"]),
                "kayit": sum(len(e[k]["kayitlar"]) for e in sorulan),
                "doili": sum(1 for e in sorulan for r in e[k]["kayitlar"] if r["doi"]),
                "hata": sum(1 for e in sorulan if e[k].get("hata"))}

    kombinasyon = Counter("+".join(s for s in ("OA", "CR", "S2") if s in koken[i]) for i in usage)
    kalite = {
        "kaynaklar": {k: kaynak_ozeti(k) for k in ("OA", "CR", "S2") if k == "OA" or (k == "CR" and crossref) or (k == "S2" and semantic_scholar)},
        "kombinasyon": kombinasyon.most_common(),
        "sadece_openalex": sum(1 for i in usage if "OA" in koken[i]),
        "birlesik": len(usage),
        "eklenen": sum(1 for i in usage if "OA" not in koken[i]),
        "dogrulanamayan": len(dogrulanamayan),
        "doi_eslesen": len(eslesme), "doi_sorulan": len(dis_doiler),
        "yil_celiskisi": yil_celiskisi, "yil_karsilastirilan": yil_karsilastirilan,
        "kaynaksiz_eser": sum(1 for v in eser_ref.values() if v == 0),
    }
    liste = sorted(
        ({"metin": d["metin"][:400], "yil": d["yil"], "doi": d["doi"], "kaynaklar": sorted(d["kaynaklar"]),
          "kullanim": len(d["eserler"]), "eserler": d["eserler"]} for d in dogrulanamayan.values()),
        key=lambda x: (-x["kullanim"], x["metin"]))
    return {"usage": usage, "koken": koken, "dogrulanamayan": liste, "kalite": kalite, "eser_ref": eser_ref,
            "eser_kume": {wid: e["birlesik"] for wid, e in eser_kaynaklari.items()}}


# --------------------------------------------------------------------------- #
#  DOĞRULANAMAYAN (düz metin) KAYNAKLARI ÇÖZME                                #
# --------------------------------------------------------------------------- #
def _kelimeler(metin: str) -> set:
    return {k for k in metin_anahtari(metin).split() if len(k) > 2}


def baslik_tahmini(metin: str) -> str:
    """
    Düz metin künyeden başlığı ayıklar. APA biçimi: 'Yazar, A. (2021). Başlık. Dergi, ...'
    Yıldan sonraki ilk cümle başlık kabul edilir; bulunamazsa metnin tamamı döner.
    """
    metin = re.split(r"\s(?:https?://|doi:|available|erişim|retrieved)|\((?:doktora|yüksek lisans|master|phd)[^)]*\)|\s(?:içinde|in:)\s",
                     metin, maxsplit=1, flags=re.IGNORECASE)[0]
    m = re.search(r"\(?\b(19|20)\d{2}[a-z]?\)?[.,:]?\s+(.+)", metin)
    if m:
        kalan = m.group(2)
        # Başlık, büyük harfle başlayan bir sonraki cümleye (dergi adı) kadar sürer;
        # "vs. internet" gibi küçük harfle devam eden kısaltmalarda kesilmez
        bas = re.split(r"[.?!]\s+(?=[A-ZÇĞİÖŞÜ])", kalan, maxsplit=1)[0]
        if len(bas) >= 15:
            return bas.strip(" .")
    return metin


def _baslik_eslesir(baslik: str, metin: str, yil_b, yil_m) -> bool:
    """Bir başlık, düz metin kaynak kaydının içinde geçiyor mu? (yıl da ±1 tutmalı)"""
    b, m = metin_anahtari(baslik), metin_anahtari(metin)
    if len(b) < 20:
        return False
    if yil_b and yil_m and abs(int(yil_b) - int(yil_m)) > 1:
        return False
    if b in m:
        return True
    kb, km = _kelimeler(baslik), _kelimeler(metin)
    return bool(kb) and len(kb & km) / len(kb) >= 0.85


def dogrulanamayanlari_coz(client, birlesim: dict, referanslar: list, arama_limiti: int = 15) -> list:
    """
    Düz metin kaynakları iki aşamada OpenAlex kayıtlarına bağlar:
      1) Zaten bilinen kaynakların başlıklarıyla karşılaştırma (ek istek yok) -> tekrarları önler
      2) Kalanlardan en çok kullanılan 'arama_limiti' tanesini OpenAlex'te başlıkla arama
    Eşleşenler birleşik sayıma eklenir (aynı yayında zaten varsa tekrar sayılmaz).
    Yeni bulunan kaynakların OpenAlex kimliklerini döndürür (ayrıntıları çekilmek üzere).
    """
    usage, koken, kumeler = birlesim["usage"], birlesim["koken"], birlesim["eser_kume"]
    bilinen = [(r["id"], r.get("title") or "", r.get("year")) for r in referanslar]
    kalan, yeni_idler = [], set()
    sayac = {"bilinenle": 0, "aramayla": 0}

    def bagla(d, oa_id, kaynak_turu):
        for wid in d["eserler"]:
            if oa_id not in kumeler[wid]:
                kumeler[wid].add(oa_id)
                usage[oa_id] += 1
                birlesim["eser_ref"][wid] = len(kumeler[wid])
        for k in d["kaynaklar"]:
            koken[oa_id].add(k)
        sayac[kaynak_turu] += 1

    for d in birlesim["dogrulanamayan"]:
        hedef = next((i for i, t, y in bilinen if _baslik_eslesir(t, d["metin"], y, d["yil"])), None)
        if hedef:
            bagla(d, hedef, "bilinenle")
        else:
            kalan.append(d)

    adaylar = [d for d in kalan if len(metin_anahtari(d["metin"])) >= 25][:arama_limiti]
    kayit = getattr(client._yerel, "kayit", None)

    def ara(d):
        client._yerel.kayit = kayit
        try:
            veri = client._get("works", {"search": baslik_tahmini(d["metin"])[:200], "per_page": 3,
                                         "select": "id,title,publication_year"})
        except Exception:
            return d, None
        for w in veri.get("results", []):
            if _baslik_eslesir(w.get("title") or "", d["metin"], w.get("publication_year"), d["yil"]):
                return d, w["id"].replace("https://openalex.org/", "")
        return d, None

    with ThreadPoolExecutor(max_workers=4) as havuz:
        sonuclar = list(havuz.map(ara, adaylar))
    client._yerel.kayit = kayit
    cozulen = set()
    for d, oa_id in sonuclar:
        if oa_id:
            if oa_id not in usage:
                yeni_idler.add(oa_id)
            bagla(d, oa_id, "aramayla")
            cozulen.add(id(d))

    birlesim["dogrulanamayan"] = [d for d in kalan if id(d) not in cozulen]
    q = birlesim["kalite"]
    q.update({
        "metinle_eslesen": sayac["bilinenle"], "aramayla_eslesen": sayac["aramayla"],
        "aranan": len(adaylar), "dogrulanamayan": len(birlesim["dogrulanamayan"]),
        "birlesik": len(usage), "eklenen": sum(1 for i in usage if "OA" not in koken[i]),
        "kombinasyon": Counter("+".join(s for s in ("OA", "CR", "S2") if s in koken[i]) for i in usage).most_common(),
    })
    for d in birlesim["dogrulanamayan"]:
        d.pop("eserler", None)
    return sorted(yeni_idler)


# --------------------------------------------------------------------------- #
#  AYNI ESERİN BİRDEN FAZLA KAYDI (OpenAlex'teki çift kayıtlar)               #
# --------------------------------------------------------------------------- #
def tekrarlari_birlestir(birlesim: dict, referanslar: list) -> list:
    """
    OpenAlex bazen aynı makaleyi farklı DOI'lerle iki ayrı kayıt olarak tutar.
    Başlığı (sadeleştirilmiş), yılı ve dergisi aynı olan kayıtlar tek kayıtta birleştirilir:
    en çok veri kaynağında geçen / DOI'si olan kayıt korunur, diğerleri ona bağlanır.
    Aynı yayın iki kaydı da kaynak gösterdiyse kaynak bir kez sayılır.
    """
    gruplar = {}
    for r in referanslar:
        anahtar = metin_anahtari(r.get("title"))
        if len(anahtar) < 20:
            continue  # "Introduction" gibi kısa/genel başlıklar birleştirilmez
        gruplar.setdefault((anahtar, r.get("year"), metin_anahtari(r.get("journal"))), []).append(r)

    usage, koken, kumeler = birlesim["usage"], birlesim["koken"], birlesim["eser_kume"]
    silinen = set()
    for grup in gruplar.values():
        if len(grup) < 2:
            continue
        grup.sort(key=lambda r: (-len(koken.get(r["id"], ())), not r.get("doi"), r["id"]))
        ana, digerleri = grup[0], grup[1:]
        for d in digerleri:
            silinen.add(d["id"])
            koken[ana["id"]] |= koken.pop(d["id"], set())
            for wid, kume in kumeler.items():
                if d["id"] in kume:
                    kume.discard(d["id"])
                    kume.add(ana["id"])
                    birlesim["eser_ref"][wid] = len(kume)
    if silinen:
        usage.clear()
        for kume in kumeler.values():
            usage.update(kume)
    birlesim["kalite"]["cift_kayit_birlestirilen"] = len(silinen)
    birlesim["kalite"]["birlesik"] = len(usage)
    return [r for r in referanslar if r["id"] not in silinen]

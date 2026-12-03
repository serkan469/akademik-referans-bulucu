"""
OpenAlex API İstemcisi
Akademisyenlerin son 1 yılda kullandığı referansları getirir.
"""
import gzip
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import requests

from yz_analiz import ozet_metni

BASE_URL = "https://api.openalex.org"
OPENALEX_PREFIX = "https://openalex.org/"


def _kisa(metin: str, n: int) -> str:
    metin = (metin or "").strip()
    return metin if len(metin) <= n else metin[:n].rsplit(" ", 1)[0] + "…"


def clean_id(value: str) -> str:
    """'https://openalex.org/A123' -> 'A123'"""
    return (value or "").replace(OPENALEX_PREFIX, "").strip()


class KotaDoldu(Exception):
    """OpenAlex günlük istek kotası bitti."""


class OpenAlexClient:
    def __init__(self, mailto: str = "", api_key: str = "", timeout: int = 20, max_retries: int = 3):
        self.base_url = BASE_URL
        self.mailto = (mailto or "").strip()
        self.api_key = (api_key or "").strip()
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = requests.Session()
        agent = "AkademikReferansBulucu/1.1"
        if self.mailto:
            agent += f" (mailto:{self.mailto})"
        self.session.headers.update({"User-Agent": agent, "Accept-Encoding": "gzip"})
        self._yerel = threading.local()

    # ------------------------------------------------------------------ #
    #  TEMEL İSTEK (hata durumunda tekrar dener)                          #
    # ------------------------------------------------------------------ #
    # ------------------------------------------------------------------ #
    #  AĞ TRAFİĞİ KAYDI: her isteğin süresi, boyutu ve durumu              #
    # ------------------------------------------------------------------ #
    def log_baslat(self):
        """Bu iş parçacığında (tarayıcıdan gelen tek bir istek) ağ kaydını başlatır."""
        self._yerel.kayit = []

    def log_al(self) -> list:
        kayit = getattr(self._yerel, "kayit", None) or []
        self._yerel.kayit = None
        return kayit

    def _kaydet(self, satir: dict):
        kayit = getattr(self._yerel, "kayit", None)
        if kayit is not None:
            kayit.append(satir)

    @staticmethod
    def _aciklama(endpoint: str, params: dict) -> str:
        f = params.get("filter", "")
        if f.startswith("openalex:"):
            return f"referans ayrıntıları ({f.count('|') + 1} kayıt)"
        if "authorships.author.id" in f:
            return "yazarın eserleri" + (f", sayfa {params['page']}" if params.get("page", 1) != 1 else "")
        if endpoint == "authors":
            return "yazar arama"
        if endpoint == "institutions":
            return "kurum listesi"
        if f.startswith("doi:"):
            return f"DOI eşleştirme ({f.count('|') + 1} DOI)"
        return endpoint

    def _get(self, endpoint: str, params: dict = None) -> dict:
        params = dict(params or {})
        if self.mailto:
            params["mailto"] = self.mailto
        if self.api_key:
            params["api_key"] = self.api_key
        return self.istek(f"{self.base_url}/{endpoint}", params, endpoint, self._aciklama(endpoint, params))

    def istek(self, url: str, params: dict = None, etiket: str = "", aciklama: str = "",
              bulunamazsa_none: bool = False, deneme: int = None):
        """
        Herhangi bir JSON API'ye (OpenAlex, Crossref, Semantic Scholar) GET isteği atar.
        Her denemenin süresi ve boyutu ağ kaydına yazılır; 429/5xx'te bekleyip tekrar dener.
        bulunamazsa_none=True ise 404 yanıtında hata yerine None döner.
        """
        params = dict(params or {})
        last_exc = None
        for attempt in range(deneme or self.max_retries):
            t0 = time.perf_counter()
            try:
                # stream=True: gövdeyi ham (sıkıştırılmış) haliyle okuyup ağdan gelen
                # gerçek bayt sayısını ölçebilmek için
                resp = self.session.get(url, params=params, timeout=self.timeout, stream=True)
                t_ilk = time.perf_counter()
                ham = resp.raw.read(decode_content=False)
                t_son = time.perf_counter()
                kodlama = (resp.headers.get("Content-Encoding") or "").lower()
                govde = gzip.decompress(ham) if kodlama == "gzip" and ham[:2] == b"\x1f\x8b" else ham
                self._kaydet({
                    "endpoint": etiket, "aciklama": aciklama,
                    "durum": resp.status_code, "deneme": attempt + 1,
                    "ttfb_ms": round((t_ilk - t0) * 1000, 1), "toplam_ms": round((t_son - t0) * 1000, 1),
                    "aktarilan_bayt": len(ham), "acilmis_bayt": len(govde), "kodlama": kodlama or "yok",
                })
                if resp.status_code == 404 and bulunamazsa_none:
                    return None
                # Günlük kota bittiyse (OpenAlex: anahtarsız 1000 kredi/gün) beklemenin anlamı yok
                if (resp.status_code == 429 and "openalex" in url
                        and resp.headers.get("X-RateLimit-Remaining", "").strip() in ("0", "0.0")):
                    raise KotaDoldu(
                        "OpenAlex günlük kullanım kotası doldu (anahtarsız kullanımda günde 1000 istek). "
                        "Kota OpenAlex'in bildirdiği süre sonunda yenilenir"
                        + (f" (yaklaşık {int(resp.headers.get('X-RateLimit-Reset', '0') or 0) // 3600} saat)"
                           if (resp.headers.get("X-RateLimit-Reset") or "").isdigit() else "")
                        + ". Daha yüksek kota için OPENALEX_API_KEY ortam değişkenine ücretsiz bir API anahtarı yazılabilir.")
                # 429 = çok fazla istek, 5xx = sunucu hatası -> bekleyip tekrar dene
                if resp.status_code == 429 or resp.status_code >= 500:
                    wait = float(resp.headers.get("Retry-After", 1 + attempt * 2))
                    last_exc = requests.HTTPError(f"HTTP {resp.status_code}", response=resp)
                    time.sleep(min(wait, 10))
                    continue
                resp.raise_for_status()
                return json.loads(govde)
            except (requests.ConnectionError, requests.Timeout) as exc:
                self._kaydet({"endpoint": etiket, "aciklama": aciklama, "durum": 0, "deneme": attempt + 1,
                              "hata": type(exc).__name__, "toplam_ms": round((time.perf_counter() - t0) * 1000, 1),
                              "aktarilan_bayt": 0, "acilmis_bayt": 0})
                last_exc = exc
                time.sleep(1 + attempt * 2)
        raise last_exc or RuntimeError(f"{etiket} isteği başarısız")

    def _paralel(self, parcalar: list, parametre, is_parcacigi: int = 4) -> list:
        """Toplu sorgu parçalarını aynı anda en fazla 4 istekle gönderir (sırayla beklemek yerine)."""
        if len(parcalar) <= 1:
            return [w for p in parcalar for w in self._parcali_sorgu(p, parametre)]
        kayit = getattr(self._yerel, "kayit", None)

        def calis(parca):
            self._yerel.kayit = kayit  # ağ kaydı paralel isteklerde de tutulsun
            return self._parcali_sorgu(parca, parametre)

        with ThreadPoolExecutor(max_workers=is_parcacigi) as havuz:
            sonuclar = list(havuz.map(calis, parcalar))
        self._yerel.kayit = kayit
        return [w for s in sonuclar for w in s]

    def _parcali_sorgu(self, liste: list, parametre) -> list:
        """
        Toplu sorguyu dener; başarısız olursa (ör. listede OpenAlex'in kabul etmediği tek bir
        bozuk DOI varsa) listeyi ikiye bölüp tekrar dener. Böylece tek hatalı kayıt yüzünden
        50 kaydın hepsi kaybolmaz; sadece bozuk olan atlanır.
        """
        try:
            return self._get("works", parametre(liste)).get("results", [])
        except requests.HTTPError as exc:
            durum = getattr(exc.response, "status_code", None)
            if durum not in (400, 414) or len(liste) == 1:
                print(f"[UYARI] Toplu sorgu başarısız ({len(liste)} kayıt): {exc}")
                return []
            orta = len(liste) // 2
            return self._parcali_sorgu(liste[:orta], parametre) + self._parcali_sorgu(liste[orta:], parametre)
        except KotaDoldu:
            raise  # kota bittiyse sessizce eksik sonuç döndürmek yerine kullanıcıya bildirilir
        except Exception as exc:
            print(f"[UYARI] Toplu sorgu başarısız ({len(liste)} kayıt): {exc}")
            return []

    def get_works_by_dois(self, dois: list, chunk_size: int = 100) -> dict:
        """DOI listesini OpenAlex kimliklerine çevirir: {doi(küçük harf): 'W123'} (4 paralel istek)."""
        temiz = sorted({d.lower() for d in dois if d and "|" not in d and "," not in d and len(d) < 200})
        parcalar = [temiz[i: i + chunk_size] for i in range(0, len(temiz), chunk_size)]
        sonuc = {}
        for w in self._paralel(parcalar, lambda c: {"filter": "doi:" + "|".join(c), "per_page": chunk_size,
                                                    "select": "id,doi,publication_year"}):
            d = (w.get("doi") or "").lower().replace("https://doi.org/", "")
            if d:
                sonuc[d] = {"id": clean_id(w.get("id")), "yil": w.get("publication_year")}
        return sonuc

    def _get_all(self, endpoint: str, params: dict, max_items: int) -> list:
        """
        Sayfa sayfa gezerek max_items'a kadar tüm sonuçları toplar.
        (page= ile sayfalama API anahtarı gerektirmez; cursor= gerektirir.)
        """
        params = dict(params)
        per_page = 200
        params["per_page"] = per_page
        results = []
        page_no = 1
        while len(results) < max_items:
            params["page"] = page_no
            data = self._get(endpoint, params)
            page = data.get("results", [])
            results.extend(page)
            total = (data.get("meta") or {}).get("count") or 0
            if len(page) < per_page or len(results) >= total:
                break
            page_no += 1
        return results[:max_items]

    # ------------------------------------------------------------------ #
    #  YAZAR ARAMA                                                         #
    # ------------------------------------------------------------------ #
    def search_authors(self, name: str, institution_id: str = "", country: str = "") -> list:
        """
        İsme göre yazar arar. Ülke ve kurum filtresi doğrudan OpenAlex'e gönderilir,
        böylece ilk sayfada görünmeyen yazarlar da bulunur.
        """
        filters = []
        if country:
            filters.append(f"affiliations.institution.country_code:{country.upper()}")
        if institution_id:
            kurumlar = "|".join(clean_id(i) for i in institution_id.split("|") if i.strip())
            filters.append(f"affiliations.institution.id:{kurumlar}")

        params = {
            "search": name,
            "per_page": 50,
            "select": "id,display_name,works_count,cited_by_count,last_known_institutions,orcid",
        }
        orcid = orcid_bul(name)
        if orcid:
            # ORCID girildiyse isim araması yerine doğrudan ORCID filtresi kullanılır
            del params["search"]
            filters.append(f"orcid:https://orcid.org/{orcid}")
        if filters:
            params["filter"] = ",".join(filters)

        data = self._get("authors", params)
        return [self._format_author(a) for a in data.get("results", [])]

    # ------------------------------------------------------------------ #
    #  KURUMLAR                                                            #
    # ------------------------------------------------------------------ #
    def get_institutions_by_country(self, country_code: str, max_items: int = 1000) -> list:
        """Ülkedeki kurumları works_count'a göre sıralı getirir (sayfalama ile)."""
        params = {
            "filter": f"country_code:{country_code.upper()}",
            "sort": "works_count:desc",
            "select": "id,display_name,geo,works_count",
        }
        raw = self._get_all("institutions", params, max_items=max_items)
        institutions = []
        for inst in raw:
            geo = inst.get("geo") or {}
            # geo.region = il/eyalet adı (Istanbul, Ankara...)
            # geo.city   = ilçe/semt adı (Büyükçekmece, Tarsus...)
            city = geo.get("region") or geo.get("city") or "Diğer"
            institutions.append({
                "id": clean_id(inst.get("id")),
                "name": inst.get("display_name", ""),
                "city": city,
                "works_count": inst.get("works_count", 0),
            })
        return institutions

    def _format_author(self, raw: dict) -> dict:
        insts = raw.get("last_known_institutions") or []
        inst_names = [i.get("display_name", "") for i in insts if i.get("display_name")]
        country = (insts[0].get("country_code") or "") if insts else ""
        return {
            "id": clean_id(raw.get("id")),
            "name": raw.get("display_name", ""),
            "works_count": raw.get("works_count", 0),
            "cited_by_count": raw.get("cited_by_count", 0),
            "institution": ", ".join(inst_names) if inst_names else "—",
            "country": country,
            "orcid": raw.get("orcid") or "",
        }

    # ------------------------------------------------------------------ #
    #  YAZARIN ESERLERİ                                                    #
    # ------------------------------------------------------------------ #
    @staticmethod
    def _author_filter(author_id: str) -> str:
        """
        "A1" veya "A1,A2" -> "A1|A2". OpenAlex bazen aynı kişiyi birden fazla
        profile böler; birden çok kimlik verilirse eserler birlikte getirilir
        ("|" = VEYA, aynı eser iki kez gelmez).
        """
        ids = []
        for parca in (author_id or "").split(","):
            aid = clean_id(parca)
            if aid:
                ids.append(aid if aid.upper().startswith("A") else f"A{aid}")
        return "|".join(ids[:10])

    def get_latest_work(self, author_id: str) -> dict:
        """Yazarın OpenAlex'teki en son eserinin ve kaynakçası olan en son eserinin tarihi."""
        data = self._get("works", {
            "filter": f"authorships.author.id:{self._author_filter(author_id)}",
            "sort": "publication_date:desc",
            "per_page": 25,
            "select": "publication_date,title,referenced_works_count",
        })
        works = data.get("results", [])
        with_refs = next((w for w in works if (w.get("referenced_works_count") or 0) > 0), None)
        return {
            "total": (data.get("meta") or {}).get("count", 0),
            "latest_date": works[0].get("publication_date") if works else None,
            "latest_title": works[0].get("title") if works else None,
            "latest_with_refs_date": with_refs.get("publication_date") if with_refs else None,
        }

    def get_author_works(self, author_id: str, from_date: str, max_items: int = 1000) -> list:
        """Belirtilen tarihten itibaren yazarın TÜM eserlerini getirir (sayfalama ile)."""
        params = {
            "filter": f"authorships.author.id:{self._author_filter(author_id)},from_publication_date:{from_date}",
            "sort": "publication_date:desc",
            "select": (
                "id,title,publication_year,publication_date,"
                "referenced_works,type,primary_location,doi,authorships"
            ),
        }
        return self._get_all("works", params, max_items=max_items)

    # ------------------------------------------------------------------ #
    #  REFERANS DETAYLARI                                                  #
    # ------------------------------------------------------------------ #
    def get_works_by_ids(self, work_ids: list, chunk_size: int = 50) -> list:
        """
        OpenAlex ID listesi alır, referans detaylarını toplu sorgular (4 paralel istek).
        Sonuçlar gönderilen ID sırasıyla döner.
        """
        if not work_ids:
            return []

        clean = [clean_id(wid) for wid in work_ids]
        secim = ("id,title,publication_year,authorships,primary_location,type,doi,biblio,"
                 "open_access,abstract_inverted_index,primary_topic,cited_by_count")
        parcalar = [clean[i: i + chunk_size] for i in range(0, len(clean), chunk_size)]
        by_id = {}
        for w in self._paralel(parcalar, lambda c: {"filter": f"openalex:{'|'.join(c)}",
                                                    "per_page": chunk_size, "select": secim}):
            by_id[clean_id(w.get("id"))] = w

        # Toplu filtre bazen OpenAlex'e yeni eklenmiş kayıtları döndürmüyor (dizin gecikmesi).
        # Dönmeyen kayıtlar tek tek /works/<id> ile istenir; böylece sayılan her kaynak listede de görünür.
        eksik = [w for w in dict.fromkeys(clean) if w not in by_id][:100]
        if eksik:
            kayit = getattr(self._yerel, "kayit", None)
            parametre = {"select": secim}
            if self.mailto:
                parametre["mailto"] = self.mailto
            if self.api_key:
                parametre["api_key"] = self.api_key

            def tek_getir(wid):
                self._yerel.kayit = kayit  # paralel iş parçacığı da aynı ağ kaydına yazsın
                try:
                    return wid, self.istek(f"{self.base_url}/works/{wid}", parametre, "works",
                                           "tek kayıt (toplu sorguda dönmedi)", bulunamazsa_none=True)
                except KotaDoldu:
                    raise
                except Exception:
                    return wid, None
            with ThreadPoolExecutor(max_workers=4) as havuz:
                for wid, w in havuz.map(tek_getir, eksik):
                    if w and w.get("id"):
                        # OpenAlex birleştirilmiş bir kaydı yeni kimliğe yönlendirebilir; kaynak, sayımda
                        # kullanılan (istenen) kimlikle eşleşsin diye kimlik korunur
                        by_id[wid] = {**w, "id": wid}
            self._yerel.kayit = kayit

        return [self._format_reference(by_id[w]) for w in clean if w in by_id]

    def _format_reference(self, raw: dict) -> dict:
        authorships = raw.get("authorships") or []
        authors = [
            ((a.get("author") or {}).get("display_name") or "")
            for a in authorships[:6]
            if (a.get("author") or {}).get("display_name")
        ]
        if len(authorships) > 6:
            authors.append("et al.")

        location = raw.get("primary_location") or {}
        source = location.get("source") or {}
        biblio = raw.get("biblio") or {}
        oa = raw.get("open_access") or {}

        pages = ""
        if biblio.get("first_page"):
            pages = biblio["first_page"]
            if biblio.get("last_page"):
                pages += f"–{biblio['last_page']}"

        topic = raw.get("primary_topic") or {}
        title = raw.get("title") or "Başlıksız"
        return {
            "id": clean_id(raw.get("id")),
            "title": title,
            # "_" ile başlayan alanlar sadece sunucuda analiz için kullanılır
            "_text": f"{title}. {ozet_metni(raw.get('abstract_inverted_index'))}",
            # Arayüzde gösterilecek kısa özet (ilk ~320 karakter) ve alıntı sayısı
            "abstract": _kisa(ozet_metni(raw.get("abstract_inverted_index")), 320),
            "cited_by_count": raw.get("cited_by_count"),
            "_oa_field": (topic.get("field") or {}).get("display_name"),
            "_oa_domain": (topic.get("domain") or {}).get("display_name"),
            "year": raw.get("publication_year") or "",
            "authors": authors,
            "journal": source.get("display_name") or "",
            "type": raw.get("type") or "unknown",
            "doi": raw.get("doi") or "",
            "volume": biblio.get("volume") or "",
            "issue": biblio.get("issue") or "",
            "pages": pages,
            "is_oa": bool(oa.get("is_oa", location.get("is_oa", False))),
        }


# ------------------------------------------------------------------ #
#  Yardımcı: N gün önceki tarih                                      #
# ------------------------------------------------------------------ #
ORCID_DESENI = re.compile(r"(?:https?://)?(?:www\.)?(?:orcid\.org/)?(\d{4}-\d{4}-\d{4}-\d{3}[\dXx])\s*$")


def orcid_bul(metin: str) -> str:
    """Metin bir ORCID numarasıysa (0000-0002-1114-825X ya da https://orcid.org/... biçiminde)
    numarayı büyük harfle döndürür, değilse boş metin. Son hane ISO 7064 ile denetlenir."""
    m = ORCID_DESENI.match((metin or "").strip())
    if not m:
        return ""
    numara = m.group(1).upper()
    rakamlar = numara.replace("-", "")
    toplam = 0
    for c in rakamlar[:-1]:
        toplam = (toplam + int(c)) * 2
    kontrol = (12 - toplam % 11) % 11
    beklenen = "X" if kontrol == 10 else str(kontrol)
    return numara if rakamlar[-1] == beklenen else ""


def days_ago(days: int = 365) -> str:
    return (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")


def one_year_ago() -> str:
    return days_ago(365)

"""
BİRİM TESTLERİ (internet gerektirmez)
=====================================
Uygulamanın temel fonksiyonlarını, ağa çıkmadan sabit örnek verilerle sınar.
Çalıştırma (proje klasöründe):
    python -m unittest discover -s tests -v
Gerçek API'lerle yapılan uçtan uca doğrulama için ayrıca toplu_kontrol.py kullanılır.
"""
import os
import sys
import unittest
from unittest import mock

PROJE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJE)

import ag_olcum  # noqa: E402
import yz_analiz  # noqa: E402
from openalex_client import OpenAlexClient, orcid_bul  # noqa: E402
from veri_kaynaklari import _ayni_eser, _baslik_eslesir, doi_temizle, metinden_doi  # noqa: E402


class OrcidTesti(unittest.TestCase):
    def test_gecerli_orcid_bicimleri(self):
        self.assertEqual(orcid_bul("0000-0002-1114-825X"), "0000-0002-1114-825X")
        self.assertEqual(orcid_bul("https://orcid.org/0000-0002-1114-825x"), "0000-0002-1114-825X")
        self.assertEqual(orcid_bul("orcid.org/0000-0002-1825-0097"), "0000-0002-1825-0097")

    def test_kontrol_hanesi_yanlissa_reddeder(self):
        self.assertEqual(orcid_bul("0000-0002-1114-8251"), "")

    def test_isim_orcid_sayilmaz(self):
        self.assertEqual(orcid_bul("Remzi Başar"), "")
        self.assertEqual(orcid_bul(""), "")


class DoiVeBaslikTesti(unittest.TestCase):
    def test_doi_temizleme(self):
        self.assertEqual(doi_temizle("https://doi.org/10.1000/ABC."), "10.1000/abc")
        self.assertEqual(doi_temizle("doi:10.5/x"), "10.5/x")

    def test_metinden_doi(self):
        metin = "Akçay, A. (2015). Başlık. Dergi, 3(2). https://doi.org/10.25609/sure.v3.2490."
        self.assertEqual(metinden_doi(metin), "10.25609/sure.v3.2490")
        self.assertEqual(metinden_doi("DOI'siz künye (2015)."), "")

    def test_baslik_eslesmesi_yil_kurali(self):
        baslik = "Deep learning for academic reference analysis"
        metin = "Smith, J. (2020). Deep learning for academic reference analysis. Journal, 1, 1-10."
        self.assertTrue(_baslik_eslesir(baslik, metin, 2020, 2021))   # yıl farkı 1: kabul
        self.assertFalse(_baslik_eslesir(baslik, metin, 2020, 2023))  # yıl farkı 3: red

    def test_ayni_eser_kurali(self):
        a = {"title": "Bilateral bifid mandibular condyle", "year": 2004, "doi": "10.1/a", "type": "article",
             "authors": ["Kostas Antoniades", "Loukia Hadjipetrou"]}
        b = {"title": "Bilateral bifid mandibular condyle", "year": 2004, "doi": "10.1/b", "type": "article",
             "authors": ["Seher Alpaslan", "Nur Hersek"]}
        c = {"title": "Bilateral bifid mandibular condyle", "year": 2005, "doi": "", "type": "preprint",
             "authors": ["K. Antoniades"]}
        self.assertFalse(_ayni_eser(a, b))  # ortak yazar yok: farklı eser
        self.assertTrue(_ayni_eser(a, c))   # ortak soyadı + yıl farkı 1: aynı eser


class YapayZekaTesti(unittest.TestCase):
    METINLER = (["neural network deep learning image classification model"] * 4
                + ["survey questionnaire customer satisfaction marketing service"] * 4
                + ["protein gene expression cell biology sequencing"] * 4)

    def test_turkce_kucuk_harf(self):
        self.assertEqual(yz_analiz.turkce_kucuk_harf("IŞIK"), "ışık")
        self.assertEqual(yz_analiz.turkce_kucuk_harf("INTERNET"), "internet")

    def test_tfidf_her_belgede_en_fazla_40_kelime(self):
        uzun = " ".join(f"kelime{i}" for i in range(100))
        vektorler, _ = yz_analiz.tfidf_vektorleri([uzun, uzun + " ek"], en_az_belge=1)
        self.assertLessEqual(max(len(v) for v in vektorler), 40)

    def test_kmeans_ayni_veride_ayni_sonuc(self):
        vs, _ = yz_analiz.tfidf_vektorleri(self.METINLER)
        a1, _ = yz_analiz.kmeans(vs, 3)
        a2, _ = yz_analiz.kmeans(vs, 3)
        self.assertEqual(a1, a2)
        self.assertEqual(len(set(a1)), 3)  # üç belirgin konu üç kümeye ayrılır

    def test_siluet_ayrik_kumelerde_yuksek(self):
        vs, _ = yz_analiz.tfidf_vektorleri(self.METINLER)
        atama = yz_analiz.kmeans_coklu(vs, 3)
        self.assertGreater(yz_analiz.siluet_skoru(vs, atama), 0.5)

    def test_kumeleme_girdi_sirasindan_bagimsiz(self):
        refs = [{"id": f"W{i:03}", "title": m, "year": 2020} for i, m in enumerate(self.METINLER * 2)]
        s1 = yz_analiz.konu_kumeleri(refs)
        s2 = yz_analiz.konu_kumeleri(list(reversed(refs)))
        self.assertEqual(s1["k"], s2["k"])
        self.assertEqual(s1["assignment"], s2["assignment"])

    def test_egitilmis_model_yuklenir_ve_tahmin_eder(self):
        model = yz_analiz.model_yukle("ana_alan_modeli.json")
        if model is None:
            self.skipTest("model/ana_alan_modeli.json yok (uygulama ilk açılışta indirir)")
        sinif, ad, olas = model.tahmin("deep convolutional neural network for image classification")
        self.assertEqual(sinif, "Physical Sciences")
        self.assertTrue(0 < olas <= 1)
        self.assertEqual(model.tahmin("")[0], None)

    def test_istatistikler(self):
        from datetime import date
        refs = [{"year": 2020, "journal": "A", "authors": ["X"], "is_oa": True},
                {"year": 2010, "journal": "A", "authors": ["Y"], "is_oa": False}]
        s = yz_analiz.istatistikler(refs, bugun=date(2025, 1, 1))
        self.assertEqual(s["count"], 2)
        self.assertEqual(s["oa_share"], 0.5)
        self.assertEqual(s["recent_share"], 0.5)


class AgOzetiTesti(unittest.TestCase):
    MODEL = {"katsayilar": [100.0, 5.0, 400.0, 0.0], "artik_medyan": 0.0, "artik_mad": 20.0, "z_esigi": 3.5,
             "etiket": "test"}

    def kayit(self, sure, kb=10):
        return {"endpoint": "works", "durum": 200, "toplam_ms": sure, "aktarilan_bayt": kb * 1024,
                "acilmis_bayt": kb * 4096}

    def test_yavas_ag_tumden_anormal_sayilmaz(self):
        # Modelin beklediği ~150 ms; bu ağda istekler ~600 ms. Kalibrasyon sayesinde hepsi işaretlenmez.
        kayit = [self.kayit(600 + i) for i in range(10)] + [self.kayit(3000)]
        with mock.patch.object(ag_olcum, "ag_modeli", return_value=self.MODEL):
            ozet = ag_olcum.trafik_ozeti(kayit)
        self.assertEqual(ozet["model_kalibrasyon"], "arama")
        self.assertEqual(ozet["anormal_sayisi"], 1)
        self.assertTrue(kayit[-1]["anormal"])

    def test_model_yoksa_isaret_yok(self):
        with mock.patch.object(ag_olcum, "ag_modeli", return_value=None):
            ozet = ag_olcum.trafik_ozeti([self.kayit(5000)])
        self.assertFalse(ozet["model_var"])
        self.assertEqual(ozet["anormal_sayisi"], 0)

    def test_osi_tablosunda_dns_uygulama_katmaninda(self):
        olcum = {"aktarilan_bayt": 100, "acilmis_bayt": 400, "http_surumu": "HTTP/1.1", "durum": 200, "ttfb_ms": 50,
                 "dns_ms": 10, "tcp_ms": 20, "tls_ms": 30, "indirme_ms": 5, "icerik_kodlama": "gzip",
                 "yeni_baglanti": True, "baglantidaki_istek_no": 1, "uzak_ip": "1.2.3.4"}
        satirlar = {s["katman"]: s for s in ag_olcum.osi_tablosu(olcum)}
        self.assertIn("DNS", satirlar["7 - Uygulama"]["protokol"])
        self.assertNotIn("DNS çözümleme", satirlar["3 - Ağ"]["olcum"])


class IstemciTesti(unittest.TestCase):
    def test_toplu_sorguda_donmeyen_kayit_tek_tek_istenir(self):
        istemci = OpenAlexClient()

        def sahte_get(endpoint, params):
            # Toplu sorgu W2'yi döndürmüyor (OpenAlex'e yeni eklenmiş kayıt durumu)
            return {"results": [{"id": "https://openalex.org/W1", "title": "Bir"}]}

        def sahte_istek(url, params=None, etiket="", aciklama="", bulunamazsa_none=False, deneme=None):
            self.assertTrue(url.endswith("/works/W2"))
            return {"id": "https://openalex.org/W2", "title": "İki"}

        with mock.patch.object(istemci, "_get", side_effect=sahte_get), \
                mock.patch.object(istemci, "istek", side_effect=sahte_istek):
            sonuc = istemci.get_works_by_ids(["W1", "W2"])
        self.assertEqual([r["id"] for r in sonuc], ["W1", "W2"])

    def test_gunluk_kota_dolunca_acik_hata(self):
        from openalex_client import KotaDoldu
        istemci = OpenAlexClient()
        yanit = mock.Mock(status_code=429, headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "7200"})
        yanit.raw.read.return_value = b"{}"
        with mock.patch.object(istemci.session, "get", return_value=yanit), self.assertRaises(KotaDoldu) as hata:
            istemci._get("works", {})
        self.assertIn("kota", str(hata.exception))
        self.assertEqual(yanit.raw.read.call_count, 1)  # boşuna tekrar denenmez

    def test_orcid_aramasi_filtre_kullanir(self):
        istemci = OpenAlexClient()
        with mock.patch.object(istemci, "_get", return_value={"results": []}) as get:
            istemci.search_authors("https://orcid.org/0000-0002-1114-825X")
        params = get.call_args[0][1]
        self.assertNotIn("search", params)
        self.assertIn("orcid:https://orcid.org/0000-0002-1114-825X", params["filter"])

    def test_sehir_icin_coklu_kurum_filtresi(self):
        istemci = OpenAlexClient()
        with mock.patch.object(istemci, "_get", return_value={"results": []}) as get:
            istemci.search_authors("Ali", institution_id="I1|I2")
        self.assertIn("affiliations.institution.id:I1|I2", get.call_args[0][1]["filter"])


class UcNoktaDenetimTesti(unittest.TestCase):
    """Sunucunun hatalı girdileri ağa çıkmadan reddettiğini sınar."""

    @classmethod
    def setUpClass(cls):
        import app
        cls.c = app.app.test_client()

    def test_bos_ad(self):
        self.assertEqual(self.c.get("/api/search?name=").status_code, 400)

    def test_gecersiz_ulke(self):
        self.assertEqual(self.c.get("/api/search?name=Ali&country=TUR").status_code, 400)

    def test_gecersiz_kurum(self):
        self.assertEqual(self.c.get("/api/search?name=Ali&institution_id=abc").status_code, 400)

    def test_gecersiz_yazar_kimligi(self):
        self.assertEqual(self.c.get("/api/references?author_id=abc").status_code, 400)

    def test_ana_sayfa(self):
        r = self.c.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"exportCsv", r.data)


if __name__ == "__main__":
    unittest.main()

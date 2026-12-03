"""
AĞ ÖLÇÜM MODÜLÜ
===============
OpenAlex API'ye yapılan bir HTTPS isteğini aşama aşama ölçer ve sonuçları
OSI katmanlarıyla eşleştirir. Sadece Python'un kendi kütüphanelerini kullanır.

Bir HTTPS isteğinin aşamaları:
  1. DNS çözümleme   (Uygulama katmanı protokolü; Ağ katmanındaki IP adresini bulur): api.openalex.org -> IP
  2. TCP bağlantısı  (Taşıma katmanı)          : 3'lü el sıkışma (SYN, SYN-ACK, ACK)
  3. TLS el sıkışma  (Sunum/Oturum katmanı)    : şifreli oturumun kurulması
  4. TTFB            (Uygulama katmanı)        : HTTP isteği gönderildikten ilk bayt gelene kadar
  5. İndirme         (Taşıma + Uygulama)       : yanıt gövdesinin tamamının alınması

Bağlantı açık tutulursa (keep-alive) sonraki isteklerde 1-3. adımlar atlanır.
Bilgisayarda bir vekil sunucu (HTTPS_PROXY) tanımlıysa ölçümler vekil üzerinden yapılır
ve bu durum sonuçta belirtilir.
"""
import gzip
import http.client
import os
import socket
import ssl
import time
import zlib
from urllib.parse import urlencode, urlparse

HOST = "api.openalex.org"
PORT = 443


# --------------------------------------------------------------------------- #
#  Vekil sunucu (proxy) ve sertifika ayarları                                 #
# --------------------------------------------------------------------------- #
def vekil_sunucu(host: str = HOST):
    """Ortam değişkenlerinde HTTPS vekil sunucusu varsa (host, port) döndürür."""
    adres = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if not adres:
        return None
    haric = (os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or "").split(",")
    if any(h.strip() and (host == h.strip() or host.endswith("." + h.strip().lstrip("*."))) for h in haric):
        return None
    u = urlparse(adres if "://" in adres else "http://" + adres)
    return u.hostname, u.port or 8080


def ssl_baglami() -> ssl.SSLContext:
    dosya = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
    return ssl.create_default_context(cafile=dosya if dosya and os.path.exists(dosya) else None)


# --------------------------------------------------------------------------- #
#  Aşamaları ölçen bağlantı sınıfı                                            #
# --------------------------------------------------------------------------- #
class OlculenBaglanti(http.client.HTTPSConnection):
    """http.client.HTTPSConnection'ın bağlantı kurma adımlarını tek tek ölçen hali."""

    def __init__(self, host: str = HOST, port: int = PORT, timeout: float = 20):
        super().__init__(host, port, timeout=timeout, context=ssl_baglami())
        self.vekil = vekil_sunucu(host)
        if self.vekil:
            # Vekil varsa TCP bağlantısı vekile açılır, hedefe CONNECT tüneli kurulur
            self._hedef = (host, port)
            self.host, self.port = self.vekil
            self.set_tunnel(*self._hedef)
        self.asamalar = {}
        self.bilgi = {}
        self.istek_sayisi = 0

    def connect(self):
        hedef_host = self._tunnel_host or self.host
        t0 = time.perf_counter()
        adresler = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        t1 = time.perf_counter()
        aile, tur, proto, _, adres = adresler[0]
        sock = socket.socket(aile, tur, proto)
        sock.settimeout(self.timeout)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.connect(adres)
        t2 = time.perf_counter()
        self.sock = sock
        if self._tunnel_host:
            self._tunnel()
        t3 = time.perf_counter()
        self.sock = self._context.wrap_socket(self.sock, server_hostname=hedef_host)
        t4 = time.perf_counter()
        self.asamalar = {
            "dns_ms": (t1 - t0) * 1000,
            "tcp_ms": (t2 - t1) * 1000,
            "tunel_ms": (t3 - t2) * 1000 if self._tunnel_host else 0.0,
            "tls_ms": (t4 - t3) * 1000,
        }
        self.bilgi = {
            "uzak_ip": adres[0],
            "ip_surumu": "IPv6" if aile == socket.AF_INET6 else "IPv4",
            "uzak_port": adres[1],
            "yerel_port": self.sock.getsockname()[1],
            "tls_surumu": self.sock.version(),
            "sifre_takimi": (self.sock.cipher() or [None])[0],
            "vekil": bool(self._tunnel_host),
        }


def olc(yol: str = "/works", parametreler: dict = None, baglanti: OlculenBaglanti = None,
        sikistirma: bool = True, kullanici: str = "AkademikReferansBulucu-AgOlcum/1.0") -> tuple:
    """
    Tek bir GET isteğini ölçer. (ölçüm sözlüğü, gövde baytları, bağlantı) döndürür.
    baglanti verilirse açık bağlantı yeniden kullanılır (keep-alive).
    """
    yeni = baglanti is None or baglanti.sock is None
    if baglanti is None:
        baglanti = OlculenBaglanti()
    if baglanti.sock is None:
        baglanti.connect()
    asamalar = dict(baglanti.asamalar) if yeni else {"dns_ms": 0.0, "tcp_ms": 0.0, "tunel_ms": 0.0, "tls_ms": 0.0}

    adres = yol + ("?" + urlencode(parametreler) if parametreler else "")
    basliklar = {
        "User-Agent": kullanici,
        "Accept": "application/json",
        "Accept-Encoding": "gzip" if sikistirma else "identity",
        "Connection": "keep-alive",
    }
    t0 = time.perf_counter()
    baglanti.request("GET", adres, headers=basliklar)
    yanit = baglanti.getresponse()
    t1 = time.perf_counter()  # ilk bayt (başlıklar) geldi
    ham = yanit.read()
    t2 = time.perf_counter()
    baglanti.istek_sayisi += 1

    kodlama = (yanit.getheader("Content-Encoding") or "").lower()
    if kodlama == "gzip":
        govde = gzip.decompress(ham)
    elif kodlama == "deflate":
        govde = zlib.decompress(ham)
    else:
        govde = ham

    olcum = {
        **asamalar,
        "ttfb_ms": (t1 - t0) * 1000,
        "indirme_ms": (t2 - t1) * 1000,
        "durum": yanit.status,
        "http_surumu": {10: "HTTP/1.0", 11: "HTTP/1.1"}.get(yanit.version, str(yanit.version)),
        "icerik_kodlama": kodlama or "yok",
        "aktarilan_bayt": len(ham),
        "acilmis_bayt": len(govde),
        "yeni_baglanti": yeni,
        "baglantidaki_istek_no": baglanti.istek_sayisi,
        "sunucu": yanit.getheader("Server") or "",
        **baglanti.bilgi,
    }
    olcum["toplam_ms"] = sum(olcum[k] for k in ("dns_ms", "tcp_ms", "tunel_ms", "tls_ms", "ttfb_ms", "indirme_ms"))
    if yanit.getheader("Connection", "").lower() == "close" or yanit.will_close:
        baglanti.close()
    return olcum, govde, baglanti


# --------------------------------------------------------------------------- #
#  OSI katmanlarıyla eşleştirme                                               #
# --------------------------------------------------------------------------- #
def _sayi(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def osi_tablosu(olcum: dict) -> list:
    """Bir ölçümü OSI katmanlarına göre açıklayan satırlar döndürür."""
    oran = olcum["aktarilan_bayt"] / olcum["acilmis_bayt"] if olcum["acilmis_bayt"] else 1
    vekil = " (vekil sunucu üzerinden)" if olcum.get("vekil") else ""
    return [
        {"katman": "7 - Uygulama", "protokol": f"{olcum['http_surumu']} GET, JSON; DNS (ad çözümleme)",
         "olcum": f"Durum kodu {olcum['durum']}; ilk bayta kadar geçen süre (TTFB) {olcum['ttfb_ms']:.0f} ms; "
                  f"DNS çözümleme {olcum['dns_ms']:.0f} ms{vekil}"},
        {"katman": "6 - Sunum", "protokol": f"{olcum.get('tls_surumu') or 'TLS'} şifreleme, {olcum['icerik_kodlama']} sıkıştırma, UTF-8",
         "olcum": f"{_sayi(olcum['aktarilan_bayt'])} bayt aktarıldı, açılınca {_sayi(olcum['acilmis_bayt'])} bayt "
                  f"(sıkıştırma oranı %{(1 - oran) * 100:.0f})"},
        {"katman": "5 - Oturum", "protokol": "TLS oturumu, HTTP keep-alive",
         "olcum": f"TLS el sıkışma {olcum['tls_ms']:.0f} ms; "
                  + ("yeni bağlantı açıldı" if olcum["yeni_baglanti"] else f"açık bağlantı kullanıldı ({olcum['baglantidaki_istek_no']}. istek)")},
        {"katman": "4 - Taşıma", "protokol": f"TCP, hedef port {PORT}",
         "olcum": f"TCP 3'lü el sıkışma {olcum['tcp_ms']:.0f} ms{vekil}; gövdenin indirilmesi {olcum['indirme_ms']:.0f} ms"},
        {"katman": "3 - Ağ", "protokol": f"{olcum.get('ip_surumu', 'IP')} adresleme ve yönlendirme",
         "olcum": f"Bağlanılan adres {olcum.get('uzak_ip', '?')}{vekil} (DNS'in döndürdüğü adres)"},
        {"katman": "2-1 - Veri bağlantı / Fiziksel", "protokol": "Ethernet / Wi-Fi",
         "olcum": "Yazılım tarafından doğrudan ölçülemez; yukarıdaki sürelerin içinde yer alır"},
    ]


def ag_testi(tekrar: int = 5) -> dict:
    """
    Uygulamadaki 'Ağ testi' düğmesi için: önce her seferinde YENİ bağlantıyla,
    sonra AÇIK bağlantıyla küçük istekler gönderir ve aşamaları karşılaştırır.
    """
    parametreler = {"filter": "has_doi:true", "per_page": 1, "select": "id"}
    soguk, sicak = [], []
    for _ in range(tekrar):
        o, _, b = olc("/works", parametreler)
        b.close()
        soguk.append(o)
    b = None
    for _ in range(tekrar + 1):
        o, _, b = olc("/works", parametreler, baglanti=b)
        sicak.append(o)
    b.close()
    sicak = sicak[1:]  # ilki bağlantıyı açan istek, karşılaştırmaya katılmaz

    def ortalama(liste, anahtar):
        return round(sum(x[anahtar] for x in liste) / len(liste), 1)

    alanlar = ["dns_ms", "tcp_ms", "tunel_ms", "tls_ms", "ttfb_ms", "indirme_ms", "toplam_ms"]
    return {
        "yeni_baglanti": {k: ortalama(soguk, k) for k in alanlar},
        "acik_baglanti": {k: ortalama(sicak, k) for k in alanlar},
        "osi": osi_tablosu(soguk[-1]),
        "ornek": soguk[-1],
        "tekrar": tekrar,
        "vekil": bool(soguk[-1].get("vekil")),
    }


# --------------------------------------------------------------------------- #
#  Uygulamadaki bir aramanın ağ trafiği özeti + YZ ile anomali işareti        #
# --------------------------------------------------------------------------- #
_AG_MODELI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model", "ag_modeli.json")


def ag_modeli():
    if not os.path.exists(_AG_MODELI):
        return None
    import json
    with open(_AG_MODELI, encoding="utf-8") as f:
        return json.load(f)


OPENALEX_ETIKETLERI = {"works", "authors", "institutions"}


def trafik_ozeti(kayit: list) -> dict:
    """OpenAlexClient'ın tuttuğu istek kaydını özetler; deney.py ile eğitilen model varsa
    OpenAlex isteklerinin beklenen süresini hesaplar ve beklenenden çok yavaş olanları işaretler.

    Model, bir isteğin süresinin veri miktarıyla nasıl arttığını (eğim katsayıları) deneylerden öğrenir.
    Ağın genel hızı ise kullanıcıdan kullanıcıya değiştiği için (ev Wi-Fi, okul, mobil) artıkların
    ortası ve yayılımı, en az 8 başarılı OpenAlex isteği varsa bu aramanın kendi isteklerinden
    hesaplanır (kalibrasyon). Böylece farklı bir ağda bütün istekler "yavaş" görünmez; yalnızca
    aynı aramadaki benzer isteklere göre belirgin şekilde yavaş olanlar işaretlenir."""
    if not kayit:
        return None
    model = ag_modeli()
    kalibrasyon = None
    for k in kayit:
        k["anormal"] = False
    if model:
        def beklenen(k):
            # Uygulama bağlantıyı açık tutar (requests.Session), bu yüzden yeni_baglanti = 0
            x = [1.0, k["aktarilan_bayt"] / 1024, 0.0, k["acilmis_bayt"] / 1024]
            return sum(b * v for b, v in zip(model["katsayilar"], x))
        uygun = [k for k in kayit if k.get("durum") == 200 and k.get("endpoint") in OPENALEX_ETIKETLERI]
        artik = sorted(k["toplam_ms"] - beklenen(k) for k in uygun)
        if len(artik) >= 8:
            med = artik[len(artik) // 2]
            mad = sorted(abs(a - med) for a in artik)[len(artik) // 2]
            # Yayılım, modelin deneylerde gördüğünden küçük alınmaz (az ve çok benzer istekte aşırı hassaslık olmasın)
            mad = max(mad, model["artik_mad"] or 1.0)
            kalibrasyon = "arama"
        else:
            med, mad = model["artik_medyan"], model["artik_mad"] or 1.0
            kalibrasyon = "model"
        for k in uygun:
            b = beklenen(k)
            z = 0.6745 * ((k["toplam_ms"] - b) - med) / mad
            k["beklenen_ms"] = round(b + med, 1)
            k["anormal"] = z > model["z_esigi"]
    sureler = [k["toplam_ms"] for k in kayit]
    akt = sum(k["aktarilan_bayt"] for k in kayit)
    acik = sum(k["acilmis_bayt"] for k in kayit)
    return {
        "istek_sayisi": len(kayit),
        "toplam_ms": round(sum(sureler), 1),
        "ortalama_ms": round(sum(sureler) / len(sureler), 1),
        "en_yavas_ms": round(max(sureler), 1),
        "aktarilan_kb": round(akt / 1024, 1),
        "acilmis_kb": round(acik / 1024, 1),
        "sikistirma_kazanci": round(1 - akt / acik, 3) if acik else None,
        "hata_sayisi": sum(1 for k in kayit if k.get("durum") != 200),
        "yeniden_deneme": sum(1 for k in kayit if k.get("deneme", 1) > 1),
        "anormal_sayisi": sum(1 for k in kayit if k["anormal"]),
        "model_var": model is not None,
        "model_kalibrasyon": kalibrasyon,
        "model_etiket": (model or {}).get("etiket"),
        "istekler": kayit[:200],
    }


if __name__ == "__main__":
    import json
    print(json.dumps(ag_testi(3), ensure_ascii=False, indent=2))

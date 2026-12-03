# Akademik Referans Bulucu

Bir akademisyenin **seçilen dönemde (varsayılan son 1 yıl) yayımladığı eserlerde kullandığı kaynakları** (referansları)
[OpenAlex](https://openalex.org) açık bilimsel veri tabanından çeken bir web uygulaması.

- İsme göre akademisyen arama (isteğe bağlı ülke → şehir → kurum filtresi)
- Seçilen dönemdeki tüm eserleri ve bu eserlerin referans listelerini toplama
- Referansları **kaç eserde kullanıldığına** göre sıralama
- Dönem seçimi: son 3 ay, 6 ay, 1 yıl, 2 yıl veya 5 yıl
- **Yapay zekâ ile konu kümeleri:** referans başlıkları otomatik olarak konulara ayrılır
- **Benzer kaynak önerisi:** her referans için aynı konudaki en benzer kaynaklar
- Sayısal özet: kaynak yaşı, yıl dağılımı grafiği, açık erişim oranı, en çok başvurulan dergi ve yazarlar
- Sonuçları TXT veya **Excel'de açılan CSV** olarak indirme

## Çok kaynaklı veri (`veri_kaynaklari.py`)

Kaynakçalar üç kaynaktan toplanır ve tek tip kayıtlara dönüştürülür:

| Kaynak | Rolü |
|---|---|
| **OpenAlex** | Ana kaynak. Kaynakçadaki eserleri kendi kimlikleriyle verir, ama eşleştiremediklerini listeye almaz. |
| **Crossref** | Yayıncıların bildirdiği kaynakça (DergiPark dahil). OpenAlex'in atladığı kaynakları tamamlar, ortak kaynakları çapraz doğrular. |
| **Semantic Scholar** | Yedek kaynak: sadece ilk ikisinde kaynakçası bulunamayan yayınlar için sorulur. |

Farklı kaynakların yapay zekâyı yanıltmaması için:
1. **Eşleştirme:** Aynı eser DOI ile tanınır; DOI'ler OpenAlex kimliğine çevrilir, aynı eser iki kez sayılmaz.
   Künyenin içinde yazılı DOI'ler de bulunur.
2. **Düz metin kayıtlar:** DOI'siz kaynaklar önce zaten bilinen kaynakların başlıklarıyla karşılaştırılır
   (gizli tekrarları önler), sonra en çok kullanılanlar OpenAlex'te başlıkla aranır (başlık ve yıl tutmalı).
3. **Tek tip kayıt:** Eşleşen her kaynağın bilgileri OpenAlex biçiminde alınır; yapay zekâ her zaman aynı yapıyı görür.
4. **Doğrulanamayanlar ayrı tutulur:** Listede gösterilir, istatistiklere ve yapay zekâya katılmaz.
5. **Köken bilgisi:** Her kaynağın hangi veri kaynaklarında geçtiği gösterilir; "Veri kaynakları ve kalite"
   panelinde çapraz doğrulama oranı, eklenen ve doğrulanamayan kaynak sayıları raporlanır.

Konu kümelemesi de veri değişikliklerine karşı kararlı hale getirildi: girdi sırası sonucu değiştirmez,
K-Means birden çok başlangıçla çalışır; siluet skorları birbirine çok yakınsa küme sayısı k ≈ √(n/2) kuralıyla seçilir.

## YBS311 Bilgisayar Ağları ödevi ile ilişkisi

Önerilen konu başlığı: **"Yapay Zekâ Destekli Akademik Kaynak Analizinde REST API İletişiminin Ağ Performansı: OpenAlex Örneği"**

Uygulama iki parçadan oluşur:
- **Kaynak analizi** sekmesi: yapay zekâ ile kaynak analizi (konu kümeleri, bilim alanı modelleri).
- **Ağ analizi** sekmesi: uygulamanın OpenAlex sunucusuyla HTTPS üzerinden kurduğu iletişimin ölçümü.

### Ağ ölçümleri (`ag_olcum.py`)
Her HTTPS isteği aşama aşama ölçülür ve OSI katmanlarıyla eşleştirilir:

| Aşama | OSI katmanı | Ne ölçülür |
|---|---|---|
| DNS çözümleme | 3 - Ağ | api.openalex.org adının IP adresine çevrilme süresi |
| TCP bağlantısı | 4 - Taşıma | 3'lü el sıkışma (SYN, SYN-ACK, ACK) süresi |
| TLS el sıkışma | 5/6 - Oturum, Sunum | şifreli oturumun kurulma süresi, TLS sürümü, şifre takımı |
| TTFB | 7 - Uygulama | HTTP isteği gönderildikten ilk bayt gelene kadar geçen süre |
| İndirme | 4/7 | yanıt gövdesinin alınma süresi, aktarılan bayt, gzip oranı |

Ayrıca her aramanın sonunda "Bu aramanın ağ trafiği" paneli o aramada yapılan HTTP isteklerinin
sayısını, süresini, aktarılan veriyi ve sıkıştırma kazancını gösterir.

### Ağ deneyleri (`deney.py`, rapordaki sayısal veri)
Windows'ta **`deney.bat`** dosyasına çift tıklayın (önce `baslat.bat` bir kez çalışmış olmalı) ya da:

```bash
python deney.py --etiket ev-wifi
```

| Deney | Karşılaştırma |
|---|---|
| D1 Bağlantı kurulumu | her istekte yeni bağlantı vs açık bağlantı (HTTP keep-alive) |
| D2 Sıkıştırma | gzip vs sıkıştırmasız aktarım |
| D3 Yanıt boyutu | sayfa başına 1, 10, 50, 100, 200 kayıt |
| D4 Alan seçimi | tüm alanlar vs sadece gerekli alanlar (select) |
| D5 Paralellik | 24 isteği 1, 2, 4, 8 iş parçacığıyla göndermek |

Her koşul 20 kez tekrarlanır (yaklaşık 350 istek). Sonuçlar `veri/` klasörüne yazılır:
`olcumler_*.csv` (her isteğin ham ölçümü), `ozet_*.csv` ve `ozet_*.json` (ortalama, medyan, p95, standart sapma).
Farklı ağlarda (ev Wi-Fi, okul ağı, telefon hotspot'u) farklı etiketle çalıştırılırsa uygulama ağları karşılaştırır.

**Yapay zekâ + ağ:** Deney verisiyle bir çoklu doğrusal regresyon modeli eğitilir. Model, aktarılan
veri miktarına ve bağlantı türüne göre bir isteğin ne kadar sürmesi gerektiğini tahmin eder (R², MAE raporlanır).
Beklenenden çok yavaş istekler sağlam z-skoru ile **anormal** olarak işaretlenir. Model `model/ag_modeli.json`
dosyasına kaydedilir ve uygulama her aramadaki istekleri bu modele göre değerlendirir.

> Not: Ölçümler bilgisayarınızda bir vekil sunucu (proxy) tanımlıysa onun üzerinden yapılır ve bu durum
> sonuçlarda belirtilir. Rapordaki ölçümler için vekilsiz, normal bir internet bağlantısı kullanın.

## Arayüz

Sade, akademik dizin tarzı, üç sütunlu bir masaüstü arayüzü:
- **Sol panel:** dönem, veri kaynakları ve konum seçimi; sonuç gelince yayın yılı aralığı, erişim türü,
  yayın türü, konu grubu ve bilim alanı filtreleri.
- **Orta alan:** kaynak listesi (başlık, yazarlar, dergi, yıl, alıntı sayısı, DOI, özet) ve sekmeler:
  Kaynaklar, Analiz, Veri kalitesi, Ağ trafiği. Üst menüden ayrıca "Ağ analizi" görünümü.
- **Sağ panel:** kaynakça listesi. Kaynaklar APA 7, BibTeX ya da IEEE biçiminde gösterilir;
  tümü kopyalanabilir ya da `.bib` / `.txt` olarak indirilebilir. Liste tarayıcıda hatırlanır.
- **TR | EN:** tüm arayüz metinleri anında Türkçe ya da İngilizce olur.

## Yapay zekâ nasıl çalışıyor?

`yz_analiz.py` dosyası, hiçbir ek kütüphane ya da API anahtarı kullanmadan bilgisayarınızda çalışır:

1. **Ön işleme:** Başlıklar küçük harfe çevrilir, kelimelere ayrılır; "the", "ve", "bir" gibi etkisiz kelimeler atılır.
2. **TF-IDF:** Her başlık, kelimelerin ne kadar ayırt edici olduğuna göre ağırlıklandırılmış bir sayı vektörüne dönüşür.
3. **K-Means kümeleme:** Benzer vektörler aynı gruba toplanır (gözetimsiz öğrenme, kosinüs benzerliği, k-means++ başlangıcı).
4. **Siluet skoru:** 2–8 arası küme sayıları denenir, en tutarlı gruplamayı veren seçilir.
5. **Benzerlik önerisi:** Her kaynak için aynı kümedeki en benzer 3 kaynak bulunur.

Rastgelelik tohumu sabit olduğundan aynı veri her zaman aynı sonucu verir.

### Eğitilmiş modeller: bilim alanı tahmini

Kümelemeye ek olarak, her kaynağın bilim alanını tahmin eden, gerçekten eğitilmiş iki model var
(denetimli öğrenme, Çok Terimli Naive Bayes). Modeller `model/` klasöründe hazır gelir:

- **Ana alan modeli (asıl model):** 4 sınıf: Fen ve Mühendislik, Yaşam, Sağlık, Sosyal ve Beşeri Bilimler.
  Modelin %90'dan az emin olduğu kaynaklar "Belirsiz" olarak işaretlenir (güven eşiği).
- **Alt alan modeli (ek bilgi):** 26 sınıf (Bilgisayar Bilimi, Tıp, Matematik...).

Yeniden eğitmek için Windows'ta **`egit.bat`** dosyasına çift tıklayın (önce `baslat.bat` bir kez çalışmış olmalı) ya da komut satırından:

```bash
python egit.py                  # alan başına 1200 yayın indirir ve eğitir (birkaç dakika)
python egit.py --min-skor 0.8   # etiket temizleme eşiğini değiştir
python egit.py --yeniden-indir  # eğitim verisini baştan indir
```

Betik şunları yapar:
1. OpenAlex'ten 26 bilim alanının her birinden, özeti olan rastgele 1200 yayın indirir (31.200 yayın).
2. **Veri temizliği:** OpenAlex'in etiketine az güvendiği (skor < 0,9) yayınları atar, her alandan eşit sayıda bırakır (14.118 yayın).
3. Veriyi %80 eğitim, %20 test olarak ayırır.
4. Yumuşatma katsayısını ve güven eşiğini ayrı bir doğrulama verisiyle seçer, öğrenme eğrisini çıkarır.
5. Modelleri hiç görmedikleri test verisiyle sınar ve `model/egitim_raporu.json` dosyasına tüm sonuçları yazar.

Mevcut sonuçlar (2.834 görülmemiş test yayını):

| Ölçüt | Ana alan modeli (4 sınıf) | Alt alan modeli (26 sınıf) |
|---|---|---|
| Test doğruluğu | **%80,2** | %58,9 |
| Emin olduğu tahminlerde doğruluk (güven ≥ 0,9) | **%82,7** (kaynakların %94,1'i) | — |
| Doğru sınıf ilk 3 tahminde | %98,5 | %81,1 |
| Makro F1 | %78,8 | %59,1 |
| Taban çizgisi (hep en kalabalık sınıf) | %38,5 | %3,8 |

Uygulama ayrıca her aramada modellerin tahminini OpenAlex'in kendi etiketiyle karşılaştırır (canlı doğrulama).

## Ödev teslimi (YBS311 teslim kılavuzu)

Teslim klasörünü kılavuza uygun oluşturmak için:

```bash
python teslim_hazirla.py --grup 11 --konu "ATIF ARAMA"
```

Bu komut proje klasörünün yanında `YBS311_11_ATIF ARAMA/` klasörünü ve içinde `Kod/`, `Kaynakça/`,
`Veri-Analiz/`, `Görsel/` alt klasörlerini oluşturur. Word dosyası klasörle aynı adla (`YBS311_11_ATIF ARAMA.docx`)
klasörün içine konur.

**Yapay zekâ modelleri:** Kılavuz gereği yerel modeller teslim klasörüne konmaz. Model indirme linki:
<https://github.com/serkan469/akademik-referans-bulucu/tree/main/model>. `model/` klasörü boşsa uygulama
ilk açılışta modelleri bu adresten kendiliğinden indirir; böylece uygulama başka bir bilgisayarda da çalışır.

**Atıf yardımcıları:** Her kaynakta "Metin içi" düğmesi kılavuzdaki biçimde atıf kopyalar
(`(Akçay, 2015)`, `(Akçay & Başar, 2015)`, `(Akçay vd., 2015)`; sayfa numarası elle eklenir).
Sağ paneldeki "Kaynakça PDF dosya adları" düğmesi, Kaynakça klasöründeki PDF'ler için `Soyad_Yıl` biçiminde
ad listesi indirir.

## Kurulum ve çalıştırma

Gereken tek şey **Python 3.9 veya üzeri**. Python yoksa <https://www.python.org/downloads/>
adresinden kurun. Windows'ta kurulum ekranındaki **"Add Python to PATH"** kutusunu işaretleyin.

### Windows
Proje klasöründeki **`baslat.bat`** dosyasına çift tıklayın.

### macOS / Linux
Terminalde proje klasörüne girip şunu çalıştırın:
```bash
./baslat.sh
```

İlk açılışta gerekli paketler kurulduğu için 1-2 dakika sürebilir. Sonra tarayıcı kendiliğinden
**http://127.0.0.1:5000** adresinde açılır. Açılmazsa bu adresi tarayıcıya elle yazın.
Uygulamayı kapatmak için siyah pencerede **Ctrl+C**'ye basın ya da pencereyi kapatın.

### Elle çalıştırma (isteyenler için)
```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
python app.py
```

## Ayarlar (isteğe bağlı)

Ortam değişkenleri ile verilir, hiçbiri zorunlu değildir:

| Değişken | Açıklama | Varsayılan |
|---|---|---|
| `OPENALEX_MAILTO` | OpenAlex'e kendinizi tanıtan e-posta. Yazılırsa istekler daha stabil karşılanır. | boş |
| `OPENALEX_API_KEY` | OpenAlex API anahtarı (varsa) | boş |
| `PORT` | Uygulamanın açılacağı port | `5000` |
| `MAX_REFERENCES` | En fazla kaç referansın detayının getirileceği | `1000` |
| `NO_BROWSER` | `1` yapılırsa tarayıcı otomatik açılmaz | — |

Windows örneği: `set OPENALEX_MAILTO=adiniz@ornek.com` yazıp ardından `baslat.bat`'ı aynı pencereden çalıştırın.

## Sık karşılaşılan sorunlar

- **"Python bulunamadı"**: Python kurulu değil ya da PATH'e eklenmemiş. Python'u "Add Python to PATH" seçeneğiyle yeniden kurun.
- **"Address already in use" / port dolu**: Uygulama zaten açık olabilir. Diğer pencereyi kapatın ya da `PORT=5001` ile başlatın.
- **OpenAlex erişim hatası**: İnternet bağlantısını kontrol edin. OpenAlex geçici olarak yoğunsa birkaç saniye sonra tekrar deneyin.

## Proje yapısı

```
app.py               Flask sunucusu ve API uç noktaları
ag_olcum.py          HTTPS isteğinin aşama aşama ölçümü, OSI eşleştirmesi
deney.py             Ağ performansı deneyleri + yanıt süresi modeli
yz_analiz.py         Yapay zekâ: TF-IDF + K-Means konu kümeleme, istatistikler, model kullanımı
egit.py              Bilim alanı modellerini eğitir ve test eder
model/               Eğitilmiş model ve eğitim raporu
openalex_client.py   OpenAlex API istemcisi (sayfalama, tekrar deneme, ağ kaydı)
veri_kaynaklari.py   OpenAlex + Crossref + Semantic Scholar birleştirme
templates/index.html Arayüz
baslat.bat / .sh     Tek tıkla kurulum ve çalıştırma
egit.bat, deney.bat  Model eğitimi ve ağ deneyleri (çift tıkla)
teslim_hazirla.py    Kılavuza uygun teslim klasörünü oluşturur
veri/                Ağ deneylerinin ölçüm dosyaları (CSV/JSON)
```

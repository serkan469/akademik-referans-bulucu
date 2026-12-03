# Akademik Referans Bulucu

Bir akademisyenin **seçilen dönemde (varsayılan son 1 yıl) yayımladığı eserlerde kullandığı kaynakları** (referansları)
[OpenAlex](https://openalex.org) açık bilimsel veri tabanından çeken bir web uygulaması.

- Ad-soyad ya da **ORCID numarasıyla** akademisyen arama (isteğe bağlı ülke → şehir → kurum filtresi;
  şehir seçilip kurum seçilmezse o şehirdeki kurumların hepsiyle aranır)
- Seçilen dönemdeki tüm eserleri ve bu eserlerin referans listelerini toplama
- Referansları **kaç eserde kullanıldığına** göre sıralama
- Dönem seçimi: son 3 ay, 6 ay, **1 yıl (varsayılan)**, 2 yıl, 5 yıl veya 10 yıl
- **Yapay zekâ ile konu kümeleri:** referans başlıkları ve özetleri otomatik olarak konulara ayrılır
- **Benzer kaynak önerisi:** her referans için aynı konudaki en benzer kaynaklar
- **Eğitilmiş bilim alanı modelleri** (Naive Bayes) ve ağ trafiğinde **anormal yavaş istek tespiti**
- Sayısal özet: kaynak yaşı, yıl dağılımı grafiği, açık erişim oranı, en çok başvurulan dergi ve yazarlar
- Kaynakça listesini APA 7 / IEEE (.txt), BibTeX (.bib) ya da **Excel'de açılan CSV** olarak indirme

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

Onaylanan ödev konusu: **"Akademisyenlerin son bir senede kullandığı akademik referansları getiren sorgu sistemi"**.
Uygulamanın asıl işi bu sorgudur; yapay zekâ analizi ve ağ ölçümleri dersin (bilgisayar ağları + yapay zekâ) gereği eklenmiştir.

Uygulama iki parçadan oluşur:
- **Kaynak analizi** sekmesi: yapay zekâ ile kaynak analizi (konu kümeleri, bilim alanı modelleri).
- **Ağ analizi** sekmesi: uygulamanın OpenAlex sunucusuyla HTTPS üzerinden kurduğu iletişimin ölçümü.

### Ağ ölçümleri (`ag_olcum.py`)
Her HTTPS isteği aşama aşama ölçülür ve OSI katmanlarıyla eşleştirilir:

| Aşama | OSI katmanı | Ne ölçülür |
|---|---|---|
| DNS çözümleme | 7 - Uygulama (DNS bir uygulama katmanı protokolüdür; sonucu 3. katmandaki IP adresidir) | api.openalex.org adının IP adresine çevrilme süresi |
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

D1–D4'te her koşul 20 kez tekrarlanır; D5'te 24 istek dört paralellik düzeyinde üç tur gönderilir (toplam 508 istek). Sonuçlar `veri/` klasörüne yazılır:
`olcumler_*.csv` (her isteğin ham ölçümü), `ozet_*.csv` ve `ozet_*.json` (ortalama, medyan, p95, standart sapma).
Farklı ağlarda (ev Wi-Fi, okul ağı, telefon hotspot'u) farklı etiketle çalıştırılırsa uygulama ağları karşılaştırır.

**Yapay zekâ + ağ:** Deney verisiyle bir çoklu doğrusal regresyon modeli eğitilir. Model, aktarılan
veri miktarına ve bağlantı türüne göre bir isteğin ne kadar sürmesi gerektiğini tahmin eder (R², MAE raporlanır).
Beklenenden çok yavaş istekler sağlam z-skoru (> 3,5) ile **anormal** olarak işaretlenir. Model `model/ag_modeli.json`
dosyasına kaydedilir; uygulama ilk açılışta bu dosyayı diğer modellerle birlikte indirir ve her aramadaki OpenAlex
isteklerini değerlendirir. Ağın genel hızı kullanıcıdan kullanıcıya değiştiği için, aramada en az 8 başarılı istek
varsa artıkların ortası ve yayılımı o aramanın kendi isteklerinden hesaplanır (kalibrasyon); böylece yavaş bir ağda
bütün istekler "anormal" görünmez. Depodaki model, bulut ortamında vekil sunucu üzerinden yapılan 508 ölçümle
eğitilmiştir (R² = 0,17); kendi ağınızda `deney.bat` ile yeniden eğitebilirsiniz.

> Not: Ölçümler bilgisayarınızda bir vekil sunucu (proxy) tanımlıysa onun üzerinden yapılır ve bu durum
> sonuçlarda belirtilir. Rapordaki ölçümler için vekilsiz, normal bir internet bağlantısı kullanın.

## Arayüz

Sade, akademik dizin tarzı, üç sütunlu bir masaüstü arayüzü:
- **Sol panel:** dönem, veri kaynakları ve konum seçimi; sonuç gelince yayın yılı aralığı, erişim türü,
  yayın türü, konu grubu ve bilim alanı filtreleri.
- **Orta alan:** kaynak listesi (başlık, yazarlar, dergi, yıl, alıntı sayısı, DOI, özet) ve sekmeler:
  Kaynaklar, Analiz, Veri kalitesi, Ağ trafiği. Üst menüden ayrıca "Ağ analizi" görünümü.
- **Sağ panel:** kaynakça listesi. Kaynaklar APA 7, BibTeX ya da IEEE biçiminde gösterilir;
  tümü kopyalanabilir ya da `.bib`, `.txt` ve `.csv` olarak indirilebilir. Liste tarayıcıda hatırlanır.
- **TR | EN:** tüm arayüz metinleri anında Türkçe ya da İngilizce olur.

## Yapay zekâ nasıl çalışıyor?

`yz_analiz.py` dosyası, hiçbir ek kütüphane ya da API anahtarı kullanmadan bilgisayarınızda çalışır:

1. **Ön işleme:** Başlık ve özetler küçük harfe çevrilir, kelimelere ayrılır; "the", "ve", "bir" gibi etkisiz kelimeler atılır.
2. **TF-IDF:** Her kaynak, kelimelerin ne kadar ayırt edici olduğuna göre ağırlıklandırılmış bir sayı vektörüne dönüşür
   (kaynak başına en ayırt edici 40 kelime).
3. **K-Means kümeleme:** Benzer vektörler aynı gruba toplanır (gözetimsiz öğrenme, kosinüs benzerliği, k-means++ başlangıcı).
4. **Küme sayısı:** k = 2'den en fazla 8'e kadar (her kümeye ortalama en az 8 kaynak düşecek kadar) denenir ve siluet
   skoru hesaplanır. En yüksek skor, k ≈ √(n/2) kuralının skorundan en az 0,02 yüksekse o seçilir; değilse kural kullanılır.
   Seçilen k için K-Means 3 farklı başlangıçla çalıştırılır.
5. **Benzerlik önerisi:** Her kaynak için aynı kümedeki en benzer 3 kaynak bulunur (kosinüs benzerliği > 0,15).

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
3. Veriyi %80 eğitim, %20 test olarak ayırır (katmanlı, tohum 42).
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
python teslim_hazirla.py --grup 07 --konu "AKADEMİK REFERANS SORGU SİSTEMİ" --ogretim NÖ
```

Bu komut proje klasörünün yanında `YBS311_NÖ_07_AKADEMİK REFERANS SORGU SİSTEMİ/` klasörünü ve içinde `Kod/`, `Kaynakça/`,
`Veri-Analiz/`, `Görsel/` alt klasörlerini oluşturur. Word dosyası klasörle aynı adla klasörün içine konur.

**Yapay zekâ modelleri:** Kılavuz gereği yerel modeller teslim klasörüne konmaz. Model indirme linki:
<https://github.com/serkan469/akademik-referans-bulucu/tree/main/model>. `model/` klasörü boşsa uygulama
ilk açılışta modelleri bu adresten kendiliğinden indirir; böylece uygulama başka bir bilgisayarda da çalışır.

**Atıf yardımcıları:** Her kaynakta "Metin içi" düğmesi kılavuzdaki biçimde atıf kopyalar
(`(Akçay, 2015)`, `(Akçay & Başar, 2015)`, `(Akçay vd., 2015)`; sayfa numarası elle eklenir).
Sağ paneldeki "Kaynakça PDF dosya adları" düğmesi, Kaynakça klasöründeki PDF'ler için `Soyad_Yıl` biçiminde
ad listesi indirir.

## Kurulum ve çalıştırma

Gereken tek şey **Python 3.9 veya üzeri** (3.9, 3.10, 3.11, 3.12 ve 3.13 ile test edildi). Python yoksa <https://www.python.org/downloads/>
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

## Testler

```bash
python -m unittest discover -s tests -v   # 26 birim testi, internet gerektirmez (Windows: test.bat)
python toplu_kontrol.py --kapsam kurum     # uçtan uca doğrulama: Düzce Üniversitesi'nden rastgele 40 akademisyen
python toplu_kontrol.py --kapsam dunya     # tüm OpenAlex'ten rastgele 40 akademisyen + 9 uç durum
python toplu_kontrol.py --kapsam ornek     # rapordaki 3 örnek: Düzce, Türkiye'de başka kurum, Türkiye dışı (kuralla seçilir)
```

Birim testleri (`tests/test_birim.py`) ORCID ayrıştırmayı, DOI/başlık eşleştirmesini, aynı eser kuralını,
TF-IDF, K-Means'in kararlılığını, siluet skorunu, eğitilmiş modelin yüklenmesini, ağ anomali kalibrasyonunu,
OSI eşlemesini, eksik kayıtların tek tek istenmesini, günlük kota dolduğunda açık hata verilmesini ve sunucunun hatalı girdileri reddetmesini sınar.
`toplu_kontrol.py` ise gerçek API'lerle çalışan uçtan uca bir doğrulamadır (birim testi değildir): hata, tekrar
sayılan kaynak, listelenemeyen kaynak, tutarsız toplam, çapraz doğrulama, yıl çelişkisi ve model uyumunu ölçer.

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
toplu_kontrol.py     Çok sayıda akademisyen üzerinde uçtan uca doğrulama
tests/               Birim testleri (internetsiz)
teslim_hazirla.py    Kılavuza uygun teslim klasörünü oluşturur
veri/                Ağ deneyi ve toplu kontrol sonuçları (CSV/JSON)
```

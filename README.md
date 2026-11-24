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

## Yapay zekâ nasıl çalışıyor?

`yz_analiz.py` dosyası, hiçbir ek kütüphane ya da API anahtarı kullanmadan bilgisayarınızda çalışır:

1. **Ön işleme:** Başlıklar küçük harfe çevrilir, kelimelere ayrılır; "the", "ve", "bir" gibi etkisiz kelimeler atılır.
2. **TF-IDF:** Her başlık, kelimelerin ne kadar ayırt edici olduğuna göre ağırlıklandırılmış bir sayı vektörüne dönüşür.
3. **K-Means kümeleme:** Benzer vektörler aynı gruba toplanır (gözetimsiz öğrenme, kosinüs benzerliği, k-means++ başlangıcı).
4. **Siluet skoru:** 2–8 arası küme sayıları denenir, en tutarlı gruplamayı veren seçilir.
5. **Benzerlik önerisi:** Her kaynak için aynı kümedeki en benzer 3 kaynak bulunur.

Rastgelelik tohumu sabit olduğundan aynı veri her zaman aynı sonucu verir.

### Eğitilmiş model: bilim alanı tahmini

Kümelemeye ek olarak, her kaynağın **hangi bilim alanına ait olduğunu** tahmin eden, gerçekten
eğitilmiş bir model var (denetimli öğrenme, Çok Terimli Naive Bayes). Eğitilmiş model
`model/alan_modeli.json` dosyasında hazır gelir. Yeniden eğitmek için:

```bash
python egit.py                  # alan başına 600 yayın (yaklaşık 1-2 dakika)
python egit.py --ornek 800      # daha fazla veriyle
python egit.py --yeniden-indir  # eğitim verisini baştan indir
```

Betik şunları yapar:
1. OpenAlex'ten 26 bilim alanının her birinden, özeti olan rastgele yayınları indirir (etiket = OpenAlex'in verdiği alan).
2. Veriyi %80 eğitim, %20 test olarak ayırır (her alandan eşit oranda).
3. Yumuşatma katsayısını (alfa) ayrı bir doğrulama verisiyle seçer ve öğrenme eğrisini çıkarır.
4. Modeli, hiç görmediği test verisiyle sınar: doğruluk, kesinlik, duyarlılık, F1, karmaşıklık matrisi.
5. Modeli `model/alan_modeli.json`, tüm sonuçları `model/egitim_raporu.json` dosyasına yazar.

Mevcut model sonuçları (15.600 yayın, 26 sınıf):

| Ölçüt | Değer |
|---|---|
| Test doğruluğu | %55,3 (rastgele tahmin: %3,8) |
| Doğru alan ilk 3 tahminde | %78,3 |
| Makro F1 | %55,4 |
| En iyi tanınan alanlar | Veterinerlik, Diş Hekimliği, Yer ve Gezegen Bilimleri |
| En zor alanlar | Sosyal Bilimler, Tarım ve Biyoloji, İşletme ve Yönetim |

Uygulama ayrıca her aramada modelin tahminini OpenAlex'in kendi etiketiyle karşılaştırır (canlı doğrulama).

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
yz_analiz.py         Yapay zekâ: TF-IDF + K-Means konu kümeleme, istatistikler, model kullanımı
egit.py              Bilim alanı modelini eğitir ve test eder
model/               Eğitilmiş model ve eğitim raporu
openalex_client.py   OpenAlex API istemcisi (sayfalama, tekrar deneme)
templates/index.html Arayüz
baslat.bat / .sh     Tek tıkla kurulum ve çalıştırma
```

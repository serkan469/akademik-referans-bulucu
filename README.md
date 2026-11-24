# Akademik Referans Bulucu

Bir akademisyenin **son 1 yılda yayımladığı eserlerde kullandığı kaynakları** (referansları)
[OpenAlex](https://openalex.org) açık bilimsel veri tabanından çeken bir web uygulaması.

- İsme göre akademisyen arama (isteğe bağlı ülke → şehir → kurum filtresi)
- Son 1 yıldaki tüm eserleri ve bu eserlerin referans listelerini toplama
- Referansları **kaç eserde kullanıldığına** göre sıralama
- Sonuçları TXT veya **Excel'de açılan CSV** olarak indirme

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
openalex_client.py   OpenAlex API istemcisi (sayfalama, tekrar deneme)
templates/index.html Arayüz
baslat.bat / .sh     Tek tıkla kurulum ve çalıştırma
```

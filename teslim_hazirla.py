"""
TESLİM KLASÖRÜNÜ HAZIRLAMA
==========================
Doç. Dr. Remzi Başar'ın "Bilimsel Araştırma Ödevi Teslim Kılavuzu"na uygun klasör yapısını oluşturur:

    YBS311_<grup no>_<KONU>/
        YBS311_<grup no>_<KONU>.docx   <- ödev metni (Word dosyasını siz koyarsınız, adı klasörle AYNI olmalı)
        Kaynakça/                        <- atıf yapılan tüm kaynakların PDF'leri ("Soyad_Yıl.pdf")
        Kod/                             <- uygulamanın kodları ve çalışması için gerekli dosyalar
        Veri-Analiz/                     <- ağ deneyleri, toplu kontrol ve model eğitimi sonuçları
        Görsel/                          <- ekran görüntüleri, grafikler (isteğe bağlı)

Kurala göre YEREL YAPAY ZEKÂ MODELİ teslim klasörüne KONMAZ; raporda indirme linki verilir.
Bu yüzden model/ klasöründeki model dosyaları Kod klasörüne kopyalanmaz. Uygulama hocanın
bilgisayarında ilk açıldığında modelleri indirme linkinden kendisi indirir.

Kullanım:
    python teslim_hazirla.py --grup 11 --konu "ATIF ARAMA"
    python teslim_hazirla.py --grup 01 --konu "AKADEMIK REFERANS" --ogretim NÖ   (YBS311_NÖ_01_... biçimi)
    python teslim_hazirla.py --grup 11 --konu "ATIF ARAMA" --hedef "C:\\Users\\Ben\\Desktop"
"""
import argparse
import os
import shutil
import sys

PROJE = os.path.dirname(os.path.abspath(__file__))
MODEL_LINKI = "https://github.com/serkan469/akademik-referans-bulucu/tree/main/model"

# Kod klasörüne kopyalanacaklar (model dosyaları, sanal ortam, önbellek ve ölçüm çıktıları hariç)
KOD_DOSYALARI = [
    "app.py", "openalex_client.py", "veri_kaynaklari.py", "yz_analiz.py", "ag_olcum.py",
    "egit.py", "deney.py", "toplu_kontrol.py", "teslim_hazirla.py",
    "requirements.txt", "README.md", ".gitignore",
    "baslat.bat", "baslat.sh", "egit.bat", "deney.bat", "test.bat",
]
KOD_KLASORLERI = ["templates", "tests"]
# Veri-Analiz klasörüne kopyalanacak sonuç dosyaları
ANALIZ_UZANTILARI = (".json", ".csv")


def klasor_adi(grup: str, konu: str, ogretim: str = "") -> str:
    # Türkçe büyük harf: i -> İ, ı -> I
    konu = " ".join(konu.split()).replace("i", "İ").replace("ı", "I").upper()
    yasak = '\\/:*?"<>|'
    konu = "".join(c for c in konu if c not in yasak)
    if len(konu) > 40:
        print(f"UYARI: Konu adı {len(konu)} karakter; kılavuz en fazla 40 karakter öneriyor. "
              f"Birkaç anahtar kelimeye kısaltın.")
    grup = grup.zfill(2)
    return f"YBS311_{ogretim}_{grup}_{konu}" if ogretim else f"YBS311_{grup}_{konu}"


def main():
    ayrac = argparse.ArgumentParser(description="Ödev teslim klasörünü kılavuza uygun şekilde hazırlar")
    ayrac.add_argument("--grup", required=True, help="grup listesindeki sıra numarası (ör. 11)")
    ayrac.add_argument("--konu", required=True, help='konu başlığı ya da anahtar kelimeler (ör. "ATIF ARAMA")')
    ayrac.add_argument("--ogretim", default="", choices=["", "NÖ", "İÖ"], help="öğretim türü (kılavuzdaki YBS311_NÖ_01_ biçimi için)")
    ayrac.add_argument("--hedef", default=os.path.dirname(PROJE), help="teslim klasörünün oluşturulacağı yer")
    arg = ayrac.parse_args()

    ad = klasor_adi(arg.grup, arg.konu, arg.ogretim)
    kok = os.path.join(arg.hedef, ad)
    if os.path.exists(kok):
        print(f"HATA: {kok} zaten var. Üzerine yazmamak için işlem durduruldu.")
        return 1

    for alt in ("Kaynakça", "Kod", "Veri-Analiz", "Görsel"):
        os.makedirs(os.path.join(kok, alt))

    kod = os.path.join(kok, "Kod")
    for d in KOD_DOSYALARI:
        if os.path.exists(os.path.join(PROJE, d)):
            shutil.copy2(os.path.join(PROJE, d), os.path.join(kod, d))
    for k in KOD_KLASORLERI:
        shutil.copytree(os.path.join(PROJE, k), os.path.join(kod, k), ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(os.path.join(kod, "model"))
    with open(os.path.join(kod, "model", "MODEL_INDIRME_LINKI.txt"), "w", encoding="utf-8") as f:
        f.write("Yerel yapay zekâ modelleri teslim klasörüne konmamıştır (kılavuz gereği).\n"
                f"İndirme linki: {MODEL_LINKI}\n\n"
                "Uygulama (baslat.bat) ilk açılışta modelleri bu adresten otomatik indirir.\n"
                "Elle indirmek için ana_alan_modeli.json, alan_modeli.json, egitim_raporu.json ve\n"
                "ag_modeli.json dosyalarını bu klasöre koymanız yeterlidir.\n"
                "")

    analiz = os.path.join(kok, "Veri-Analiz")
    kopyalanan = []
    veri = os.path.join(PROJE, "veri")
    if os.path.isdir(veri):
        for d in sorted(os.listdir(veri)):
            if d.endswith(ANALIZ_UZANTILARI):
                shutil.copy2(os.path.join(veri, d), os.path.join(analiz, d))
                kopyalanan.append(d)
    rapor = os.path.join(PROJE, "model", "egitim_raporu.json")
    if os.path.exists(rapor):
        shutil.copy2(rapor, os.path.join(analiz, "model_egitim_raporu.json"))
        kopyalanan.append("model_egitim_raporu.json")

    print(f"\nTeslim klasörü hazırlandı:\n  {kok}\n")
    print("İçerik:")
    print(f"  Kod/          uygulama kodları (model dosyaları hariç; indirme linki: {MODEL_LINKI})")
    print(f"  Veri-Analiz/  {len(kopyalanan)} sonuç dosyası")
    print("  Kaynakça/     BOŞ: atıf yapılan tüm kaynakların PDF'lerini 'Soyad_Yıl.pdf' adıyla koyun")
    print("  Görsel/       BOŞ: ekran görüntülerini ve grafikleri koyun (isteğe bağlı)")
    print(f"\nSON ADIM: Word dosyasını şu adla klasörün içine koyun:\n  {ad}.docx")
    print("\nKontrol listesi (kılavuz):")
    print("  [ ] Word dosyasının adı klasör adıyla birebir aynı, biçimi .docx (PDF geçersiz)")
    print("  [ ] Kapak ve içindekiler yok; başlık, Grup No, 'Ad Soyad - yoklama sıra no', Özet, Anahtar Kelimeler")
    print("  [ ] Kaynakçadaki her kaynağa metin içinde (Soyad, Yıl: sayfa) biçiminde en az bir atıf var")
    print("  [ ] Kişi başı en az 10, web hariç; en az yarısı yabancı kaynak; hepsinin PDF'i Kaynakça klasöründe")
    print("  [ ] Tek bir Kaynakça bölümü ve tek bir Kaynakça klasörü (kişi bazlı klasör YASAK)")
    print("  [ ] Raporda model indirme linki ve uygulamanın nasıl çalıştırılacağı yazılı")
    return 0


if __name__ == "__main__":
    sys.exit(main())

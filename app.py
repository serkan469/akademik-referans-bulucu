"""
Akademik Referans Bulucu - Flask Uygulaması

Çalıştırma:
    Windows      : baslat.bat dosyasına çift tıklayın
    macOS / Linux: ./baslat.sh
    Elle         : python app.py   -> tarayıcıda http://127.0.0.1:5000 açılır
"""
import glob
import json
import os
import re
import threading
import traceback
import webbrowser

from flask import Flask, jsonify, render_template, request

from openalex_client import KotaDoldu, OpenAlexClient, days_ago
from yz_analiz import analiz_et
from ag_olcum import ag_testi, trafik_ozeti
from veri_kaynaklari import birlestir, dogrulanamayanlari_coz, tekrarlari_birlestir

# ============================================================
# ⚙️  AYARLAR
# ============================================================
# OpenAlex'e kendinizi tanıtmak için e-posta (zorunlu değil, ama
# yazarsanız istekler daha hızlı/stabil "polite pool"dan karşılanır).
# Buraya yazabilir ya da OPENALEX_MAILTO ortam değişkeni ile verebilirsiniz.
MAILTO = os.environ.get("OPENALEX_MAILTO", "")
# İsteğe bağlı OpenAlex API anahtarı (yoksa boş bırakın)
API_KEY = os.environ.get("OPENALEX_API_KEY", "")

HOST = os.environ.get("HOST", "127.0.0.1")   # Sadece bu bilgisayardan erişim
PORT = int(os.environ.get("PORT", "5000"))
MAX_REFERENCES = int(os.environ.get("MAX_REFERENCES", "1000"))
# ============================================================

app = Flask(__name__)
app.json.ensure_ascii = False
client = OpenAlexClient(mailto=MAILTO, api_key=API_KEY)
_institutions_cache: dict = {}


# ------------------------------------------------------------------ #
#  SAYFALAR                                                            #
# ------------------------------------------------------------------ #
@app.route("/")
def index():
    return render_template("index.html")


# ------------------------------------------------------------------ #
#  API: Kurumlar (ülkeye göre)                                        #
# ------------------------------------------------------------------ #
@app.route("/api/institutions")
def api_institutions():
    country = request.args.get("country", "").strip().upper()
    if not country:
        return jsonify({"error": "Ülke kodu gerekli"}), 400
    if not re.fullmatch(r"[A-Z]{2}", country):
        return jsonify({"error": "Geçersiz ülke kodu."}), 400

    if country not in _institutions_cache:
        try:
            _institutions_cache[country] = client.get_institutions_by_country(country)
        except KotaDoldu as exc:
            return jsonify({"error": str(exc)}), 429
        except Exception as exc:
            return jsonify({"error": f"Kurum listesi alınamadı: {exc}"}), 502

    return jsonify({"institutions": _institutions_cache[country]})


# ------------------------------------------------------------------ #
#  API: Yazar Arama                                                    #
# ------------------------------------------------------------------ #
@app.route("/api/search")
def api_search():
    name = request.args.get("name", "").strip()
    institution_id = request.args.get("institution_id", "").strip()
    country = request.args.get("country", "").strip()

    if not name:
        return jsonify({"error": "Akademisyen adı boş olamaz."}), 400
    if len(name) > 150:
        return jsonify({"error": "Akademisyen adı çok uzun."}), 400
    if country and not re.fullmatch(r"[A-Za-z]{2}", country):
        return jsonify({"error": "Geçersiz ülke kodu."}), 400
    # Tek kurum ya da şehir seçildiğinde o şehirdeki kurumlar: "I1|I2|..." (en fazla 50)
    if institution_id and not re.fullmatch(r"I?\d{3,12}(\|I?\d{3,12}){0,49}",
                                           institution_id.upper().replace("HTTPS://OPENALEX.ORG/", "")):
        return jsonify({"error": "Geçersiz kurum kimliği."}), 400

    try:
        authors = client.search_authors(name, institution_id=institution_id, country=country)
        return jsonify({"authors": authors, "count": len(authors)})
    except KotaDoldu as exc:
        return jsonify({"error": str(exc)}), 429
    except Exception as exc:
        return jsonify({"error": f"OpenAlex erişim hatası: {exc}"}), 502


# ------------------------------------------------------------------ #
#  API: Referans Getir                                                 #
# ------------------------------------------------------------------ #
@app.route("/api/references")
def api_references():
    author_id = request.args.get("author_id", "").strip()
    if not author_id:
        return jsonify({"error": "Yazar ID gerekli."}), 400
    # Sadece OpenAlex yazar kimlikleri kabul edilir (ör. A5007768129 veya virgülle en fazla 10 tane)
    if not re.fullmatch(r"(A?\d{4,12})(,A?\d{4,12}){0,9}", author_id.upper()):
        return jsonify({"error": "Geçersiz yazar kimliği."}), 400

    try:
        days = int(request.args.get("days", "365"))
    except ValueError:
        days = 365
    days = max(30, min(days, 3650))  # 1 ay ile 10 yıl arası
    from_date = days_ago(days)

    client.log_baslat()  # bu aramanın ağ trafiğini kaydet
    try:
        # 1) Seçilen dönemdeki eserlerin tamamını çek
        works = client.get_author_works(author_id, from_date=from_date)

        if not works:
            return jsonify({
                "works": [],
                "references": [],
                "stats": {"total_works": 0, "total_ref_ids": 0, "unique_refs": 0, "capped": False},
                "analysis": None,
                "from_date": from_date,
                "days": days,
                # Dönemde eser yoksa kullanıcıya en son eserin tarihini söyleyelim
                "latest": client.get_latest_work(author_id),
                "network": trafik_ozeti(client.log_al()),
            })

        # 2) Kaynakçaları OpenAlex + Crossref (+ yedek Semantic Scholar) üzerinden birleştir.
        #    Aynı eser farklı kaynaklardan gelse de tek kayıt olur (DOI -> OpenAlex kimliği).
        kaynaklar = {k.strip().upper() for k in request.args.get("sources", "OA,CR,S2").split(",")}
        birlesim = birlestir(client, works, crossref="CR" in kaynaklar, semantic_scholar="S2" in kaynaklar)
        usage, koken = birlesim["usage"], birlesim["koken"]

        work_summaries = []
        for w in works:
            wid = (w.get("id") or "").replace("https://openalex.org/", "")
            authors = w.get("authorships") or []
            loc = w.get("primary_location") or {}
            src = loc.get("source") or {}
            work_summaries.append({
                "id": wid,
                "title": w.get("title") or "Başlıksız",
                "year": w.get("publication_year") or "",
                "date": w.get("publication_date") or "",
                "type": w.get("type") or "",
                "journal": src.get("display_name") or "",
                "doi": w.get("doi") or "",
                "ref_count": birlesim["eser_ref"].get(wid, 0),
                "ref_count_openalex": len(set(w.get("referenced_works") or [])),
                "authors": [((a.get("author") or {}).get("display_name") or "") for a in authors[:3]],
            })

        # 3) En çok kullanılan referanslar önce gelecek şekilde sırala.
        #    (Eşitlikte ID'ye göre sıralanır, böylece sonuç her seferinde aynı olur.)
        ordered = sorted(usage.items(), key=lambda kv: (-kv[1], kv[0]))
        total_unique = len(ordered)
        capped_ids = [rid for rid, _ in ordered[:MAX_REFERENCES]]

        # 4) Referans detaylarını (tek tip, OpenAlex biçiminde) çek; kullanım ve köken bilgisini ekle
        references = client.get_works_by_ids(capped_ids)

        # 5) Düz metin (DOI'siz) kaynakları bilinen kayıtlarla ya da başlık aramasıyla eşleştir;
        #    yeni bulunanların ayrıntılarını da aynı tek tip biçimde getir
        yeni = dogrulanamayanlari_coz(client, birlesim, references)
        if yeni:
            references += client.get_works_by_ids(yeni)
        # 6) OpenAlex'teki çift kayıtları (aynı eser, farklı DOI) tek kayıtta birleştir
        references = tekrarlari_birlestir(birlesim, references)
        for ref in references:
            ref["used_in"] = usage.get(ref["id"], 0)
            ref["sources"] = [k for k in ("OA", "CR", "S2") if k in koken.get(ref["id"], ())]
        references.sort(key=lambda r: (-r["used_in"], r["id"]))
        for w in work_summaries:
            w["ref_count"] = birlesim["eser_ref"].get(w["id"], w["ref_count"])
        total_unique = len(usage)

        return jsonify({
            "works": work_summaries,
            "references": references,
            "stats": {
                "total_works": len(works),
                "total_ref_ids": sum(usage.values()),
                "unique_refs": total_unique,
                "shown_refs": len(references),
                "capped": total_unique > MAX_REFERENCES,
                "works_capped": len(works) >= 1000,  # yazarın dönemdeki yayınları 1000 ile sınırlı
                # Yayınların çoğu veri seti / örnek kaydıysa (türü dataset ya da other, başlığı bir adres)
                # bu profil büyük ihtimalle bir kişiye değil, kurum ya da veri yayıncısına aittir
                "dataset_share": round(sum(1 for w in works if w.get("type") in ("dataset", "other")
                                           or (w.get("title") or "").startswith("http")) / len(works), 3),
                "max_refs": MAX_REFERENCES,
            },
            "analysis": analiz_et(references),
            "data_quality": birlesim["kalite"],
            "unverified": birlesim["dogrulanamayan"][:300],
            "network": trafik_ozeti(client.log_al()),
            "from_date": from_date,
            "days": days,
        })

    except KotaDoldu as exc:
        client.log_al()
        return jsonify({"error": str(exc)}), 429
    except Exception as exc:
        client.log_al()
        traceback.print_exc()  # hatanın ayrıntısı sunucu penceresine yazılır
        return jsonify({"error": f"Referans alınamadı: {exc}"}), 502


# ------------------------------------------------------------------ #
#  API: Canlı ağ testi (OSI katmanları)                                #
# ------------------------------------------------------------------ #
@app.route("/api/network-test")
def api_network_test():
    try:
        return jsonify(ag_testi(5))
    except Exception as exc:
        return jsonify({"error": f"Ağ testi yapılamadı: {exc}"}), 502


# ------------------------------------------------------------------ #
#  API: deney.py ile yapılan ağ deneylerinin sonuçları                 #
# ------------------------------------------------------------------ #
@app.route("/api/experiments")
def api_experiments():
    klasor = os.path.join(os.path.dirname(os.path.abspath(__file__)), "veri")
    sonuclar = []
    for yol in sorted(glob.glob(os.path.join(klasor, "ozet_*.json")), reverse=True):
        try:
            with open(yol, encoding="utf-8") as f:
                d = json.load(f)
            d["dosya"] = os.path.basename(yol)
            sonuclar.append(d)
        except (OSError, ValueError):
            continue
    return jsonify({"runs": sonuclar})


def _open_browser(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:
        pass


if __name__ == "__main__":
    # Model dosyaları yoksa (ör. teslim klasöründen çalıştırılıyorsa) indirme linkinden indir
    from yz_analiz import modelleri_indir
    modelleri_indir()
    url = f"http://127.0.0.1:{PORT}"
    print("=" * 60)
    print(" Akademik Referans Bulucu çalışıyor")
    print(f" Tarayıcıda açın: {url}")
    print(" Kapatmak için bu pencerede Ctrl+C'ye basın.")
    print("=" * 60)
    if os.environ.get("NO_BROWSER") != "1":
        threading.Timer(1.2, _open_browser, args=(url,)).start()
    app.run(host=HOST, port=PORT, debug=False)

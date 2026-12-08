"""Rota arayüzü: sunucuda üretilen dört ekran (Sırada, İşler, Talep, Ekip).

Podlar durumsuzdur: kimlik her istekte okunur, oturum sunucuda tutulmaz.
Geliştirme modunda kişi bir çerezle seçilir; üretimde OIDC ile gelen kimlik kullanılır (bkz. README).
"""
from __future__ import annotations

import re
import threading

import httpx
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from markupsafe import Markup

from .. import auth, config, db, esli, fiyat, flow, ilerleme, kurallar, md, modeller, talks
from ..adapters.base import OKUMA_ONBELLEGI, AracHatasi
from ..adapters import kayit_defteri
from ..adapters.kayit_defteri import AnahtarYok, kisi_icin

BURASI = Path(__file__).parent
app = FastAPI(title="Rota")
app.mount("/static", StaticFiles(directory=BURASI / "static"), name="static")
sablon = Jinja2Templates(directory=BURASI / "templates")
sablon.env.filters["md"] = lambda metin: Markup(md.cevir(metin))
sablon.env.tests["bicimli"] = md.bicimli
sablon.env.globals["tutar"] = lambda anahtar: fiyat.yaz(fiyat.kayit_tutari(anahtar))  # token harcamasının yaklaşık dolar karşılığı
auth.ayarlari_denetle()
modeller.liste()  # model listesini arka planda doldurmaya başlar; hiçbir sayfa beklemez
sablon.env.globals["surum"] = int(max(f.stat().st_mtime for f in (BURASI / "static").iterdir()))  # stil ya da betik değişince tarayıcı önbelleği yenilensin


class GirisGerekli(Exception):
    pass


def kimlik(request: Request) -> dict:
    kid = auth.kisi_oku(request.cookies)
    k = auth.kisi_var_mi(kid) if kid else None
    if k:
        return k
    if auth.MOD != "dev":
        raise GirisGerekli()
    return db.tek("select id, ad from kisi where id <> %s order by id limit 1", config.AGENT_USER)


def ortak(request: Request, ekran: str) -> dict:
    kisi = kimlik(request)
    g = kisi_icin(kisi["id"])
    proje_ad = g.proje_adlari()
    projeler = sorted(proje_ad)
    proje = request.cookies.get("rota_proje")
    if proje not in projeler:
        proje = projeler[0] if projeler else ""
    gruplar = [r["ad"] for r in db.sorgu("select g.ad from grup g join grup_uye u on u.proje = g.proje and u.adim = g.adim where u.kisi = %s and g.proje = %s", kisi["id"], proje)]
    return {
        "request": request, "ekran": ekran, "kisi": kisi, "g": g, "projeler": projeler, "proje": proje, "proje_ad": proje_ad, "proje_adi": proje_ad.get(proje, proje), "gruplarim": gruplar,
        "kisiler": db.sorgu("select id, ad from kisi where id <> %s order by ad", config.AGENT_USER),
        "mesaj": request.query_params.get("mesaj", ""), "hata": request.query_params.get("hata", ""),
        "urun": g.urun, "urunler": getattr(g, "urunler", None) or {"issue": g.urun, "docs": g.urun, "code": g.urun}, "sirada_sayisi": len(flow.bekleyenler(g, kisi["id"])),
        "gelistirme": auth.MOD == "dev",
    }


def don(yol: str, *, mesaj: str = "", hata: str = "") -> RedirectResponse:
    ek = f"mesaj={quote(mesaj)}" if mesaj else (f"hata={quote(hata)}" if hata else "")
    yol, _, capa = yol.partition("#")  # sorgu, sayfa içi çapadan önce gelir
    return RedirectResponse(yol + (("&" if "?" in yol else "?") + ek if ek else "") + ("#" + capa if capa else ""), status_code=303)


@app.middleware("http")
async def kalici_onbellek(request: Request, call_next):
    """Sürüm numarasıyla istenen stil ve betik dosyaları tarayıcıda kalıcı tutulur; sayfa geçişlerinde yeniden sorulmaz.
    Sayfa gösteren isteklerde iş aracından yapılan okumalar birkaç saniye önbelleğe alınır."""
    OKUMA_ONBELLEGI.set(request.method == "GET")  # yalnızca sayfa gösterirken; değiştiren istekler aracı taze okur
    yanit = await call_next(request)
    if request.url.path.startswith("/static/") and "v" in request.query_params and yanit.status_code == 200:
        yanit.headers["cache-control"] = "public, max-age=31536000, immutable"
    return yanit


@app.exception_handler(AnahtarYok)
async def anahtar_yok(request: Request, exc: AnahtarYok) -> RedirectResponse:
    return RedirectResponse("/hesap", status_code=303)


@app.exception_handler(GirisGerekli)
async def giris_gerekli(request: Request, exc: GirisGerekli) -> Response:
    if "text/html" not in request.headers.get("accept", ""):  # arka plan istekleri: sayfa yeniden girişe yönlenir
        return JSONResponse({"giris": True}, status_code=401, headers={"x-rota-giris": "1"})
    sonra = request.url.path + ("?" + request.url.query if request.url.query else "") if request.method == "GET" else ""
    return RedirectResponse("/giris" + (f"?sonra={quote(sonra, safe='')}" if sonra else ""), status_code=303)


def _taban(request: Request) -> str:
    return auth.DIS_ADRES or str(request.base_url).rstrip("/")


def _cerez(yanit: Response, request: Request, ad: str, deger: str, omur: int) -> None:
    yanit.set_cookie(ad, deger, httponly=True, samesite="lax", max_age=omur, secure=_taban(request).startswith("https://"))


def _giris_sayfasi(request: Request, baslik: str, aciklama: str, *, hata: bool = False, kod: int = 200, sonra: str = "") -> HTMLResponse:
    # reddedilen giriş: sağlayıcıdaki oturum açık kaldığından önce o kapatılır, yoksa aynı hesapla yeniden reddedilir
    git = "/giris/git" + (f"?sonra={quote(sonra, safe='')}" if sonra else "")
    return sablon.TemplateResponse(request, "giris.html", {"request": request, "baslik": baslik, "aciklama": aciklama, "hata": hata, "baska": kod == 403,
                                                           "git": git, "saglayici": auth.SAGLAYICI_ADI}, status_code=kod)


@app.get("/giris")
def giris(request: Request, sonra: str = ""):
    """Rota'nın kendi giriş sayfası: kimlik sağlayıcısına tek düğmeyle gidilir."""
    if auth.MOD == "dev":
        return RedirectResponse("/sirada", status_code=303)
    kid = auth.kisi_oku(request.cookies)
    if kid and auth.kisi_var_mi(kid):  # zaten giriş yapılmış
        return RedirectResponse(auth.guvenli_yol(sonra), status_code=303)
    return _giris_sayfasi(request, "Rota'ya giriş", "Kurum hesabınızla devam edebilirsiniz.", sonra=auth.guvenli_yol(sonra) if sonra else "")


@app.get("/giris/git")
def giris_git(request: Request, sonra: str = ""):
    if auth.MOD == "dev":
        return RedirectResponse("/sirada", status_code=303)
    try:
        adres, durum = auth.giris_adresi(_taban(request) + "/giris/don", sonra)
    except (httpx.HTTPError, auth.GirisHatasi, KeyError):
        return _giris_sayfasi(request, "Giriş şu anda yapılamıyor", "Kimlik sağlayıcısına ulaşılamadı. Bir süre sonra yeniden deneyebilirsiniz.", hata=True, kod=503, sonra=sonra)
    r = RedirectResponse(adres, status_code=303)
    _cerez(r, request, auth.DURUM_CEREZI, durum, 600)
    return r


@app.get("/giris/don")
def giris_don(request: Request, code: str = "", state: str = "", error: str = ""):
    if auth.MOD == "dev":
        return RedirectResponse("/sirada", status_code=303)
    try:
        if error:
            raise auth.GirisHatasi("Kimlik sağlayıcısı girişi onaylamadı.")
        sonuc = auth.girisi_tamamla(code, state, request.cookies.get(auth.DURUM_CEREZI), _taban(request) + "/giris/don")
    except auth.GirisHatasi as e:
        return _giris_sayfasi(request, "Giriş tamamlanamadı", str(e), hata=True, kod=403)
    except httpx.HTTPError:
        return _giris_sayfasi(request, "Giriş şu anda yapılamıyor", "Kimlik sağlayıcısına ulaşılamadı. Bir süre sonra yeniden deneyebilirsiniz.", hata=True, kod=503)
    db.denetle(sonuc.kisi, "giris", "oidc")
    r = RedirectResponse(sonuc.sonra, status_code=303)
    _cerez(r, request, auth.CEREZ, auth.oturum_cerezi(sonuc.kisi), auth.OMUR)
    _cerez(r, request, auth.BELIRTEC_CEREZI, sonuc.kimlik_belirteci, auth.OMUR)
    r.delete_cookie(auth.DURUM_CEREZI)
    return r


@app.get("/cikis")
def cikis(request: Request) -> RedirectResponse:
    if auth.MOD == "dev":
        return RedirectResponse("/sirada", status_code=303)
    r = RedirectResponse(auth.cikis_adresi(request.cookies.get(auth.BELIRTEC_CEREZI), _taban(request) + "/cikildi"), status_code=303)
    r.delete_cookie(auth.CEREZ)
    r.delete_cookie(auth.BELIRTEC_CEREZI)
    return r


@app.get("/cikildi", response_class=HTMLResponse)
def cikildi(request: Request):
    return _giris_sayfasi(request, "Oturumunuz kapatıldı", "Rota'yı yeniden kullanmak için giriş yapabilirsiniz.")


def _hesap_baglami(kisi: dict) -> list[dict]:
    eksik, urun = set(kayit_defteri.eksik_anahtarlar(kisi["id"])), kayit_defteri.urun_adlari()
    return [{"rol": rol, "ad": ad, "urun": urun[rol], "var": rol not in eksik} for rol, ad in kayit_defteri.ROLLER]


@app.get("/hesap", response_class=HTMLResponse)
def hesap(request: Request):
    """Kişinin araçlara kendi adına bağlanması: iş, belge ve kod sağlayıcısı için ayrı erişim anahtarı tanımlar."""
    kisi = kimlik(request)
    return sablon.TemplateResponse(request, "hesap.html", {"request": request, "kisi": kisi, "roller": _hesap_baglami(kisi),
                                                           "mesaj": request.query_params.get("mesaj", ""), "hata": request.query_params.get("hata", "")})


@app.post("/hesap")
async def hesap_kaydet(request: Request):
    kisi = kimlik(request)
    form = await request.form()
    yazilan = [rol for rol, _ in kayit_defteri.ROLLER if str(form.get(f"anahtar_{rol}", "")).strip()]
    for rol in yazilan:  # boş bırakılan alanın tanımlı anahtarı olduğu gibi kalır
        db.calistir("insert into kisi_anahtar (kisi, arac, anahtar) values (%s, %s, %s) on conflict (kisi, arac) do update set anahtar = excluded.anahtar",
                    kisi["id"], rol, str(form.get(f"anahtar_{rol}")).strip())
        db.denetle(kisi["id"], "arac_anahtari", rol, urun=config.PROVIDERS[rol])
    if kayit_defteri.eksik_anahtarlar(kisi["id"]):
        return RedirectResponse("/hesap?hata=" + quote("Devam edebilmek için üç erişim anahtarının da tanımlı olması gerekiyor."), status_code=303)
    return RedirectResponse("/hesap?mesaj=" + quote("Kaydedildi" if yazilan else "Değişiklik yapılmadı"), status_code=303)


@app.get("/")
def kok() -> RedirectResponse:
    return RedirectResponse("/sirada", status_code=303)


@app.post("/kisi")
def kisi_sec(kisi: str = Form(...), geri: str = Form("/sirada")) -> RedirectResponse:
    if auth.MOD != "dev":  # kişi değiştirme yalnızca geliştirme modunda vardır
        return RedirectResponse("/sirada", status_code=303)
    r = RedirectResponse(geri, status_code=303)
    r.set_cookie("rota_kisi", kisi, httponly=True, samesite="lax")
    return r


@app.post("/proje")
def proje_sec(proje: str = Form(...), geri: str = Form("/isler")) -> RedirectResponse:
    r = RedirectResponse(geri, status_code=303)
    r.set_cookie("rota_proje", proje, httponly=True, samesite="lax")
    return r


def _liste_izi(g, kisi: str, proje: str, ekran: str) -> str:
    """Bir ekranın gösterdiği işlerin özeti; değiştiğinde açık sayfa kendini yeniler."""
    parca = []
    for k, st in flow.islerim(g, kisi):
        bende = bool(flow.ADIMLAR[st["adim"]][1]) and flow.grup_uyesi(st["proje"], st["adim"], kisi) and st.get("devralan") in (None, "", kisi)
        if st.get("takildi"):
            bende = flow.takilma_sorumlusu(st) == kisi
        if (ekran == "sirada" and bende) or (ekran == "isler" and st["proje"] == proje):
            parca.append(f"{k.anahtar}:{st['adim']}:{st.get('adim_zamani', '')}:{st.get('devralan') or ''}:{'takildi' if st.get('takildi') else ''}")
    return "|".join(sorted(parca))


@app.get("/iz/{ekran}")
def liste_izi(request: Request, ekran: str):
    c = ortak(request, ekran)
    try:
        return JSONResponse({"iz": _liste_izi(c["g"], c["kisi"]["id"], c["proje"], ekran) if ekran in ("sirada", "isler") else ""})
    except AracHatasi:
        return JSONResponse({"iz": None})


# -- Sırada ------------------------------------------------------------------
@app.get("/sirada", response_class=HTMLResponse)
def sirada(request: Request, i: int = 0):
    c = ortak(request, "sirada")
    fisler = flow.bekleyenler(c["g"], c["kisi"]["id"])
    i = max(0, min(i, len(fisler) - 1)) if fisler else 0
    calisan = sum(1 for _, st in flow.islerim(c["g"], c["kisi"]["id"]) if not flow.ADIMLAR[st["adim"]][1] and st["adim"] != "tamam")
    c.update(iz=_liste_izi(c["g"], c["kisi"]["id"], c["proje"], "sirada"), son=request.query_params.get("son", ""), fisler=fisler, fis=fisler[i] if fisler else None, sira=i, calisan=calisan, nedenler=flow.RED_NEDENLERI)
    if fisler:
        c.update(_test_baglami(c["g"], fisler[i]["anahtar"]))
    return sablon.TemplateResponse(request, "sirada.html", c)


def _test_baglami(g, anahtar: str, st: dict | None = None) -> dict:
    """Test dökümü: spec maddesi başına testler (kod onayı ve sonrası) ve ajanın geçiremediği testler (ajan tamamlayamadıysa)."""
    try:
        st = st or flow.oku(g, anahtar)
        dokum = flow.test_dokumu(st, g.sayfa_oku(st["proje"], st["spec_sayfa"]) or "") if st.get("spec_sayfa") and st.get("kanit") else []
        kalan = [{"kod_tabani": kt, **t} for kt, t in (st.get("kalan_testler") or {}).items() if t.get("yeni") or t.get("kalan")] if st.get("adim") in ("yardim", "kod") else []
        return {"test_dokumu": dokum, "kalan_testler": kalan, "uygulanan_kurallar": flow.uygulanan_kurallar(st)}
    except (AracHatasi, KeyError):
        return {"test_dokumu": [], "kalan_testler": [], "uygulanan_kurallar": []}


EYLEMLER = {
    "spec_onayla": (flow.spec_onayla, "Onaylandı"), "kod_onayla": (flow.kod_onayla, "Onaylandı"), "devral": (flow.devral, "Devralındı"),
    "geri_ver": (flow.geri_ver, "Ajana geri verildi"), "yeniden_dene": (flow.yeniden_dene, "Ajan yeniden başlatıldı"), "release_al": (flow.release_al, "Release alındı"), "uat_gecti": (flow.uat_gecti, "Tamamlandı"),
}


# -- Düzenleme: devralan mühendis dalı Rota'nın içinde düzenler ---------------
def _duzenleme(request: Request, anahtar: str):
    """Düzenleme ekranının ortak denetimi: iş var, kişi devralmış, dal duruyor. (bağlam, durum, hata) döner."""
    c = ortak(request, "isler")
    g, kisi = c["g"], c["kisi"]["id"]
    try:
        k, st = g.kayit(anahtar), flow.oku(g, anahtar)
    except AracHatasi:
        return c, None, "Bu iş bulunamadı ya da görüntüleme yetkiniz bulunmuyor."
    if st.get("devralan") != kisi:
        return c, None, "Kodu düzenleyebilmek için önce işi devralmanız gerekiyor."
    c.update(k=k, st=st)
    return c, st, ""


def _agac(dalda: dict[str, str], anada: dict[str, str], acik: str) -> list[dict]:
    """Dalın klasör ağacı. Her dosya ana dala göre durumunu taşır: eklendi, degisti, silindi ya da boş. Klasörler önce, sonra dosyalar."""
    durum = {y: ("eklendi" if y not in anada else ("degisti" if anada[y] != dalda[y] else "")) for y in dalda} | {y: "silindi" for y in anada if y not in dalda}
    kok: dict = {"klasor": {}, "dosya": []}
    for yol in sorted(durum):
        dugum, parcalar = kok, yol.split("/")
        for ad in parcalar[:-1]:
            dugum = dugum["klasor"].setdefault(ad, {"klasor": {}, "dosya": []})
        dugum["dosya"].append({"ad": parcalar[-1], "yol": yol, "durum": durum[yol], "secili": yol == acik})

    def cevir(dugum: dict, on: str) -> tuple[list[dict], int]:
        cikti, degisen = [], 0
        for ad in sorted(dugum["klasor"]):
            cocuk, n = cevir(dugum["klasor"][ad], f"{on}{ad}/")
            cikti.append({"klasor": True, "ad": ad, "yol": f"{on}{ad}", "cocuk": cocuk, "degisen": n, "acik": bool(n) or acik.startswith(f"{on}{ad}/")})
            degisen += n
        cikti += dugum["dosya"]
        return cikti, degisen + sum(1 for d in dugum["dosya"] if d["durum"])

    return cevir(kok, "")[0]


def _guvenli_yol(yol: str) -> str:
    yol = yol.strip().strip("/")
    if not yol or ".." in yol.split("/") or yol.startswith(".git/") or len(yol) > 300:
        raise ValueError("Bu dosya yolu geçerli değil.")
    return yol


@app.get("/is/{anahtar}/duzenle", response_class=HTMLResponse)
def duzenle(request: Request, anahtar: str, kt: str = "", yol: str = "", mesaj: str = ""):
    c, st, hata = _duzenleme(request, anahtar)
    if hata:
        return don(f"/is/{anahtar}", hata=hata)
    g, proje = c["g"], st["proje"]
    kt = kt if kt in st["kod_tabanlari"] else st["kod_tabanlari"][0]
    try:  # yalnızca dosya listeleri alınır; içerik yalnızca açılan dosya için okunur
        dalda = g.agac(proje, kt, st["dal"])
        anada = g.agac(proje, kt)
    except AracHatasi:
        return don(f"/is/{anahtar}", hata="Bu işin dalı henüz oluşturulmadı; ajan kodu hazırladıktan sonra düzenleme yapılabilir.")
    degisen = {y for y in dalda if anada.get(y) != dalda[y]}
    yeni = bool(yol) and yol not in dalda
    sohbet = esli.mesajlar(anahtar, c["kisi"]["id"])
    for m in sohbet:
        for i in m["izler"] or []:
            if i.get("tur") == "degisiklik":
                i["fark"] = esli.fark(i["eski"], i["yeni"])
    c.update(sohbet=sohbet, yanitsiz=bool(sohbet) and sohbet[-1]["kim"] == "kisi")
    c.update(model_listesi=modeller.liste(), kod_modeli=modeller.sec("kod", st.get("modeller"), proje))
    taslak = db.tek("select icerik from duzenleme_taslak where kayit = %s and kisi = %s and kod_tabani = %s and yol = %s", anahtar, c["kisi"]["id"], kt, yol) if yol else None
    dal_icerik = (g.dosya_oku(proje, kt, yol, st["dal"]) or "") if yol in dalda else ""
    ana_icerik = (dal_icerik if dalda.get(yol) == anada[yol] else g.dosya_oku(proje, kt, yol) or "") if yol in anada else ""
    c.update(dal_icerik=dal_icerik, ana_icerik=ana_icerik, anada_var=yol in anada)
    c.update(kt=kt, yol=yol, yeni=yeni, icerik=taslak["icerik"] if taslak else dal_icerik, mesaj=mesaj, degisen=sorted(degisen), silinen=sorted(set(anada) - set(dalda)),
             dosyalar=sorted(dalda), agac=_agac(dalda, anada, yol))
    return sablon.TemplateResponse(request, "duzenle.html", c)


def _taslak_sil(anahtar: str, kisi: str, kt: str, yol: str) -> None:
    db.calistir("delete from duzenleme_taslak where kayit = %s and kisi = %s and kod_tabani = %s and yol = %s", anahtar, kisi, kt, yol)


@app.post("/is/{anahtar}/duzenle/taslak")
def duzenle_taslak(request: Request, anahtar: str, kt: str = Form(...), yol: str = Form(...), icerik: str = Form("")):
    """Yazılanı hemen sunucuda saklar; dala işlenmez. Tarayıcı kapansa da kaybolmaz."""
    c, st, hata = _duzenleme(request, anahtar)
    if hata or kt not in st["kod_tabanlari"]:
        return JSONResponse({"ok": False, "hata": hata or "Bu kod tabanı bu işin parçası değil."}, status_code=403)
    try:
        yol = _guvenli_yol(yol)
    except ValueError as e:
        return JSONResponse({"ok": False, "hata": str(e)}, status_code=400)
    db.calistir("""insert into duzenleme_taslak (kayit, kisi, kod_tabani, yol, icerik) values (%s, %s, %s, %s, %s)
                   on conflict (kayit, kisi, kod_tabani, yol) do update set icerik = excluded.icerik, zaman = now()""",
                anahtar, c["kisi"]["id"], kt, yol, icerik.replace("\r\n", "\n"))
    return JSONResponse({"ok": True})


@app.post("/is/{anahtar}/duzenle")
def duzenle_kaydet(request: Request, anahtar: str, kt: str = Form(...), yol: str = Form(...), icerik: str = Form("")):
    """İçeriği dala işler. Düzenleyici bunu kendiliğinden çağırır (x-rota: otomatik) ve JSON alır; betiksiz form gönderimi sayfaya döner."""
    otomatik = request.headers.get("x-rota") == "otomatik"

    def yanit(ok: bool, metin: str, kod: int = 200):
        if otomatik:
            return JSONResponse({"ok": ok, "mesaj": metin}, status_code=kod)
        return don(f"/is/{anahtar}/duzenle?kt={quote(kt)}&yol={quote(yol)}", **({"mesaj": metin} if ok else {"hata": metin}))

    c, st, hata = _duzenleme(request, anahtar)
    if hata:
        return JSONResponse({"ok": False, "mesaj": hata}, status_code=403) if otomatik else don(f"/is/{anahtar}", hata=hata)
    g, kisi = c["g"], c["kisi"]["id"]
    try:
        yol = _guvenli_yol(yol)
        if kt not in st["kod_tabanlari"]:
            raise ValueError("Bu kod tabanı bu işin parçası değil.")
        icerik = icerik.replace("\r\n", "\n")
        if g.dosya_oku(st["proje"], kt, yol, st["dal"]) == icerik:
            _taslak_sil(anahtar, kisi, kt, yol)
            return yanit(True, "Değişiklik yok.")
        sha = g.dosya_yaz(st["proje"], kt, st["dal"], yol, icerik, f"{yol} elle düzeltildi ({anahtar})")
    except ValueError as e:
        return yanit(False, str(e), 400)
    except AracHatasi as e:
        db.denetle(kisi, "arac_hatasi", anahtar, islem="duzenle", hata=str(e)[:300])
        return yanit(False, f"{g.urun} kaydı kabul etmedi; yazdıklarınız taslak olarak saklanıyor. Dosya başka bir kişi tarafından değiştirilmiş olabilir.", 409)
    _taslak_sil(anahtar, kisi, kt, yol)
    db.denetle(kisi, "dosya_duzenle", anahtar, kod_tabani=kt, yol=yol, commit=sha[:12])
    return yanit(True, f"{yol}, {st['dal']} dalına işlendi.")


def _editore(anahtar: str, kt: str, yol: str, **ek: str) -> RedirectResponse:
    return don(f"/is/{anahtar}/duzenle?kt={quote(kt)}&yol={quote(yol)}", **ek)


@app.post("/is/{anahtar}/duzenle/sor")
def duzenle_sor(request: Request, anahtar: str, kt: str = Form(...), yol: str = Form(""), metin: str = Form(""), secim: str = Form(""), model: str = Form(""), izleme: str = Form("")):
    c, st, hata = _duzenleme(request, anahtar)
    if hata:
        return don(f"/is/{anahtar}", hata=hata)
    if kt not in st["kod_tabanlari"]:
        return _editore(anahtar, st["kod_tabanlari"][0], "", hata="Bu kod tabanı bu işin parçası değil.")
    if metin.strip() and re.fullmatch(r"\d+-\d+", secim) and yol and f"@{yol}:{secim}" not in metin:
        metin = f"{metin.strip()}\n@{yol}:{secim}"  # düzenleyicide seçili satırlar mesaja kendiliğinden eklenir
    try:
        if metin.strip():
            esli.yaz(c["g"], anahtar, c["kisi"]["id"], st, kt, metin, yol, model, izleme)
        else:
            esli.yanitla(c["g"], anahtar, c["kisi"]["id"], st, kt, yol, model, izleme)  # yanıtsız kalan mesaj için yeniden dene
    except (flow.AkisHatasi, AracHatasi):
        pass  # mesaj kaydedildi; ekran "yeniden dene" ile açılır
    return _editore(anahtar, kt, yol)


@app.post("/is/{anahtar}/duzenle/oneri/{mid}/{sira}/{secim}")
def duzenle_oneri(request: Request, anahtar: str, mid: int, sira: int, secim: str, kt: str = Form(...), yol: str = Form("")):
    c, st, hata = _duzenleme(request, anahtar)
    if hata:
        return don(f"/is/{anahtar}", hata=hata)
    try:
        degisen = esli.karar(c["g"], anahtar, c["kisi"]["id"], st, mid, sira, secim == "uygula")
    except flow.AkisHatasi as e:
        return _editore(anahtar, kt, yol, hata=str(e))
    except AracHatasi as e:
        db.denetle(c["kisi"]["id"], "arac_hatasi", anahtar, islem="oneri", hata=str(e)[:300])
        return _editore(anahtar, kt, yol, hata=f"{c['g'].urun} değişikliği kabul etmedi. Sayfayı yenileyerek yeniden deneyebilirsiniz.")
    if secim == "uygula":
        return _editore(anahtar, kt, yol or degisen, mesaj=f"Uygulandı: {degisen}, {st['dal']} dalına işlendi.")
    return _editore(anahtar, kt, yol)


@app.post("/is/{anahtar}/{eylem}")
async def eylem_yap(request: Request, anahtar: str, eylem: str):
    kisi = kimlik(request)["id"]
    g = kisi_icin(kisi)
    form = await request.form()
    try:
        if eylem in EYLEMLER:
            EYLEMLER[eylem][0](g, anahtar, kisi)
            mesaj = EYLEMLER[eylem][1]
        elif eylem == "soru_cevapla":
            flow.soru_cevapla(g, anahtar, kisi, [str(v) for v in form.getlist("cevap")])
            mesaj = "Cevaplandı"
        elif eylem == "spec_reddet":
            flow.spec_reddet(g, anahtar, kisi, str(form.get("neden", "")), str(form.get("aciklama", "")))
            mesaj = "Geri gönderildi"
        elif eylem == "kod_geri":
            flow.kod_geri(g, anahtar, kisi, str(form.get("not", "")))
            mesaj = "Geri gönderildi"
        elif eylem == "uat_hata":
            flow.uat_hata(g, anahtar, kisi, str(form.get("not", "")))
            mesaj = "Ajana gönderildi"
        elif eylem == "talebe_git":
            st = flow.oku(g, anahtar)
            t = db.tek("select id from talep where kayit = %s and sahip = %s and silinme is null order by id desc limit 1", anahtar, kisi)
            tid = t["id"] if t else talks.ac(kisi, st["proje"], anahtar, f"{anahtar} {g.kayit(anahtar).baslik}")
            return RedirectResponse(f"/talep?t={tid}", status_code=303)
        else:
            return don("/sirada", hata="Bu eylem tanınmıyor.")
    except flow.AkisHatasi as e:
        return don("/sirada", hata=str(e))
    except AracHatasi as e:
        db.denetle(kisi, "arac_hatasi", anahtar, islem=eylem, hata=str(e)[:300])
        return don("/sirada", hata=f"{g.urun} bu işlemi kabul etmedi. Yetkiniz bulunmuyor ya da iş başka bir kişi tarafından değiştirilmiş olabilir.")
    try:  # ne olduğunu ve işin şimdi nerede olduğunu söyle
        st = flow.oku(g, anahtar)
        ad = db.tek("select ad from kisi where id = %s", st.get("devralan") or "")
        mesaj = f"{mesaj}. {flow.durum_cumlesi(st, ad['ad'] if ad else '')}"
    except Exception:
        pass
    return RedirectResponse(f"/sirada?mesaj={quote(mesaj)}&son={quote(anahtar)}", status_code=303)


@app.get("/is/{anahtar}", response_class=HTMLResponse)
def is_sayfasi(request: Request, anahtar: str):
    c = ortak(request, "isler")
    g, kisi = c["g"], c["kisi"]["id"]
    try:
        k, st = g.kayit(anahtar), flow.oku(g, anahtar)
    except AracHatasi:
        return don("/isler", hata="Bu iş bulunamadı ya da görüntüleme yetkiniz bulunmuyor.")
    if st.get("adim") not in flow.ADIMLAR or not st.get("proje"):
        return don("/isler", hata="Bu kayıt Rota'nın yürüttüğü bir iş değil.")
    adlar = {x["id"]: x["ad"] for x in c["kisiler"]} | {config.AGENT_USER: "Ajan"}
    sira = next((i for i, f in enumerate(flow.bekleyenler(g, kisi)) if f["anahtar"] == anahtar), None)
    gecmis = [{"zaman": datetime.fromisoformat(x["zaman"]).astimezone().strftime("%d.%m %H:%M"), "kim": adlar.get(x["kim"], x["kim"]), "ne": x["ne"]}
              for x in reversed(st.get("gecmis", []))]
    c.update(k=k, st=st, yol=flow.yol(st), cumle=flow.durum_cumlesi(st, adlar.get(st.get("devralan") or "", "")), gecmis=gecmis, sira=sira,
             bitti=st["adim"] == "tamam", token=flow.sayi(flow.harcama(anahtar)),
             pr_url=next((x.get("pr_url") for x in st.get("kanit", {}).values() if x.get("pr_url")), ""))
    c.update(_test_baglami(g, anahtar, st))
    c.update(yeniden_baslatabilir=bool(st.get("takildi")) and flow.takilma_sorumlusu(st) == c["kisi"]["id"], takilma_nedeni=flow.olasi_neden((st.get("takildi") or {}).get("hata", "")))
    c.update(canli=st["adim"] in ("kod", "test") and not st.get("devralan") and not st.get("takildi"),
             adim_var=bool(db.tek("select 1 from ajan_adim where kayit = %s limit 1", anahtar)))
    return sablon.TemplateResponse(request, "is.html", c)


# -- Canlı izleme: ajan çalışırken attığı adımlar, salt okunur ---------------
def _adim_gorunumu(r: dict) -> dict:
    """Bir ajan adımını ekranda gösterilecek hale getirir; düzenlemelerde satır satır fark hesaplanır."""
    v, tur = r["veri"] or {}, r["tur"]
    g: dict = {"id": r["id"], "tur": tur, "rol": r["rol"], "saat": r["zaman"].astimezone().strftime("%H:%M:%S")}
    if tur == "oku":
        g["metin"] = f"{v.get('dosya', '')} dosyasını okudu"
    elif tur in ("duzenle", "yaz"):
        g["dosya"] = v.get("dosya", "")
        g["metin"] = f"{g['dosya']} dosyasını {'düzenledi' if tur == 'duzenle' else 'yazdı'}"
        g["fark"] = esli.fark(v.get("eski", ""), v.get("yeni", ""))[:400]
    elif tur == "komut":
        g["metin"], g["komut"] = "Komut çalıştırdı", v.get("komut", "")
    elif tur == "cikti":
        g["metin"], g["cikti"], g["hata"] = ("Komut hata verdi" if v.get("hata") else "Komut çıktısı"), v.get("metin", ""), bool(v.get("hata"))
    elif tur == "ara":
        g["metin"] = f"“{v.get('desen', '')}” aradı" + (f" ({v['yer']})" if v.get("yer") and v["yer"] != "." else "")
    elif tur == "test":
        g["metin"], g["cikti"], g["hata"] = f"Testler çalıştı: {v.get('gecti', 0)} geçti, {v.get('kaldi', 0)} kaldı", v.get("cikti", ""), bool(v.get("kaldi"))
    elif tur in ("metin", "dusunce", "asama"):
        g["metin"] = v.get("metin", "")
    else:
        g["metin"] = f"{v.get('ad', 'Araç')} kullandı"
    return g


@app.get("/is/{anahtar}/durum")
def is_durumu(request: Request, anahtar: str):
    """İş sayfası açıkken adımın değişip değişmediğini sorar; değiştiyse sayfa kendini yeniler."""
    g = kisi_icin(kimlik(request)["id"])
    try:
        st = flow.oku(g, anahtar)
    except AracHatasi:
        return JSONResponse({"iz": None})
    return JSONResponse({"iz": f"{st.get('adim', '')}|{st.get('adim_zamani', '')}|{st.get('devralan') or ''}|{len(st.get('gecmis') or [])}|{'takildi' if st.get('takildi') else ''}"})


@app.get("/is/{anahtar}/canli")
def is_canli(request: Request, anahtar: str, sonra: int = 0):
    """Ajanın şu ana kadarki adımları (`sonra` kimliğinden sonrakiler) ve işin şu anki adımı. Salt okunur."""
    c_kisi = kimlik(request)["id"]
    g = kisi_icin(c_kisi)
    try:
        st = flow.oku(g, anahtar)  # kişinin kendi yetkisiyle: işi göremeyen adımlarını da göremez
    except AracHatasi:
        return JSONResponse({"adimlar": [], "adim": ""}, status_code=404)
    satirlar = db.sorgu("select id, rol, tur, veri, zaman from ajan_adim where kayit = %s and id > %s order by id limit 400", anahtar, sonra)
    return JSONResponse({"adim": st.get("adim", ""), "calisiyor": st.get("adim") in ("kod", "test") and not st.get("devralan"),
                         "adimlar": [_adim_gorunumu(r) for r in satirlar]}, headers={"cache-control": "no-store"})


# -- İşler -------------------------------------------------------------------
_BITEN_SAYISI: dict[str, tuple[float, int]] = {}  # proje -> (ne zaman sayıldı, tamamlanan iş sayısı)


@app.get("/isler", response_class=HTMLResponse)
def isler(request: Request, f: str = ""):
    c = ortak(request, "isler")
    kisi = c["kisi"]["id"]
    if f not in ("ilgili", "bende", "ajan", "hepsi", "biten"):  # süzgeç seçilmediyse: yönetici projenin tamamını, diğerleri kendilerini ilgilendireni görür
        ayar = db.tek("select yonetici from proje_ayar where proje = %s", c["proje"])
        f = "hepsi" if ayar and ayar["yonetici"] == kisi else "ilgili"
    adlar = {k["id"]: k["ad"] for k in c["kisiler"]}
    satirlar, sayi = [], {"ilgili": 0, "bende": 0, "ajan": 0, "hepsi": 0}
    suren = [(k, st) for k, st in flow.islerim(c["g"], kisi) if st["proje"] == c["proje"] and st["adim"] != "tamam"]
    for k, st in suren + (flow.bitenler(c["g"], c["proje"]) if f == "biten" else []):
        bende = bool(flow.ADIMLAR[st["adim"]][1]) and flow.grup_uyesi(st["proje"], st["adim"], kisi)
        takili = bool(st.get("takildi"))
        if takili:  # ajanın çalışamadığı iş: yeniden başlatabilecek kişinin üzerinde görünür
            bende = flow.takilma_sorumlusu(st) == kisi
        tur = "biten" if st["adim"] == "tamam" else ("bende" if bende else ("ajan" if not flow.ADIMLAR[st["adim"]][1] and not takili else "diger"))
        uyar = {"biten": tur == "biten", "hepsi": tur != "biten", "bende": tur == "bende", "ajan": tur == "ajan", "ilgili": tur != "biten" and flow.ilgili(st, kisi)}
        for ad in sayi:  # her süzgecin yanında kaç iş olduğu yazılır
            sayi[ad] += uyar[ad]
        if not uyar[f]:
            continue
        kimde = "" if tur == "biten" else adlar.get(st.get("devralan") or "", "") or (adlar.get(flow.takilma_sorumlusu(st) or "", "Proje yöneticisi") if takili else flow.grup_adi(st["proje"], st["adim"]))
        satirlar.append({"anahtar": k.anahtar, "baslik": k.baslik, "url": f"/is/{k.anahtar}", "kod_tabanlari": ", ".join(st.get("kod_tabanlari", [])) or "Seçilmedi",
                         "adim": "Ajan çalıştırılamadı" if takili else flow.ADIMLAR[st["adim"]][0], "kimde": kimde, "bende": bende, "takili": takili,
                         "bitti": (st.get("adim_zamani") or "")[:10] if tur == "biten" else "",
                         "bekliyor": flow.bekleme_metni(st.get("adim_zamani") or flow.simdi()) if bende or tur == "diger" else "",
                         "token": flow.sayi(flow.harcama(k.anahtar))})
    toplam = sayi["hepsi"]
    simdi, eski = datetime.now().timestamp(), _BITEN_SAYISI.get(c["proje"])
    if f != "biten" and eski and simdi - eski[0] < 60:
        biten = eski[1]
    else:  # kapanan kayıtları saymak araca birkaç istek demektir; sonuç bir dakika saklanır
        biten = len(satirlar) if f == "biten" else len(flow.bitenler(c["g"], c["proje"]))
        _BITEN_SAYISI[c["proje"]] = (simdi, biten)
    c.update(satirlar=satirlar, f=f, toplam=toplam, biten=biten, sayi=sayi, iz=_liste_izi(c["g"], kisi, c["proje"], "isler"))
    return sablon.TemplateResponse(request, "isler.html", c)


# -- Talep -------------------------------------------------------------------
@app.get("/talep", response_class=HTMLResponse)
def talep(request: Request, t: int | None = None):
    c = ortak(request, "talep")
    kisi, proje, g = c["kisi"]["id"], c["proje"], c["g"]
    liste = talks.liste(kisi, proje)
    secili = talks.bul(t, kisi) if t else None
    if secili and secili["proje"] != proje:
        secili = None
    isaretler = {r["ad"]: r for r in db.sorgu("select ad, eski, hatirla from kod_tabani where proje = %s", proje)}
    secilen = talks.secili_kod_tabanlari(secili) if secili else []
    kod_tabanlari = [{"ad": k.ad, "aciklama": k.aciklama, "eski": bool(isaretler.get(k.ad, {}).get("eski")), "secili": k.ad in secilen} for k in g.kod_tabanlari(proje)] if proje else []
    kayitlar = [k for k in g.kayitlar(proje, acik=True)] if proje else []
    konusulan = {x["kayit"] for x in liste if x["kayit"]}
    c.update(liste=[x for x in liste if not x["eski"]], eski_liste=[x for x in liste if x["eski"]], secili=secili,
             mesajlar=talks.mesajlar(secili["id"]) if secili else [], kod_tabanlari=kod_tabanlari, secilen=secilen,
             elle=bool(secili and isinstance(secili["kod_tabanlari"], dict) and secili["kod_tabanlari"].get("elle")),
             kayitlar=[k for k in kayitlar if k.anahtar not in konusulan], ozet=(secili or {}).get("ozet") or {},
             model_listesi=modeller.liste(), roller=modeller.ROLLER,
             model_secimi={rol: modeller.sec(rol, (secili or {}).get("modeller"), proje) for rol, _ in modeller.ROLLER})
    return sablon.TemplateResponse(request, "talep.html", c)


@app.post("/talep/sec")
def talep_sec(request: Request, secim: str = Form("")):
    kisi = kimlik(request)["id"]
    if secim.startswith("kayit:"):
        anahtar = secim[6:]
        g = kisi_icin(kisi)
        proje = request.cookies.get("rota_proje") or g.projeler()[0]
        return RedirectResponse(f"/talep?t={talks.ac(kisi, proje, anahtar, f'{anahtar} {g.kayit(anahtar).baslik}')}", status_code=303)
    return RedirectResponse(f"/talep?t={secim}" if secim else "/talep", status_code=303)


@app.get("/ilerleme/{izleme}")
def ilerleme_oku(request: Request, izleme: str):
    """Ajanın şu ana kadar attığı adımlar. Yalnızca isteği başlatan kişi kendi izleme kimliğiyle okuyabilir."""
    return JSONResponse(ilerleme.oku(kimlik(request)["id"], izleme), headers={"cache-control": "no-store"})


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return RedirectResponse("/static/logo.svg", status_code=308)


@app.post("/talep/mesaj")
def talep_mesaj(request: Request, metin: str = Form(""), t: str = Form(""), model: str = Form(""), izleme: str = Form("")):
    kisi = kimlik(request)["id"]
    g = kisi_icin(kisi)
    if not metin.strip():
        return don(f"/talep?t={t}" if t else "/talep", hata="Lütfen mesajınızı yazınız.")
    proje = request.cookies.get("rota_proje") or g.projeler()[0]
    tid = int(t) if t else talks.ac(kisi, proje)
    talks.model_sec(tid, kisi, modeller.gecerli({"analiz": model}))
    try:
        talks.yaz(g, tid, kisi, metin, izleme)
    except flow.AkisHatasi:
        pass  # mesaj kaydedildi; sayfa "yeniden dene" ile açılır
    return RedirectResponse(f"/talep?t={tid}", status_code=303)


@app.get("/talep/{tid}/mesaj/{mid}.md")
def talep_mesaj_indir(request: Request, tid: int, mid: int):
    """Ajanın bir yanıtını Markdown dosyası olarak verir. Yalnızca konuşmanın sahibi alabilir."""
    kisi = kimlik(request)["id"]
    t = talks.bul(tid, kisi)
    m = db.tek("select metin from talep_mesaj where id = %s and talep = %s and kim = 'ajan'", mid, tid) if t else None
    if not m:
        return Response("Bu yanıt bulunamadı.", status_code=404, media_type="text/plain; charset=utf-8")
    ad = (t.get("kayit") or f"talep-{tid}").lower()
    return Response(m["metin"] + "\n", media_type="text/markdown; charset=utf-8", headers={"content-disposition": f'attachment; filename="{ad}-yanit-{mid}.md"'})


@app.post("/talep/{tid}/yeniden")
def talep_yeniden(request: Request, tid: int, izleme: str = Form("")):
    kisi = kimlik(request)["id"]
    try:
        talks.yanitla(kisi_icin(kisi), tid, kisi, izleme)
    except flow.AkisHatasi:
        pass
    return RedirectResponse(f"/talep?t={tid}", status_code=303)


@app.post("/talep/{tid}/kod-tabani")
async def talep_kod_tabani(request: Request, tid: int):
    kisi = kimlik(request)["id"]
    form = await request.form()
    talks.kod_tabani_sec(tid, kisi, [str(v) for v in form.getlist("kt")])
    return don(f"/talep?t={tid}", mesaj="Kod tabanları güncellendi")


@app.post("/talep/{tid}/model")
async def talep_model(request: Request, tid: int):
    form = await request.form()
    talks.model_sec(tid, kimlik(request)["id"], modeller.gecerli({rol: str(form.get(rol, "")) for rol, _ in modeller.ROLLER}))
    return don(f"/talep?t={tid}", mesaj="Model seçiminiz kaydedildi")


@app.post("/talep/{tid}/kaydet")
def talep_kaydet(request: Request, tid: int):
    kisi = kimlik(request)["id"]
    g = kisi_icin(kisi)
    try:
        anahtar = talks.kaydet(g, tid, kisi)
    except flow.AkisHatasi as e:
        return don(f"/talep?t={tid}", hata=str(e))
    return don(f"/is/{anahtar}", mesaj=f"{anahtar} kaydedildi, spec yazılıyor. İlerlemeyi bu sayfadan izleyebilirsiniz.")  # kişi işin sayfasına götürülür


@app.post("/talep/{tid}/sil")
def talep_sil(request: Request, tid: int):
    talks.sil(tid, kimlik(request)["id"])
    return don("/talep", mesaj="Taslak kaldırıldı")


# -- Ekip --------------------------------------------------------------------
@app.get("/ekip", response_class=HTMLResponse)
def ekip(request: Request):
    c = ortak(request, "ekip")
    ayar = db.tek("select yonetici, tek_kisi_yasak from proje_ayar where proje = %s", c["proje"]) or {"yonetici": None, "tek_kisi_yasak": True}
    adlar = {k["id"]: k["ad"] for k in c["kisiler"]}
    sira = ["talep", "spec_onayi", "kod_onayi", "release", "uat"]
    adim_adi = {"talep": "Talep", "spec_onayi": "Spec onayı", "kod_onayi": "Kod onayı", "release": "UAT release", "uat": "UAT testi"}
    gruplar = sorted(flow.uyeler(c["proje"]), key=lambda r: sira.index(r["adim"]) if r["adim"] in sira else 99)
    isaretler = {r["ad"]: r["eski"] for r in db.sorgu("select ad, eski from kod_tabani where proje = %s", c["proje"])}
    c.update(ayar=ayar, yonetici_mi=ayar["yonetici"] == c["kisi"]["id"], adlar=adlar, gruplar=gruplar, adim_adi=adim_adi,
             kod_tabanlari=[{"ad": k.ad, "eski": bool(isaretler.get(k.ad))} for k in c["g"].kod_tabanlari(c["proje"])] if c["proje"] else [],
             yer=request.query_params.get("yer", ""), kurallar=kurallar.liste(c["proje"]), kural_alanlari=kurallar.ALANLAR, kural_alan_adi=kurallar.ALAN_ADI,
             model_listesi=modeller.liste(), roller=modeller.ROLLER, model_secimi=modeller.varsayilan(c["proje"]))
    return sablon.TemplateResponse(request, "ekip.html", c)


def _yonetici(request: Request) -> tuple[str, str] | None:
    kisi = kimlik(request)["id"]
    proje = request.cookies.get("rota_proje") or kisi_icin(kisi).projeler()[0]
    ayar = db.tek("select yonetici from proje_ayar where proje = %s", proje)
    return (kisi, proje) if ayar and ayar["yonetici"] == kisi else None


@app.post("/ekip/{eylem}")
async def ekip_degistir(request: Request, eylem: str):
    kim = _yonetici(request)
    if not kim:
        return don("/ekip", hata="Bu ayar yalnızca proje yöneticisi tarafından değiştirilebilir.")
    kisi, proje = kim
    form = await request.form()
    adim, uye, ad = str(form.get("adim", "")), str(form.get("kisi", "")), str(form.get("ad", ""))
    if eylem == "uye-ekle" and adim and uye:
        db.calistir("insert into grup_uye (proje, adim, kisi) values (%s, %s, %s) on conflict do nothing", proje, adim, uye)
    elif eylem == "uye-cikar" and adim and uye:
        if db.tek("select count(*) as n from grup_uye where proje = %s and adim = %s", proje, adim)["n"] <= 1:
            return don("/ekip", hata="Grupta en az bir üye bulunmalıdır.")
        db.calistir("delete from grup_uye where proje = %s and adim = %s and kisi = %s", proje, adim, uye)
    elif eylem == "tek-kisi":
        db.calistir("update proje_ayar set tek_kisi_yasak = %s where proje = %s", form.get("acik") == "1", proje)
    elif eylem == "eski" and ad:
        db.calistir("insert into kod_tabani (proje, ad, eski) values (%s, %s, %s) on conflict (proje, ad) do update set eski = excluded.eski", proje, ad, form.get("eski") == "1")
    elif eylem == "model":
        db.calistir("update proje_ayar set modeller = modeller || %s where proje = %s", db.Jsonb(modeller.gecerli({rol: str(form.get(rol, "")) for rol, _ in modeller.ROLLER})), proje)
    elif eylem in ("kural-ekle", "kural-guncelle", "kural-sil"):
        metin, alan, kid = str(form.get("metin", "")), str(form.get("alan", "hepsi")), int(str(form.get("id", "0")) or 0)
        try:
            if eylem == "kural-ekle":
                kurallar.ekle(proje, metin, alan, kisi)
            elif eylem == "kural-guncelle":
                kurallar.guncelle(proje, kid, metin, alan)
            else:
                metin = kurallar.sil(proje, kid)
        except kurallar.KuralHatasi as e:
            return don("/ekip?yer=kurallar#kurallar", hata=str(e))
        db.denetle(kisi, "ekip:" + eylem, proje, metin=" ".join(metin.split())[:400], alan=alan)
        return don("/ekip?yer=kurallar#kurallar", mesaj="Kural kaydedildi. Bundan sonra başlayan ajan işlerinde geçerlidir." if eylem != "kural-sil" else "Kural kaldırıldı.")
    else:
        return don("/ekip", hata="Eksik bilgi.")
    db.denetle(kisi, "ekip:" + eylem, proje, adim=adim, kisi=uye, ad=ad)
    return don("/ekip", mesaj="Kaydedildi")

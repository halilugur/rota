"""Arayüz üzerinden uçtan uca deneme: formları bir tarayıcı gibi gönderir, geri dönüş yollarını da yürütür.

Çalışan bir arayüz (ROTA_URL) ve çalışan bir işçi gerektirir. Gerçek model ve gerçek araç kullanır.
Senaryo: talep -> spec reddi -> talebe devam -> spec onayı -> kod -> kod geri gönderme -> yeniden kod
-> devralma ve geri verme -> onay -> release -> UAT hatası -> yeniden kod -> onay -> release -> UAT geçti.
"""
from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rota import db, flow  # noqa: E402
from rota.adapters.kayit_defteri import kisi_icin  # noqa: E402

URL = os.environ.get("ROTA_URL", "http://localhost:4180")


def tarayici(kisi: str) -> httpx.Client:
    return httpx.Client(base_url=URL, cookies={"rota_kisi": kisi, "rota_proje": "siparis"}, follow_redirects=True, timeout=300)


def gonder(c: httpx.Client, yol: str, **veri) -> httpx.Response:
    r = c.post(yol, data=veri)
    assert r.status_code == 200, (yol, r.status_code, r.text[:300])
    hata = re.search(r'class="flas flas--hata"[^>]*><span class="wrap">([^<]+)', r.text)
    assert not hata, (yol, hata.group(1))
    return r


def bekle(anahtar: str, *adimlar: str, sure: int = 1500) -> dict:
    g = kisi_icin("mert")
    bas = time.time()
    while time.time() - bas < sure:
        st = flow.oku(g, anahtar)
        if st.get("adim") in adimlar:
            print(f"  [{int(time.time() - bas):>4} sn] {anahtar}: {flow.ADIMLAR[st['adim']][0]}", flush=True)
            return st
        time.sleep(5)
    raise SystemExit(f"{anahtar} {adimlar} adımına {sure} saniyede gelmedi; şu an: {flow.oku(g, anahtar).get('adim')}")


def fiste(c: httpx.Client, metin: str, anahtar: str = "") -> None:
    """Kişinin masasındaki fişlerden birinde (verildiyse o işin fişinde) metin görünüyor mu? Masada başka işler de olabilir."""
    for i in range(10):
        sayfa = c.get(f"/sirada?i={i}").text
        if metin in sayfa and (not anahtar or anahtar in sayfa):
            return
    raise AssertionError(f"fişte '{metin}' yok" + (f" ({anahtar})" if anahtar else ""))


def main() -> None:
    ayse, deniz, zeynep, mert, gul = (tarayici(k) for k in ("ayse", "deniz", "zeynep", "mert", "gul"))
    if os.environ.get("ROTA_RESUME"):  # yarıda kalan denemeyi devralınmış işten sürdürür
        return devraldiktan_sonra(os.environ["ROTA_RESUME"], ayse, deniz, zeynep, mert, gul)

    print("1. Ayşe talebini anlatıyor", flush=True)
    r = gonder(ayse, "/talep/mesaj", metin="Sipariş listesini müşteriye göre süzebilmek istiyoruz. Destek ekibi bir müşterinin siparişlerini tek tek arıyor.", t="")
    tid = int(re.search(r"[?&]t=(\d+)", str(r.url)).group(1))
    gonder(ayse, "/talep/mesaj", metin="Servise müşteri adına göre siparişleri döndüren bir işlev eklensin. Büyük küçük harf fark etmesin. Sıralama sipariş numarasına göre olsun.", t=str(tid))
    t = db.tek("select ad, kod_tabanlari from talep where id = %s", tid)
    print("   talep adı:", t["ad"], "| ajanın önerdiği kod tabanı:", t["kod_tabanlari"])
    gonder(ayse, f"/talep/{tid}/kod-tabani", kt="siparis-api")
    r = gonder(ayse, f"/talep/{tid}/kaydet")
    anahtar = re.search(r"(SIPARIS-\d+) kaydedildi", r.text).group(1)
    print("   kaydedildi:", anahtar)

    print("2. Deniz spec'i ayrıntısız bulup geri gönderiyor", flush=True)
    st = bekle(anahtar, "acik_soru", "spec_onayi")
    fiste(deniz, "Talebi geri gönder" if st["adim"] == "acik_soru" else "Geri gönder", anahtar)
    gonder(deniz, f"/is/{anahtar}/spec_reddet", neden="ayrintisiz", aciklama="Müşteri adı tam eşleşme mi, içinde geçen mi? Bu belli değil.")
    bekle(anahtar, "talep_geri")
    fiste(ayse, "Görüşmeye devam et", anahtar)

    print("3. Ayşe konuşmaya devam edip yeniden kaydediyor", flush=True)
    r = gonder(ayse, f"/is/{anahtar}/talebe_git")
    tid2 = int(re.search(r"[?&]t=(\d+)", str(r.url)).group(1))
    gonder(ayse, "/talep/mesaj", metin="Tam eşleşme olsun, baştaki ve sondaki boşluklar atılsın. Eşleşen yoksa boş liste dönsün.", t=str(tid2))
    gonder(ayse, f"/talep/{tid2}/kod-tabani", kt="siparis-api")
    gonder(ayse, f"/talep/{tid2}/kaydet")

    print("4. Deniz soruları cevaplayıp spec'i onaylıyor", flush=True)
    for _ in range(4):
        st = bekle(anahtar, "acik_soru", "spec_onayi")
        if st["adim"] == "spec_onayi":
            break
        acik = [s for s in st["sorular"] if not s.get("cevap")]
        r = deniz.post(f"/is/{anahtar}/soru_cevapla", data={"cevap": ["En sade seçeneği varsay ve varsayım olarak işaretle." for _ in acik]})
        assert r.status_code == 200
        time.sleep(3)
    gonder(deniz, f"/is/{anahtar}/spec_onayla")

    print("5. Ajanlar kod ve test yazıyor, Zeynep geri gönderiyor", flush=True)
    bekle(anahtar, "kod_onayi", "yardim")
    fiste(zeynep, "İşi devral", anahtar)
    gonder(zeynep, f"/is/{anahtar}/kod_geri", **{"not": "Yeni işlevin belge satırını (docstring) Türkçe yaz ve bir kullanım örneği ekle."})
    st = bekle(anahtar, "kod_onayi", "yardim")
    assert st["adim"] == "kod_onayi", st.get("hatalar")

    print("6. Zeynep devralıp geri veriyor, sonra onaylıyor", flush=True)
    gonder(zeynep, f"/is/{anahtar}/devral")
    devraldiktan_sonra(anahtar, ayse, deniz, zeynep, mert, gul)


def devraldiktan_sonra(anahtar: str, ayse, deniz, zeynep, mert, gul) -> None:
    fiste(zeynep, "Ajana geri ver", anahtar)
    assert anahtar not in tarayici("can").get("/sirada").text, "devralınan iş grubun diğer üyesine görünmemeli"
    gonder(zeynep, f"/is/{anahtar}/geri_ver")
    st = bekle(anahtar, "kod_onayi", "yardim")
    assert st["adim"] == "kod_onayi", st.get("hatalar")
    gonder(zeynep, f"/is/{anahtar}/kod_onayla")

    print("7. Mert release alıyor, Gül UAT'ta hata buluyor", flush=True)
    bekle(anahtar, "release")
    gonder(mert, f"/is/{anahtar}/release_al")
    gonder(gul, f"/is/{anahtar}/uat_hata", **{"not": "Müşteri adı yalnızca boşluklardan oluşuyorsa hata vermeli, şu an boş liste dönüyor."})
    st = bekle(anahtar, "kod_onayi", "yardim")
    assert st["adim"] == "kod_onayi", st.get("hatalar")
    assert st["dal"].endswith("-uat1")

    print("8. İkinci tur: onay, release, UAT geçti", flush=True)
    gonder(zeynep, f"/is/{anahtar}/kod_onayla")
    gonder(mert, f"/is/{anahtar}/release_al")
    gonder(gul, f"/is/{anahtar}/uat_gecti")
    st = bekle(anahtar, "tamam")
    print("geçmiş:")
    for x in st["gecmis"]:
        print("  ", x["zaman"][11:19], x["kim"], "-", x["ne"])
    print("harcama:", flow.sayi(flow.harcama(anahtar)), "token | denetim satırı:", db.tek("select count(*) as n from denetim where konu = %s", anahtar)["n"])
    print("ARAYÜZ DENEMESİ TAMAM")


if __name__ == "__main__":
    main()

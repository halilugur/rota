"""Arayüzü gezebilmek için her rolün masasına gerçek bir iş bırakır.

Çalışan bir işçi gerektirir. Üç talep açar ve her birini farklı bir adımda bırakır:
analistte (spec onayı ya da açık soru), mühendiste (kod onayı) ve tech lead'de (UAT release).
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rota import flow, talks  # noqa: E402
from rota.adapters.kayit_defteri import kisi_icin  # noqa: E402

TALEPLER = [
    ("analist", ["Siparişe iptal nedeni ekleyelim. Müşteri hizmetleri iptallerin neden yapıldığını raporlayamıyor.",
                 "Servise sipariş iptal etme işlevi eklensin, iptal ederken bir neden metni zorunlu olsun. İptal edilen sipariş tekrar iptal edilemesin."]),
    ("muhendis", ["Sipariş toplamına indirim uygulayabilmek istiyoruz. Kampanyalarda elle hesap yapıyoruz.",
                  "Sipariş modeline yüzde cinsinden isteğe bağlı bir indirim alanı eklensin, 0 ile 100 arasında olsun. Toplam hesaplanırken indirim düşülsün."]),
    ("techlead", ["Bir siparişteki toplam ürün adedini görmek istiyoruz. Depo ekibi kalemleri tek tek topluyor.",
                  "Sipariş modeline bütün kalemlerin adetlerini toplayan bir işlev eklensin. Kalem yoksa sıfır dönsün."]),
]


def bekle(anahtar: str, *adimlar: str, sure: int = 1500) -> dict:
    g = kisi_icin("mert")
    bas = time.time()
    while time.time() - bas < sure:
        st = flow.oku(g, anahtar)
        if st.get("adim") in adimlar:
            return st
        time.sleep(5)
    raise SystemExit(f"{anahtar} beklenen adıma gelmedi: {flow.oku(g, anahtar).get('adim')}")


def spec_onayina_getir(anahtar: str) -> dict:
    deniz = kisi_icin("deniz")
    for _ in range(4):
        st = bekle(anahtar, "acik_soru", "spec_onayi")
        if st["adim"] == "spec_onayi":
            return st
        acik = [s for s in st["sorular"] if not s.get("cevap")]
        flow.soru_cevapla(deniz, anahtar, "deniz", ["En sade seçeneği varsay ve varsayım olarak işaretle." for _ in acik])
    return bekle(anahtar, "spec_onayi")


def main() -> None:
    ayse = kisi_icin("ayse")
    anahtarlar = {}
    for hedef, mesajlar in TALEPLER:
        t = talks.ac("ayse", "siparis")
        for m in mesajlar:
            talks.yaz(ayse, t, "ayse", m)
        talks.kod_tabani_sec(t, "ayse", ["siparis-api"])
        anahtarlar[hedef] = talks.kaydet(ayse, t, "ayse")
        print(hedef, "->", anahtarlar[hedef], flush=True)

    bekle(anahtarlar["analist"], "acik_soru", "spec_onayi")  # analistin masasında kalır
    for hedef in ("muhendis", "techlead"):
        spec_onayina_getir(anahtarlar[hedef])
        flow.spec_onayla(kisi_icin("deniz"), anahtarlar[hedef], "deniz")
    for hedef in ("muhendis", "techlead"):
        st = bekle(anahtarlar[hedef], "kod_onayi", "yardim")
        print(hedef, anahtarlar[hedef], "->", flow.ADIMLAR[st["adim"]][0], flush=True)
    if flow.oku(kisi_icin("zeynep"), anahtarlar["techlead"])["adim"] == "kod_onayi":
        flow.kod_onayla(kisi_icin("zeynep"), anahtarlar["techlead"], "zeynep")
    for hedef, a in anahtarlar.items():
        print(hedef, a, "son adım:", flow.ADIMLAR[flow.oku(kisi_icin("mert"), a)["adim"]][0])
    print("ÖRNEK İŞLER HAZIR")


if __name__ == "__main__":
    main()

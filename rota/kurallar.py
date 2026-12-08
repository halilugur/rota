"""Takım kuralları: proje yöneticisinin yazdığı, ajanların her işte uyduğu kısa yönergeler.

Bir kural bütün ajanlara ya da yalnızca bir alana verilir:
  spec : talep görüşmesi ve spec yazımı
  kod  : kod ajanı, test ajanı ve kod düzenleyicideki ajan
Bir işte hangi kuralların uygulandığı işin durumuna yazılır ve onay fişinde gösterilir; onaylayan kişi neye göre bakacağını bilir.
"""
from __future__ import annotations

from typing import Any

from .db import calistir, sorgu, tek

ALANLAR = [("hepsi", "Bütün ajanlar"), ("spec", "Talep ve spec"), ("kod", "Kod ve test")]
ALAN_ADI = dict(ALANLAR)
AZAMI_UZUNLUK = 400
AZAMI_SAYI = 30


class KuralHatasi(ValueError):
    """Kural kaydedilemedi; ileti kullanıcıya gösterilir."""


def liste(proje: str) -> list[dict[str, Any]]:
    return sorgu("select k.id, k.metin, k.alan, k.olusturma, coalesce(p.ad, k.ekleyen) as ekleyen from kural k left join kisi p on p.id = k.ekleyen "
                 "where k.kapsam = 'proje' and k.sahip = %s order by k.id", proje)


def gecerli(proje: str, alan: str) -> list[str]:
    """Verilen alandaki (spec ya da kod) ajana verilecek kurallar."""
    return [r["metin"] for r in sorgu("select metin from kural where kapsam = 'proje' and sahip = %s and alan in ('hepsi', %s) order by id", proje, alan)]


def istem(proje: str, alan: str) -> str:
    """Ajanın yönergesine eklenecek bölüm; kural yoksa boş."""
    k = gecerli(proje, alan)
    if not k:
        return ""
    return ("\n\nBu projenin takım kuralları. Proje yöneticisi koydu; her birine uy. Bir kural işle çelişiyorsa ya da uygulanamıyorsa bunu açıkça belirt, sessizce atlama:\n"
            + "\n".join(f"- {x}" for x in k))


def _temiz(metin: str, alan: str) -> tuple[str, str]:
    metin = " ".join(str(metin).split())
    if not metin:
        raise KuralHatasi("Lütfen kuralın metnini yazınız.")
    if len(metin) > AZAMI_UZUNLUK:
        raise KuralHatasi(f"Bir kural en fazla {AZAMI_UZUNLUK} karakter olabilir. Uzun yönergeler için kod tabanına bir belge eklenebilir.")
    return metin, alan if alan in ALAN_ADI else "hepsi"


def ekle(proje: str, metin: str, alan: str, kisi: str) -> None:
    metin, alan = _temiz(metin, alan)
    if tek("select count(*) as n from kural where kapsam = 'proje' and sahip = %s", proje)["n"] >= AZAMI_SAYI:
        raise KuralHatasi(f"Bir projede en fazla {AZAMI_SAYI} kural tanımlanabilir.")
    if tek("select 1 from kural where kapsam = 'proje' and sahip = %s and lower(metin) = lower(%s)", proje, metin):
        raise KuralHatasi("Bu kural zaten tanımlı.")
    calistir("insert into kural (kapsam, sahip, metin, alan, ekleyen) values ('proje', %s, %s, %s, %s)", proje, metin, alan, kisi)


def guncelle(proje: str, kural_id: int, metin: str, alan: str) -> None:
    metin, alan = _temiz(metin, alan)
    calistir("update kural set metin = %s, alan = %s where id = %s and kapsam = 'proje' and sahip = %s", metin, alan, kural_id, proje)


def sil(proje: str, kural_id: int) -> str:
    r = tek("delete from kural where id = %s and kapsam = 'proje' and sahip = %s returning metin", kural_id, proje)
    return r["metin"] if r else ""
